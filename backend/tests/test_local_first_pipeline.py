from __future__ import annotations

import inspect
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.infrastructure.ai.gemini_engine import GeminiEngine
from app.infrastructure.ai.openrouter_engine import OpenRouterEngine
from app.infrastructure.github.adapter import GitHubAdapter


class LocalFirstPipelineTests(unittest.TestCase):
    """Verify Option A optimizations: local-first repo reader and bounded tool rounds."""

    def test_github_adapter_local_workspace_reads_and_searches_locally(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "backend").mkdir()
            (root / "backend" / "sample.py").write_text(
                "def greet_user(name: str) -> str:\n    return f'Hello {name}'\n",
                encoding="utf-8",
            )

            adapter = GitHubAdapter(
                token="ghp_dummy_offline",
                repo_full_name="owner/repo",
                local_workspace_dir=tmpdir,
            )

            listing = adapter.list_directory("")
            names = [item["name"] for item in listing]
            self.assertIn("backend", names)

            file_res = adapter.read_file("backend/sample.py")
            self.assertIn("greet_user", file_res.get("content", ""))
            self.assertEqual(file_res.get("total_lines"), 2)

            search_res = adapter.search_code("greet_user")
            self.assertEqual(len(search_res), 1)
            self.assertEqual(search_res[0]["path"], "backend/sample.py")

            # Path traversal outside workspace must be blocked
            self.assertIsNone(adapter._resolve_local_path("../outside.txt"))

    def test_github_adapter_offline_without_workspace_keeps_mock_files(self) -> None:
        adapter = GitHubAdapter(
            token="ghp_dummy_offline",
            repo_full_name="NamiraAulia/gopos-app",
        )
        self.assertIsNone(adapter._local_root)
        res = adapter.read_file("package.json")
        self.assertIn("gopos-app", res.get("content", ""))

    def test_engines_support_max_tool_rounds_kwarg(self) -> None:
        gemini_sig = inspect.signature(GeminiEngine.run_exploration)
        openrouter_sig = inspect.signature(OpenRouterEngine.run_exploration)
        self.assertIn("max_tool_rounds", gemini_sig.parameters)
        self.assertIn("max_tool_rounds", openrouter_sig.parameters)

    def test_resolve_targeted_test_command_falls_back_to_importing_tests(self) -> None:
        from app.domain.patch import PatchAction, PatchSet
        from app.use_cases.patch_generator import _resolve_targeted_test_command

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "backend" / "tests").mkdir(parents=True)
            (root / "backend" / "tests" / "test_step1.py").write_text(
                "from app.infrastructure.ai.ast_verifier import verify_patch_set\n",
                encoding="utf-8",
            )
            (root / "backend" / "tests" / "test_unrelated.py").write_text(
                "import unittest\n",
                encoding="utf-8",
            )
            patch_set = PatchSet(
                task_id="t1",
                summary="s",
                actions=[
                    PatchAction(
                        file_path="backend/app/infrastructure/ai/ast_verifier.py",
                        search_block="a",
                        replace_block="b",
                        explanation="e",
                    )
                ],
            )
            cmd = _resolve_targeted_test_command(patch_set, tmpdir, None)
            self.assertIsNotNone(cmd)
            self.assertIn("tests/test_step1.py", cmd)
            self.assertNotIn("tests/test_unrelated.py", cmd)

    def test_qa_skips_nonexistent_planned_files_from_required_files(self) -> None:
        from datetime import datetime, timezone
        from app.domain.patch import PatchAction, PatchSet
        from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
        from app.domain.task import TaskRecord, TaskStatus
        from app.infrastructure.ai.qa_reviewer import review_patch_against_plan

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "backend" / "app").mkdir(parents=True)
            (root / "backend" / "app" / "target.py").write_text("x = 1\n", encoding="utf-8")

            now = datetime.now(timezone.utc)
            task = TaskRecord(
                id="task-qa-align-1",
                title="Refactor target",
                description="Update backend/app/target.py",
                repo_full_name="owner/repo",
                status=TaskStatus.APPROVED,
                created_at=now,
                updated_at=now,
            )
            plan = StandardPlan(
                task_id=task.id,
                problem_summary="Complex code",
                knowns=[],
                unknowns=[],
                options=[
                    PlanOption(
                        id="B",
                        title="Standard Fix",
                        steps=["Refactor target.py", "Add new test file"],
                        affected_files=["backend/app/target.py", "backend/tests/test_new_target.py"],
                        estimated_effort="30m",
                        risks="Low",
                    )
                ],
                impact=ImpactAssessment(
                    functionality="Same", data_integrity="Safe", performance="Same", security="Safe"
                ),
                recommendation="Option B",
                recommendation_reason="Best",
                selected_option="B",
            )
            patch_set = PatchSet(
                task_id=task.id,
                summary="Refactor target",
                actions=[
                    PatchAction(
                        file_path="backend/app/target.py",
                        search_block="x = 1",
                        replace_block="x = 2",
                        explanation="Update x",
                    )
                ],
            )
            report = review_patch_against_plan(
                patch_set, plan=plan, task=task, language="id", workspace_dir=tmpdir
            )
            self.assertTrue(report.passed)
            self.assertTrue(report.plan_alignment_passed)

    def test_qa_still_requires_existing_planned_files(self) -> None:
        from datetime import datetime, timezone
        from app.domain.patch import PatchAction, PatchSet
        from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
        from app.domain.task import TaskRecord, TaskStatus
        from app.infrastructure.ai.qa_reviewer import review_patch_against_plan

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "backend" / "app").mkdir(parents=True)
            (root / "backend" / "tests").mkdir(parents=True)
            (root / "backend" / "app" / "target.py").write_text("x = 1\n", encoding="utf-8")
            (root / "backend" / "tests" / "test_target.py").write_text("assert True\n", encoding="utf-8")

            now = datetime.now(timezone.utc)
            task = TaskRecord(
                id="task-qa-align-2",
                title="Refactor target",
                description="Update backend/app/target.py",
                repo_full_name="owner/repo",
                status=TaskStatus.APPROVED,
                created_at=now,
                updated_at=now,
            )
            plan = StandardPlan(
                task_id=task.id,
                problem_summary="Complex code",
                knowns=[],
                unknowns=[],
                options=[
                    PlanOption(
                        id="B",
                        title="Standard Fix",
                        steps=["Refactor target.py", "Update test_target.py"],
                        affected_files=["backend/app/target.py", "backend/tests/test_target.py"],
                        estimated_effort="30m",
                        risks="Low",
                    )
                ],
                impact=ImpactAssessment(
                    functionality="Same", data_integrity="Safe", performance="Same", security="Safe"
                ),
                recommendation="Option B",
                recommendation_reason="Best",
                selected_option="B",
            )
            patch_set = PatchSet(
                task_id=task.id,
                summary="Refactor target only",
                actions=[
                    PatchAction(
                        file_path="backend/app/target.py",
                        search_block="x = 1",
                        replace_block="x = 2",
                        explanation="Update x",
                    )
                ],
            )
            report = review_patch_against_plan(
                patch_set, plan=plan, task=task, language="id", workspace_dir=tmpdir
            )
            self.assertFalse(report.passed)
            self.assertFalse(report.plan_alignment_passed)

    def test_format_missing_planned_files_notice(self) -> None:
        from app.infrastructure.ai.engine_common import format_missing_planned_files_notice

        notice = format_missing_planned_files_notice(["backend/tests/test_new.py"])
        self.assertIn("backend/tests/test_new.py", notice)
        self.assertIn("do NOT exist", notice)

    def test_qa_review_populates_before_after_health_delta(self) -> None:
        from datetime import datetime, timezone
        from app.domain.patch import PatchAction, PatchSet
        from app.domain.task import TaskRecord, TaskStatus
        from app.infrastructure.ai.qa_reviewer import review_patch_against_plan

        now = datetime.now(timezone.utc)
        task = TaskRecord(
            id="task-health-delta-1",
            title="[HEALTH] Refactor todo_fixme in backend/app/sample.py",
            description="**Category:** todo_fixme\nDetected todo_fixme at backend/app/sample.py:2",
            repo_full_name="owner/repo",
            status=TaskStatus.APPROVED,
            created_at=now,
            updated_at=now,
        )
        patch_set = PatchSet(
            task_id=task.id,
            summary="Remove leftover TODO marker",
            actions=[
                PatchAction(
                    file_path="backend/app/sample.py",
                    search_block="def sample_fn():\n    # TODO: clean up\n    return 1",
                    replace_block="def sample_fn():\n    return 1",
                    explanation="Removed TODO comment",
                )
            ],
        )
        report = review_patch_against_plan(
            patch_set,
            task=task,
            language="id",
            pre_patch_files={"backend/app/sample.py": "def sample_fn():\n    # TODO: clean up\n    return 1\n"},
        )
        self.assertTrue(report.passed)
        self.assertIsNotNone(report.health_delta)
        self.assertEqual(report.health_delta["category"], "todo_fixme")
        self.assertEqual(report.health_delta["before_count"], 1)
        self.assertEqual(report.health_delta["after_count"], 0)
        self.assertTrue(report.health_delta["resolved"])

    def test_resolve_targeted_test_command_caps_at_five_and_skips_non_python(self):
        import tempfile
        from pathlib import Path
        from app.domain.patch import PatchAction, PatchSet
        from app.use_cases.patch_generator import _resolve_targeted_test_command

        with tempfile.TemporaryDirectory() as tmpdir:
            tests_dir = Path(tmpdir) / "backend" / "tests"
            tests_dir.mkdir(parents=True)
            for idx in range(7):
                (tests_dir / f"test_plan_{idx}.py").write_text("import unittest\n", encoding="utf-8")

            py_patch = PatchSet(
                task_id="t-py",
                summary="Refactor plan",
                actions=[
                    PatchAction(
                        file_path="backend/app/domain/plan.py",
                        search_block="a",
                        replace_block="b",
                        explanation="Update",
                    )
                ],
            )
            cmd_py = _resolve_targeted_test_command(py_patch, tmpdir, None)
            self.assertIsNotNone(cmd_py)
            self.assertEqual(cmd_py[1:3], ["-m", "unittest"])
            self.assertEqual(len(cmd_py[3:]), 5)

            ts_patch = PatchSet(
                task_id="t-ts",
                summary="Update frontend UI",
                actions=[
                    PatchAction(
                        file_path="frontend/src/components/RCAPanel.tsx",
                        search_block="a",
                        replace_block="b",
                        explanation="Update UI",
                    )
                ],
            )
            cmd_ts = _resolve_targeted_test_command(ts_patch, tmpdir, None)
            self.assertIsNotNone(cmd_ts)
            self.assertEqual(cmd_ts[1], "-c")

            (Path(tmpdir) / "frontend" / "node_modules").mkdir(parents=True, exist_ok=True)
            with patch("shutil.which", return_value="/usr/local/bin/npm"):
                cmd_ts_build = _resolve_targeted_test_command(ts_patch, tmpdir, None)
            self.assertEqual(cmd_ts_build, ["npm", "--prefix", "frontend", "run", "build"])


if __name__ == "__main__":
    unittest.main()
