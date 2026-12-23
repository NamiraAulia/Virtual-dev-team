import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

from app.config import Settings
from app.domain.patch import PatchAction, PatchSet
from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.ai.sandbox_runner import run_sandbox_tests
from app.use_cases.patch_generator import PatchGeneratorUseCase


class TestSandboxRunner(unittest.TestCase):
    def _create_sample_project(self, root: Path) -> None:
        (root / "app.py").write_text(
            "def add(a: int, b: int) -> int:\n    return a - b  # intentional bug\n",
            encoding="utf-8",
        )
        tests_dir = root / "tests"
        tests_dir.mkdir(parents=True, exist_ok=True)
        (tests_dir / "test_app.py").write_text(
            "import unittest\n"
            "from app import add\n\n"
            "class TestApp(unittest.TestCase):\n"
            "    def test_add(self):\n"
            "        self.assertEqual(add(2, 3), 5)\n",
            encoding="utf-8",
        )

    def test_sandbox_applies_patch_and_passes_without_mutating_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = Path(tmp)
            self._create_sample_project(project_dir)

            patch_set = PatchSet(
                task_id="task-sandbox-1",
                summary="Fix add function",
                actions=[
                    PatchAction(
                        file_path="app.py",
                        search_block="    return a - b  # intentional bug",
                        replace_block="    return a + b",
                        explanation="Use addition instead of subtraction",
                    )
                ],
                confidence_score=90.0,
            )

            result = run_sandbox_tests(patch_set, workspace_dir=project_dir)
            self.assertTrue(result.passed)
            self.assertEqual(result.stage, "completed")
            self.assertEqual(result.exit_code, 0)
            self.assertIn("app.py", result.applied_files)

            # Original workspace must remain untouched
            original_content = (project_dir / "app.py").read_text(encoding="utf-8")
            self.assertIn("a - b", original_content)

    def test_sandbox_catches_failing_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = Path(tmp)
            self._create_sample_project(project_dir)

            bad_patch = PatchSet(
                task_id="task-sandbox-1",
                summary="Wrong fix",
                actions=[
                    PatchAction(
                        file_path="app.py",
                        search_block="    return a - b  # intentional bug",
                        replace_block="    return a * b",
                        explanation="Try multiplication",
                    )
                ],
                confidence_score=90.0,
            )

            result = run_sandbox_tests(bad_patch, workspace_dir=project_dir)
            self.assertFalse(result.passed)
            self.assertEqual(result.stage, "completed")
            self.assertNotEqual(result.exit_code, 0)
            self.assertIsNotNone(result.error_summary)
            self.assertIn("AssertionError", result.error_summary)

    def test_sandbox_blocks_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = Path(tmp)
            self._create_sample_project(project_dir)

            evil_patch = PatchSet(
                task_id="task-sandbox-1",
                summary="Path traversal attempt",
                actions=[
                    PatchAction(
                        file_path="../../evil.py",
                        search_block="x = 1",
                        replace_block="print('pwned')",
                        explanation="Attempt path traversal",
                    )
                ],
            )

            result = run_sandbox_tests(evil_patch, workspace_dir=project_dir)
            self.assertFalse(result.passed)
            self.assertEqual(result.stage, "apply_patch")
            self.assertIn("Path traversal blocked", result.error_summary or "")


class TestPatchGeneratorSandboxSelfRepair(unittest.IsolatedAsyncioTestCase):
    def _make_task(self) -> TaskRecord:
        now = datetime.now(timezone.utc)
        return TaskRecord(
            id="task-sandbox-1",
            title="Fix add() bug",
            description="add(2, 3) returns -1 instead of 5",
            source="manual",
            status=TaskStatus.APPROVED,
            repo_full_name="owner/repo",
            created_at=now,
            updated_at=now,
        )

    def _make_db(self, task: TaskRecord) -> MagicMock:
        db = MagicMock()
        db.get_task.return_value = task
        db.get_plan.return_value = None
        db.get_logs_by_task.return_value = []
        db.update_task_status.return_value = task
        return db

    async def test_self_repair_loop_succeeds_on_second_attempt(self):
        task = self._make_task()
        db = self._make_db(task)
        settings = Settings(
            google_generative_ai_api_key="dummy-key",
            github_personal_access_token="dummy-gh",
        )

        recorded_contexts: list[str | None] = []
        attempt_counter = {"count": 0}

        class FakeEngine:
            model_name = "fake-model"

            def __init__(self, **kwargs):
                pass

            async def run_exploration(self, t, db=None, language="en", plan_context=None, plan_affected_files=None):
                recorded_contexts.append(plan_context)
                attempt_counter["count"] += 1
                return PatchSet(
                    task_id=t.id,
                    summary=f"Attempt {attempt_counter['count']}",
                    actions=[
                        PatchAction(
                            file_path="app.py",
                            search_block="a - b",
                            replace_block="a + b" if attempt_counter["count"] >= 2 else "a * b",
                            explanation="Fix add() operator",
                        )
                    ],
                    confidence_score=88.0,
                )

        def fake_sandbox_runner(patch_set: PatchSet, workspace_dir=".", test_command=None):
            from app.infrastructure.ai.sandbox_runner import SandboxTestResult

            if "a + b" in patch_set.actions[0].replace_block:
                return SandboxTestResult(passed=True, stage="completed", exit_code=0, applied_files=["app.py"])
            return SandboxTestResult(
                passed=False,
                stage="completed",
                exit_code=1,
                applied_files=["app.py"],
                error_summary="AssertionError: 6 != 5",
            )

        uc = PatchGeneratorUseCase(
            engine_factory=FakeEngine,
            github_factory=MagicMock(),
            sandbox_runner=fake_sandbox_runner,
            max_sandbox_repairs=2,
        )

        _, final_patch = await uc.execute(task.id, db=db, settings=settings, language="en")

        self.assertEqual(attempt_counter["count"], 2)
        self.assertIn("SANDBOX TEST FAILURE (Attempt 1)", recorded_contexts[1] or "")
        self.assertTrue(final_patch.verification_details["sandbox_test"]["passed"])
        self.assertEqual(final_patch.verification_details["sandbox_repair_attempts"], 1)

    async def test_exhausted_self_repair_caps_confidence_score(self):
        task = self._make_task()
        db = self._make_db(task)
        settings = Settings(
            google_generative_ai_api_key="dummy-key",
            github_personal_access_token="dummy-gh",
        )

        class AlwaysFailingEngine:
            model_name = "fake-model"

            def __init__(self, **kwargs):
                pass

            async def run_exploration(self, t, db=None, language="en", plan_context=None, plan_affected_files=None):
                return PatchSet(
                    task_id=t.id,
                    summary="Still broken",
                    actions=[
                        PatchAction(
                            file_path="app.py",
                            search_block="a - b",
                            replace_block="a * b",
                            explanation="Broken fix",
                        )
                    ],
                    confidence_score=92.0,
                )

        def always_fail_sandbox(patch_set: PatchSet, workspace_dir=".", test_command=None):
            from app.infrastructure.ai.sandbox_runner import SandboxTestResult

            return SandboxTestResult(
                passed=False,
                stage="completed",
                exit_code=1,
                applied_files=["app.py"],
                error_summary="AssertionError: 6 != 5",
            )

        uc = PatchGeneratorUseCase(
            engine_factory=AlwaysFailingEngine,
            github_factory=MagicMock(),
            sandbox_runner=always_fail_sandbox,
            max_sandbox_repairs=1,
        )

        _, final_patch = await uc.execute(task.id, db=db, settings=settings, language="en")

        self.assertFalse(final_patch.verification_details["sandbox_test"]["passed"])
        self.assertEqual(final_patch.verification_details["sandbox_repair_attempts"], 1)
        self.assertLessEqual(final_patch.confidence_score, 35.0)

    def test_sandbox_timeout_sets_timeout_status_and_policy_routes_human_review(self):
        import os
        from unittest.mock import patch as mock_patch
        import subprocess
        from app.infrastructure.ai.policy_gate import evaluate_patch_risk
        from app.infrastructure.ai.sandbox_runner import run_sandbox_tests

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tests").mkdir()
            (root / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
            patch_set = PatchSet(
                task_id="t-timeout",
                summary="Noop",
                actions=[
                    PatchAction(
                        file_path="app.py",
                        search_block="return 1",
                        replace_block="return 2",
                        explanation="Change",
                    )
                ],
            )
            with mock_patch.dict(os.environ, {"GOOGLE_GENERATIVE_AI_API_KEY": "secret-should-not-leak"}):
                with mock_patch(
                    "app.infrastructure.ai.sandbox_runner.subprocess.run",
                    side_effect=subprocess.TimeoutExpired(cmd=["python3"], timeout=5),
                ) as mock_run:
                    res = run_sandbox_tests(patch_set, workspace_dir=root, timeout_seconds=5)
                    called_env = mock_run.call_args.kwargs["env"]
                    self.assertNotIn("GOOGLE_GENERATIVE_AI_API_KEY", called_env)
                    self.assertIn("PYTHONPATH", called_env)

            self.assertFalse(res.passed)
            self.assertEqual(res.stage, "timeout")
            self.assertEqual(res.status, "timeout")

            patch_set.confidence_score = 90.0
            patch_set.verification_details = {
                "qa_review": {"passed": True, "verdict": "approved", "security_passed": True},
                "sandbox_test": res.to_dict(),
            }
            decision = evaluate_patch_risk(patch_set)
            self.assertEqual(decision.decision, "human_review")
            self.assertIn("sandbox_timeout", decision.rules_triggered)
            self.assertNotIn("sandbox_tests_failed", decision.rules_triggered)

    async def test_fallback_engine_used_for_repair_after_primary_failure(self):
        from datetime import datetime, timezone
        from unittest.mock import AsyncMock, patch as mock_patch
        from app.config import Settings
        from app.domain.task import TaskRecord, TaskStatus
        from app.infrastructure.ai.sandbox_runner import SandboxTestResult
        from app.use_cases.patch_generator import PatchGeneratorUseCase

        now = datetime.now(timezone.utc)
        task = TaskRecord(
            id="t-fallback-repair",
            title="Fix bug",
            description="Fix bug",
            repo_full_name="NamiraAulia/gopos-app",
            status=TaskStatus.APPROVED,
            created_at=now,
            updated_at=now,
        )
        db = MagicMock()
        db.get_task.return_value = task
        db.get_plan.return_value = None
        db.update_task_status.return_value = task
        settings = Settings(
            google_generative_ai_api_key="AIzaDummyKey",
            openrouter_api_key="sk-or-dummy",
            sandbox_workspace_dir=".",
        )

        from app.infrastructure.ai.openrouter_engine import OpenRouterEngine

        class PrimaryFailingEngine(OpenRouterEngine):
            def __init__(self, **kwargs):
                self.model_name = "deepseek-v4.1-flash"

            async def run_exploration(self, *args, **kwargs):
                raise RuntimeError("Primary engine down")

        fallback_calls = []

        class FallbackEngine:
            def __init__(self, **kwargs):
                pass

            async def run_exploration(self, t, **kwargs):
                fallback_calls.append(kwargs)
                return PatchSet(
                    task_id=t.id,
                    summary="Fallback patch",
                    actions=[
                        PatchAction(
                            file_path="app.py",
                            search_block="return 1",
                            replace_block="return 2" if len(fallback_calls) == 1 else "return 3",
                            explanation="Fix",
                        )
                    ],
                )

        sandbox_calls = 0

        def sandbox_then_pass(patch_set, workspace_dir=".", test_command=None):
            nonlocal sandbox_calls
            sandbox_calls += 1
            if sandbox_calls == 1:
                return SandboxTestResult(passed=False, stage="completed", exit_code=1, error_summary="Fail 1")
            return SandboxTestResult(passed=True, stage="completed", exit_code=0, applied_files=["app.py"])

        uc = PatchGeneratorUseCase(
            engine_factory=lambda **kw: FallbackEngine(**kw),
            github_factory=lambda **kw: MagicMock(),
            sandbox_runner=sandbox_then_pass,
            max_sandbox_repairs=1,
        )
        with mock_patch.object(uc, "_resolve_engine", return_value=PrimaryFailingEngine()):
            with mock_patch("app.use_cases.patch_generator.task_event_bus.publish", new=AsyncMock()):
                _, final_patch = await uc.execute(task.id, db=db, settings=settings, language="en")

        self.assertEqual(len(fallback_calls), 2)
        self.assertTrue(final_patch.verification_details["sandbox_test"]["passed"])

    def test_sandbox_rejects_duplicate_search_block(self) -> None:
        import tempfile
        from pathlib import Path
        from app.infrastructure.ai.sandbox_runner import _apply_patch_set_to_dir

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "dup.py"
            target.write_text("x = 1\ny = 2\nx = 1\n", encoding="utf-8")
            ps = PatchSet(
                task_id="t-dup",
                summary="Duplicate block",
                actions=[
                    PatchAction(
                        file_path="dup.py",
                        search_block="x = 1",
                        replace_block="x = 99",
                        explanation="Should fail",
                    )
                ],
            )
            ok, _, err = _apply_patch_set_to_dir(ps, Path(tmp))
            self.assertFalse(ok)
            self.assertIn("matched 2 times", err or "")

    def test_sandbox_runs_targeted_backend_tests_from_backend_cwd(self) -> None:
        import sys
        import tempfile
        from pathlib import Path
        from app.infrastructure.ai.sandbox_runner import run_sandbox_tests

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "backend" / "app").mkdir(parents=True)
            (root / "backend" / "tests").mkdir(parents=True)
            (root / "backend" / "app" / "__init__.py").write_text("", encoding="utf-8")
            (root / "backend" / "app" / "calc.py").write_text(
                "def add(a: int, b: int) -> int:\n    return a - b\n",
                encoding="utf-8",
            )
            (root / "backend" / "tests" / "test_calc.py").write_text(
                "import unittest\nfrom app.calc import add\n\nclass TestCalc(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
                encoding="utf-8",
            )
            ps = PatchSet(
                task_id="t-backend-cwd",
                summary="Fix add",
                actions=[
                    PatchAction(
                        file_path="backend/app/calc.py",
                        search_block="    return a - b",
                        replace_block="    return a + b",
                        explanation="Fix addition",
                    )
                ],
            )
            res = run_sandbox_tests(
                ps,
                workspace_dir=root,
                test_command=[sys.executable, "-m", "unittest", "tests/test_calc.py"],
                timeout_seconds=10,
            )
            self.assertTrue(res.passed, msg=res.error_summary)
            self.assertEqual(res.stage, "completed")
            self.assertEqual(res.status, "passed")
