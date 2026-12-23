import unittest
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone

from app.config import Settings
from app.domain.task import TaskRecord, TaskStatus
from app.domain.patch import PatchSet, PatchProposal
from app.use_cases.patch_generator import (
    PatchGeneratorUseCase,
    TaskNotFoundError,
    InvalidTaskStatusError,
    ExplorationExecutionError,
)


class TestPatchGeneratorUseCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.mock_db = MagicMock()
        self.mock_settings = Settings(
            google_generative_ai_api_key="test-api-key",
            github_personal_access_token="test-gh-token",
            supabase_url="https://dummy.supabase.co",
            supabase_service_role_key="test-key",
            target_repo="owner/repo",
            sandbox_workspace_dir=None,
        )

        self.sample_task = TaskRecord(
            id="task-uuid-1234",
            title="Fix bug in auth service",
            description="Null pointer exception on login",
            repo_full_name="owner/repo",
            status=TaskStatus.PENDING,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )

        self.exploring_task = self.sample_task.model_copy(update={"status": TaskStatus.EXPLORING})
        self.ready_task = self.sample_task.model_copy(update={"status": TaskStatus.PATCH_READY})

        self.mock_patch_set = PatchSet(
            task_id="task-uuid-1234",
            summary="Fixed null check",
            actions=[
                PatchProposal(
                    file_path="auth.py",
                    search_block="if user:",
                    replace_block="if user is not None:",
                    explanation="Fix NoneType comparison",
                )
            ],
        )

    async def test_execute_success_flow(self):
        # Setup mocks
        self.mock_db.get_task.side_effect = [
            self.sample_task,       # Initial fetch before validation
            self.exploring_task,    # After status set to exploring
            self.ready_task,        # Final fetch
        ]
        self.mock_db.update_task_status.return_value = self.ready_task

        mock_engine = MagicMock()
        mock_engine.run_exploration = AsyncMock(return_value=self.mock_patch_set)
        mock_engine_factory = MagicMock(return_value=mock_engine)

        mock_github = MagicMock()
        mock_github_factory = MagicMock(return_value=mock_github)

        use_case = PatchGeneratorUseCase(
            engine_factory=mock_engine_factory,
            github_factory=mock_github_factory,
        )

        updated_task, patch_set = await use_case.execute(
            task_id="task-uuid-1234",
            db=self.mock_db,
            settings=self.mock_settings,
        )

        self.assertEqual(updated_task.status, TaskStatus.PATCH_READY)
        self.assertEqual(len(patch_set.actions), 1)

        # Verify status transitions
        self.mock_db.update_task_status.assert_any_call("task-uuid-1234", TaskStatus.EXPLORING)
        patch_ready_calls = [
            call
            for call in self.mock_db.update_task_status.call_args_list
            if len(call.args) >= 2 and call.args[1] == TaskStatus.PATCH_READY
        ]
        self.assertEqual(len(patch_ready_calls), 1)
        self.assertEqual(patch_ready_calls[0].args[0], "task-uuid-1234")
        self.assertEqual(patch_ready_calls[0].kwargs.get("summary"), self.mock_patch_set.summary)
        self.assertIn("qa_review", patch_ready_calls[0].kwargs.get("verification_breakdown", {}))

        # Verify patches persisted
        self.mock_db.save_patches.assert_called_once_with(self.mock_patch_set.actions, "task-uuid-1234")

        # Verify engine was invoked with task (status=EXPLORING) and db for audit logging
        mock_engine.run_exploration.assert_called_once_with(self.exploring_task, db=self.mock_db, language="en")

    async def test_execute_task_not_found(self):
        self.mock_db.get_task.return_value = None
        use_case = PatchGeneratorUseCase()

        with self.assertRaises(TaskNotFoundError):
            await use_case.execute(
                task_id="non-existent",
                db=self.mock_db,
                settings=self.mock_settings,
            )

    async def test_execute_invalid_status(self):
        running_task = self.sample_task.model_copy(update={"status": TaskStatus.EXPLORING})
        self.mock_db.get_task.return_value = running_task
        use_case = PatchGeneratorUseCase()

        with self.assertRaises(InvalidTaskStatusError):
            await use_case.execute(
                task_id="task-uuid-1234",
                db=self.mock_db,
                settings=self.mock_settings,
            )

    async def test_execute_exploration_failure_reverts_status(self):
        self.mock_db.get_task.return_value = self.sample_task

        mock_engine = MagicMock()
        mock_engine.run_exploration = AsyncMock(side_effect=RuntimeError("AI API quota exceeded"))
        mock_engine_factory = MagicMock(return_value=mock_engine)

        mock_github = MagicMock()
        mock_github_factory = MagicMock(return_value=mock_github)

        use_case = PatchGeneratorUseCase(
            engine_factory=mock_engine_factory,
            github_factory=mock_github_factory,
        )

        with self.assertRaises(ExplorationExecutionError):
            await use_case.execute(
                task_id="task-uuid-1234",
                db=self.mock_db,
                settings=self.mock_settings,
            )

        # Verify task status was reverted to pending
        self.mock_db.update_task_status.assert_any_call("task-uuid-1234", TaskStatus.PENDING)

    async def test_gate_failure_sets_needs_review_and_non_null_confidence(self) -> None:
        from datetime import datetime, timezone
        from unittest.mock import patch
        from app.domain.patch import PatchAction, PatchSet
        from app.domain.task import TaskRecord
        from app.infrastructure.ai.sandbox_runner import SandboxTestResult

        now = datetime.now(timezone.utc)
        self.mock_db.get_task.return_value = TaskRecord(
            id="task-uuid-1234",
            title="Fix bug",
            description="Fix bug in app.py",
            repo_full_name="owner/repo",
            status=TaskStatus.APPROVED,
            created_at=now,
            updated_at=now,
        )
        self.mock_db.get_plan.return_value = None

        class AlwaysFailPatchEngine:
            model_name = "mock-model"

            async def run_exploration(self, task, **kwargs):
                return PatchSet(
                    task_id=task.id,
                    summary="Attempted fix",
                    confidence_score=None,
                    actions=[
                        PatchAction(
                            file_path="app.py",
                            search_block="def a():\n    return 1",
                            replace_block="def a():\n    return 2",
                            explanation="Fix",
                        )
                    ],
                )

        def fail_sandbox(patch_set, workspace_dir=".", test_command=None):
            return SandboxTestResult(
                passed=False,
                status="failed",
                stage="completed",
                exit_code=1,
                error_summary="Test failed",
            )

        uc = PatchGeneratorUseCase(
            engine_factory=lambda **kw: AlwaysFailPatchEngine(),
            github_factory=lambda **kw: MagicMock(),
            sandbox_runner=fail_sandbox,
            max_sandbox_repairs=5,  # Must be capped at 2 repairs max
        )
        with patch("app.use_cases.patch_generator.task_event_bus.publish", new=AsyncMock()):
            _, final_patch = await uc.execute("task-uuid-1234", db=self.mock_db, settings=self.mock_settings)

        self.assertEqual(final_patch.verification_details["sandbox_repair_attempts"], 2)
        self.assertEqual(final_patch.verification_details["final_gate_status"], "needs_review")
        self.assertIsNotNone(final_patch.confidence_score)
        final_status_call = self.mock_db.update_task_status.call_args_list[-1]
        self.assertEqual(final_status_call.args[1], TaskStatus.NEEDS_REVIEW)
        self.assertIsNotNone(final_status_call.kwargs.get("confidence_score"))


if __name__ == "__main__":
    unittest.main()
