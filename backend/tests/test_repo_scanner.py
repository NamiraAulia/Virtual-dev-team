from __future__ import annotations

import os
import tempfile
import unittest
from fastapi.testclient import TestClient
from tests._auth_helper import auth_headers

os.environ.setdefault("GOOGLE_GENERATIVE_AI_API_KEY", "test-key")
os.environ.setdefault("GITHUB_PERSONAL_ACCESS_TOKEN", "test-gh-token")
os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-key")

from app.config import get_settings
from app.domain.project import ProjectCreate, ProjectUpdate
from app.domain.task import TaskCreate, TaskStatus
from app.infrastructure.ai.repo_scanner import StaticPreFilter
from app.infrastructure.database import supabase_client as supabase_client_module
from app.infrastructure.database.supabase_client import SupabaseClient
from app.main import app
from app.use_cases.repo_scanner import RepoScannerUseCase


class _FakeGitHubAdapter:
    """Deterministic GitHubAdapter stub for scanner unit tests."""

    def __init__(self, head_sha: str, files: dict[str, str]) -> None:
        self._head_sha = head_sha
        self._files = files

    def get_head_commit_sha(self, branch: str = "main") -> str:
        return self._head_sha

    def get_changed_files_since(
        self,
        base_sha: str | None,
        head_sha: str,
        max_cold_start_files: int = 5,
    ) -> list[str]:
        if base_sha == head_sha:
            return []
        keys = list(self._files.keys())
        return keys[:max_cold_start_files] if not base_sha else keys

    def read_file(self, path: str) -> str | None:
        return self._files.get(path)

    def read_full_file(self, path: str) -> str | None:
        return self._files.get(path)


class TestRepoScanner(unittest.IsolatedAsyncioTestCase):
    """Tests for Phase 2 & 3: Zero-token pre-filter, budget cap, and proactive scanner."""

    def setUp(self) -> None:
        self._orig_db_path = supabase_client_module._DB_FILE_PATH
        self._tmp_dir = tempfile.TemporaryDirectory()
        supabase_client_module._DB_FILE_PATH = os.path.join(self._tmp_dir.name, "test_local_db.json")
        SupabaseClient._mem_projects.clear()
        SupabaseClient._mem_agent_states.clear()
        SupabaseClient._mem_tasks.clear()
        self.db = SupabaseClient(
            url="https://example.supabase.co",
            key="test-service-key",
        )
        SupabaseClient._offline_mode = True
        self.settings = get_settings()
        self.uc = RepoScannerUseCase()
        self.client = TestClient(app, headers=auth_headers())

    def tearDown(self) -> None:
        SupabaseClient._mem_projects.clear()
        SupabaseClient._mem_agent_states.clear()
        SupabaseClient._mem_tasks.clear()
        supabase_client_module._DB_FILE_PATH = self._orig_db_path
        self._tmp_dir.cleanup()

    def test_static_prefilter_ignores_vendor_and_detects_signals(self) -> None:
        files = {
            "node_modules/pkg/index.js": "console.log('ignored');",
            "src/app.py": "def risky():\n    try:\n        return 1\n    except:\n        pass\n",
        }
        signals = StaticPreFilter.scan_files(files)
        self.assertEqual(len(signals), 1)
        self.assertEqual(signals[0].file_path, "src/app.py")
        self.assertEqual(signals[0].category, "bare_except")

        repo_map = StaticPreFilter.build_repo_map({"src/app.py": files["src/app.py"]})
        self.assertIn("src/app.py", repo_map)
        self.assertIn("risky", repo_map)

    async def test_scanner_zero_token_fast_exits(self) -> None:
        proj = self.db.create_project(
            ProjectCreate(
                name="FastExit App",
                repo_full_name="fast/exit-app",
                last_scanned_commit_sha="sha-1",
                daily_token_limit=1000,
                max_proposed_tasks=2,
            )
        )

        # 1. Same commit SHA -> no_new_commits ($0)
        gh_same = _FakeGitHubAdapter("sha-1", {"src/clean.py": "def ok():\n    return True\n"})
        res1 = await self.uc.execute(proj.id, db=self.db, settings=self.settings, gh=gh_same)
        self.assertEqual(res1.status, "no_new_commits")
        self.assertEqual(res1.tokens_used, 0)

        # 2. Clean diff -> clean_no_llm_needed ($0) and advances checkpoint
        gh_clean = _FakeGitHubAdapter("sha-2", {"src/clean.py": "def ok():\n    return True\n"})
        res2 = await self.uc.execute(proj.id, db=self.db, settings=self.settings, gh=gh_clean)
        self.assertEqual(res2.status, "clean_no_llm_needed")
        self.assertEqual(res2.tokens_used, 0)
        self.assertEqual(self.db.get_project(proj.id).last_scanned_commit_sha, "sha-2")

        # 3. Budget exceeded -> budget_exceeded
        self.db.update_project(proj.id, ProjectUpdate(tokens_used_today=1000))
        res3 = await self.uc.execute(proj.id, db=self.db, settings=self.settings, gh=gh_clean)
        self.assertEqual(res3.status, "budget_exceeded")

    async def test_scanner_proposes_task_and_deduplicates(self) -> None:
        proj = self.db.create_project(
            ProjectCreate(
                name="Scanner App",
                repo_full_name="scan/app",
                last_scanned_commit_sha="sha-0",
            )
        )
        buggy_files = {
            "app/worker.py": "def run():\n    try:\n        do_work()\n    except:\n        pass\n"
        }
        gh_1 = _FakeGitHubAdapter("sha-1", buggy_files)
        res1 = await self.uc.execute(proj.id, db=self.db, settings=self.settings, gh=gh_1)
        self.assertEqual(res1.status, "completed")
        self.assertEqual(res1.tasks_proposed, 1)

        proposed = self.db.list_tasks(project_id=proj.id, status=TaskStatus.PROPOSED)
        self.assertEqual(len(proposed), 1)
        self.assertEqual(proposed[0].source, "scanner")

        # New commit touching same file with same bug -> deduplicated
        gh_2 = _FakeGitHubAdapter("sha-2", buggy_files)
        res2 = await self.uc.execute(proj.id, db=self.db, settings=self.settings, gh=gh_2)
        self.assertEqual(res2.status, "completed")
        self.assertEqual(res2.tasks_proposed, 0)

    def test_scan_endpoint_route(self) -> None:
        proj = self.db.create_project(
            ProjectCreate(
                name="Endpoint Scan",
                repo_full_name="NamiraAulia/gopos-app-scan-test",
            )
        )
        res = self.client.post(f"/api/v1/projects/{proj.id}/scan", json={"max_files": 3})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["project_id"], proj.id)
        self.assertIn(body["status"], ("clean_no_llm_needed", "completed", "no_new_commits"))

    def test_code_health_metrics_and_architecture_violations(self) -> None:
        complex_lines = "\n".join(f"    if x == {i}:\n        pass" for i in range(35))
        many_imports = "\n".join(f"import mod_{i}" for i in range(11))
        many_funcs = "\n".join(f"def helper_{i}(v):\n    return v + {i}" for i in range(16))

        files = {
            "backend/app/domain/bad_entity.py": "from app.infrastructure.db import client\nclass Entity:\n    pass\n",
            "backend/app/services/heavy.py": f"{many_imports}\ndef big(x):\n{complex_lines}\n{many_funcs}\n",
            "backend/app/services/dup_a.py": (
                "def compute_a(items):\n"
                "    total_val = 0\n"
                "    filtered_items = [item for item in items if item is not None]\n"
                "    for entry in filtered_items:\n"
                "        if entry > 10 and entry < 100:\n"
                "            adjusted_value = entry * 2 + 15\n"
                "            total_val += adjusted_value\n"
                "    return total_val\n"
            ),
            "backend/app/services/dup_b.py": (
                "def compute_b(items):\n"
                "    total_val = 0\n"
                "    filtered_items = [item for item in items if item is not None]\n"
                "    for entry in filtered_items:\n"
                "        if entry > 10 and entry < 100:\n"
                "            adjusted_value = entry * 2 + 15\n"
                "            total_val += adjusted_value\n"
                "    return total_val\n"
            ),
            "backend/app/services/unused_mod.py": "def orphan_helper_fn(x):\n    return x * 3\n",
        }
        report = StaticPreFilter.compute_health_report(files)
        categories = {sig.category for sig in report.issues}
        self.assertIn("architecture_violation", categories)
        self.assertIn("high_complexity", categories)
        self.assertIn("highly_coupled", categories)
        self.assertIn("large_file", categories)
        self.assertIn("similar_code_blocks", categories)
        self.assertIn("unused_function", categories)
        self.assertLess(report.health_score, 100)
        self.assertGreater(report.health_score, 50)
        self.assertGreater(report.total_functions, 16)
        self.assertGreater(report.total_loc, 50)

    def test_health_score_is_normalized_and_ignores_info_only_categories(self) -> None:
        files = {
            f"backend/app/mod_{i}.py": f"# TODO: clean up\n@route\ndef fn_{i}(x):\n    return x + {i}\n"
            for i in range(20)
        }
        report = StaticPreFilter.compute_health_report(files)
        self.assertEqual(report.health_score, 100)
        self.assertEqual(report.grade, "A")
        self.assertEqual(report.issue_counts.get("todo_fixme"), 20)

    def test_python_docstring_with_and_or_does_not_trigger_high_complexity(self) -> None:
        prose = " and ".join(["or if for while except"] * 20)
        files = {
            "backend/app/domain/clean_doc.py": (
                f'"""\n{prose}\n"""\n\n'
                "def simple_fn(x: int) -> int:\n"
                f'    """{prose}"""\n'
                "    return x + 1\n"
            )
        }
        signals = StaticPreFilter.scan_files(files)
        categories = [s.category for s in signals]
        self.assertNotIn("high_complexity", categories)

    def test_syntax_error_reports_actual_lineno_and_30_line_context(self) -> None:
        lines = [f"x_{i} = {i}" for i in range(1, 221)]
        lines[199] = "def broken(:"  # line 200
        files = {"backend/app/broken_mod.py": "\n".join(lines)}
        signals = StaticPreFilter.scan_files(files)
        syn = [s for s in signals if s.category == "syntax_error"]
        self.assertEqual(len(syn), 1)
        self.assertEqual(syn[0].line_number, 200)
        self.assertIn("170:", syn[0].snippet)
        self.assertIn("200:", syn[0].snippet)
        self.assertIn("220:", syn[0].snippet)

    def test_python_ast_scan_avoids_string_and_docstring_false_positives(self) -> None:
        files = {
            "backend/app/infrastructure/ai/auditor.py": (
                '"""\n'
                "Rule: blocks eval(x), exec(y), except Exception: pass, and TODO/FIXME.\n"
                '"""\n'
                'PATTERN = r"\\b(eval|exec)\\s*\\("\n'
                "def safe_check(model):\n"
                "    # TODO: refine heuristic\n"
                "    return model.eval()\n"
            )
        }
        signals = StaticPreFilter.scan_files(files)
        categories = [s.category for s in signals]
        self.assertNotIn("code_injection_risk", categories)
        self.assertNotIn("swallowed_exception", categories)
        self.assertEqual(categories.count("todo_fixme"), 1)

    def test_partial_scan_skips_unused_function_false_positives(self) -> None:
        files = {
            f"backend/app/services/mod_{i}.py": f"def service_fn_{i}(x):\n    return x + {i}\n"
            for i in range(6)
        }
        report = StaticPreFilter.compute_health_report(files, is_partial_scan=True)
        self.assertNotIn("unused_function", report.issue_counts)
        self.assertEqual(report.health_score, 100)
