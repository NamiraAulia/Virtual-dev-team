from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
from app.domain.project import ProjectAutonomyLevel, ProjectCreate
from app.domain.task import ExecutionMode, TaskCreate, TaskStatus
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.security.auth import Principal, verify_api_key
from app.main import app
from app.presentation.api_v1.webhooks.github import _handle_check_run_success
from app.use_cases.autonomous_decision import AutonomousDecisionService
from app.use_cases.patch_generator import InvalidTaskStatusError, PatchGeneratorUseCase


class TestProjectAutonomyPolicy(unittest.TestCase):
    def setUp(self) -> None:
        SupabaseClient._offline_mode = True
        SupabaseClient._initialized = True
        SupabaseClient._mem_projects.clear()
        SupabaseClient._mem_tasks.clear()
        SupabaseClient._plans_cache.clear()
        SupabaseClient._mem_logs.clear()
        self.db = SupabaseClient(url="http://offline", key="offline")
        self._orig_overrides = dict(app.dependency_overrides)
        self.settings = Settings(
            google_generative_ai_api_key="test-key",
            github_personal_access_token="test-gh",
            supabase_url="http://offline",
            supabase_service_role_key="offline",
            autonomous_mode=True,
            autonomous_auto_merge=True,
            autonomous_kill_switch=False,
        )

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(self._orig_overrides)

    def test_pr_only_project_halts_auto_merge_even_when_global_flag_enabled(self) -> None:
        project = self.db.create_project(
            ProjectCreate(
                name="My Side Project",
                repo_full_name="owner/side-project",
                autonomy_level=ProjectAutonomyLevel.PR_ONLY,
            )
        )
        task = self.db.create_task(
            TaskCreate(
                title="Auto-fix null pointer",
                description="Fix crash",
                repo_full_name="owner/side-project",
                project_id=project.id,
            )
        )
        self.db.update_task_status(
            task.id,
            TaskStatus.PR_CREATED,
            pr_number=42,
            pr_url="https://github.com/owner/side-project/pull/42",
            verification_breakdown={"policy_decision": {"decision": "auto_approve"}},
        )

        payload = {"repository": {"full_name": "owner/side-project"}}
        check_run = {
            "name": "pytest",
            "pull_requests": [{"number": 42, "head": {"ref": f"ai-auto/{task.id[:8]}"}}],
            "check_suite": {"head_branch": f"ai-auto/{task.id[:8]}"},
        }

        with patch("app.presentation.api_v1.webhooks.github.GitHubAdapter") as mock_gh:
            resp = asyncio.run(_handle_check_run_success(payload, check_run, self.db, self.settings))
            self.assertEqual(resp.status, "halted_by_project_policy")
            mock_gh.assert_not_called()

        refreshed = self.db.get_task(task.id)
        self.assertIsNotNone(refreshed)
        self.assertEqual(refreshed.status, TaskStatus.PR_CREATED)

    def test_analysis_only_project_blocks_patch_and_autonomous_decision(self) -> None:
        project = self.db.create_project(
            ProjectCreate(
                name="Work Production Repo",
                repo_full_name="company/prod-app",
                autonomy_level=ProjectAutonomyLevel.ANALYSIS_ONLY,
            )
        )
        task = self.db.create_task(
            TaskCreate(
                title="Feature request",
                description="New discount rule",
                repo_full_name="company/prod-app",
                project_id=project.id,
                execution_mode=ExecutionMode.PLAN_THEN_PATCH,
            )
        )
        task = self.db.update_task_status(task.id, TaskStatus.PLAN_READY) or task
        plan = StandardPlan(
            task_id=task.id,
            problem_summary="Summary",
            options=[
                PlanOption(
                    id="B",
                    title="Option B",
                    steps=["Step 1"],
                    affected_files=["src/app.py"],
                    estimated_effort="Low",
                    risks="Low",
                )
            ],
            impact=ImpactAssessment(
                functionality="Low",
                data_integrity="Safe",
                performance="Neutral",
                security="Safe",
            ),
            recommendation="Option B",
            recommendation_reason="Balanced",
        )
        self.db.save_plan(plan)

        mock_patch_gen = MagicMock()
        mock_patch_gen.execute = AsyncMock()
        svc = AutonomousDecisionService(patch_generator=mock_patch_gen)
        updated_task, patch_set = asyncio.run(
            svc.maybe_auto_decide(task=task, plan=plan, db=self.db, settings=self.settings)
        )
        self.assertIsNone(patch_set)
        self.assertEqual(updated_task.status, TaskStatus.PLAN_READY)
        mock_patch_gen.execute.assert_not_called()

        with self.assertRaises(InvalidTaskStatusError):
            asyncio.run(PatchGeneratorUseCase().execute(task_id=task.id, db=self.db, settings=self.settings))

    def test_project_api_defaults_to_pr_only_and_supports_patch_update(self) -> None:
        app.dependency_overrides[verify_api_key] = lambda: Principal(
            kind="api_key", subject="test-owner"
        )
        client = TestClient(app)

        create_resp = client.post(
            "/api/v1/projects",
            json={"name": "Personal App", "repo_full_name": "owner/personal-app"},
        )
        self.assertEqual(create_resp.status_code, 201)
        created = create_resp.json()
        self.assertEqual(created["autonomy_level"], "pr_only")

        patch_resp = client.patch(
            f"/api/v1/projects/{created['id']}",
            json={"autonomy_level": "analysis_only"},
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertEqual(patch_resp.json()["autonomy_level"], "analysis_only")

    def test_static_pre_filter_detects_security_and_swallowed_exception_patterns(self) -> None:
        from app.infrastructure.ai.repo_scanner import StaticPreFilter

        signals = StaticPreFilter.scan_files(
            {
                "backend/app/service.py": (
                    "import requests\n"
                    "def fetch(url):\n"
                    "    try:\n"
                    "        return requests.get(url, verify=False)\n"
                    "    except Exception:\n"
                    "        pass\n"
                ),
                "frontend/src/Widget.tsx": (
                    "export function Widget({ html }: { html: string }) {\n"
                    "  return <div dangerouslySetInnerHTML={{ __html: html }} />;\n"
                    "}\n"
                ),
                "internal/repo/order.go": (
                    "package repo\n"
                    "import (\n"
                    '  "crypto/tls"\n'
                    '  "fmt"\n'
                    ")\n"
                    "type OrderRepo struct{}\n"
                    "func (r *OrderRepo) Find(id string) string {\n"
                    "  _ = &tls.Config{InsecureSkipVerify: true}\n"
                    '  return fmt.Sprintf("SELECT * FROM orders WHERE id = %s", id)\n'
                    "}\n"
                ),
            }
        )
        categories = {s.category for s in signals}
        self.assertIn("tls_verification_disabled", categories)
        self.assertIn("swallowed_exception", categories)
        self.assertIn("code_injection_risk", categories)
        self.assertIn("sql_string_interpolation", categories)

        repo_map = StaticPreFilter.build_repo_map(
            {"internal/repo/order.go": "package repo\ntype OrderRepo struct{}\nfunc (r *OrderRepo) Find() {}\n"}
        )
        self.assertIn("OrderRepo", repo_map)
        self.assertIn("Find", repo_map)

    def test_repo_scanner_force_rescan_bypasses_no_new_commits(self) -> None:
        from unittest.mock import MagicMock
        from app.domain.project import ProjectCreate, ProjectUpdate
        from app.use_cases.repo_scanner import RepoScannerUseCase

        project = self.db.create_project(
            ProjectCreate(name="Side Project", repo_full_name="owner/side-proj")
        )
        self.db.update_project(project.id, ProjectUpdate(last_scanned_commit_sha="sha-abc123"))

        fake_gh = MagicMock()
        fake_gh.get_head_commit_sha.return_value = "sha-abc123"
        fake_gh.get_changed_files_since.return_value = ["backend/app/api.py"]
        fake_gh.read_full_file = lambda p, _m=fake_gh: _m.read_file(p)
        fake_gh.read_file.return_value = "def run(cmd):\n    return eval(cmd)\n"

        scanner = RepoScannerUseCase()
        # Without force: fast-exits with no_new_commits
        res_normal = asyncio.run(
            scanner.execute(project_id=project.id, db=self.db, settings=self.settings, gh=fake_gh, force=False)
        )
        self.assertEqual(res_normal.status, "no_new_commits")

        # With force=True: bypasses commit check and finds eval() signal
        res_forced = asyncio.run(
            scanner.execute(project_id=project.id, db=self.db, settings=self.settings, gh=fake_gh, force=True)
        )
        self.assertEqual(res_forced.status, "completed")
        self.assertGreaterEqual(res_forced.static_signals_found, 1)
        self.assertEqual(len(res_forced.proposed_task_ids), 1)


if __name__ == "__main__":
    unittest.main()
