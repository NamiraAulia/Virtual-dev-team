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
