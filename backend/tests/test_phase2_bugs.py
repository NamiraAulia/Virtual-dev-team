import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.patch import PatchProposal, PatchSet
from app.domain.task import TaskCreate, TaskStatus
from app.infrastructure.ai.openrouter_engine import OpenRouterEngine
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.queue.task_queue import TaskQueueWorker, task_queue
from app.main import _process_queued_task, app
from app.use_cases.patch_generator import PatchGeneratorUseCase


class TestPhase2BugFixes(unittest.IsolatedAsyncioTestCase):
    def test_openrouter_parse_patch_set_without_action_modify(self):
        mock_github = MagicMock()
        engine = OpenRouterEngine(api_key="test-key", github_adapter=mock_github)
        raw_json = (
            '{"summary": "Fix null check", "actions": ['
            '{"file_path": "app.py", "search_block": "x = a.b", '
            '"replace_block": "x = a.b if a else None", "explanation": "null safe"}'
            ']}'
        )
        ps = engine._extract_patch_set(raw_json, "t-1")
        self.assertEqual(ps.summary, "Fix null check")
        self.assertEqual(len(ps.actions), 1)
        self.assertEqual(ps.actions[0].file_path, "app.py")

    def test_lifespan_sets_task_queue_processor(self):
        with TestClient(app):
            self.assertIs(task_queue._processor, _process_queued_task)

    def test_duplicate_sentry_webhook_removed(self):
        client = TestClient(app)
        res = client.post("/api/v1/tasks/webhook/sentry", json={"title": "test"})
        self.assertIn(res.status_code, (404, 405))

    async def test_summary_persisted_on_task_record(self):
        with (
            patch.object(SupabaseClient, "_persist_to_file", return_value=None),
            patch.object(SupabaseClient, "_load_from_file", return_value=None),
        ):
            SupabaseClient._offline_mode = True
            SupabaseClient._mem_tasks = {}
            db = SupabaseClient(url="http://mock", key="mock-service-role")
            created = db.create_task(
                TaskCreate(
                    title="Test summary",
                    description="desc",
                    repo_full_name="NamiraAulia/gopos-app",
                )
            )
            mock_engine = MagicMock()
            mock_engine.model_name = "gemini-flash-latest"
            mock_engine.run_exploration = AsyncMock(
                return_value=PatchSet(
                    task_id=created.id,
                    summary="Added null check to header",
                    actions=[
                        PatchProposal(
                            file_path="src/App.tsx",
                            search_block="old",
                            replace_block="new",
                            explanation="fix",
                        )
                    ],
                    confidence_score=95.0,
                )
            )
            use_case = PatchGeneratorUseCase(
                engine_factory=lambda **kw: mock_engine,
                github_factory=lambda **kw: MagicMock(),
            )
            settings = Settings(
                google_generative_ai_api_key="mock",
                github_personal_access_token="ghp_dummy_offline",
                supabase_url="http://mock",
                supabase_service_role_key="mock-service-role",
                sandbox_workspace_dir=None,
            )
            updated, _ = await use_case.execute(created.id, db=db, settings=settings)
            self.assertEqual(updated.status, TaskStatus.PATCH_READY)
            self.assertEqual(updated.summary, "Added null check to header")

    async def test_task_never_stuck_in_exploring_on_unexpected_error(self):
        with (
            patch.object(SupabaseClient, "_persist_to_file", return_value=None),
            patch.object(SupabaseClient, "_load_from_file", return_value=None),
        ):
            SupabaseClient._offline_mode = True
            SupabaseClient._mem_tasks = {}
            db = SupabaseClient(url="http://mock", key="mock-service-role")
            created = db.create_task(
                TaskCreate(
                    title="Test stuck exploring",
                    description="desc",
                    repo_full_name="NamiraAulia/gopos-app",
                )
            )
            mock_engine = MagicMock()
            mock_engine.model_name = "gemini-flash-latest"
            mock_engine.run_exploration = AsyncMock(side_effect=RuntimeError("boom"))

            use_case = PatchGeneratorUseCase(
                engine_factory=lambda **kw: mock_engine,
                github_factory=lambda **kw: MagicMock(),
            )

            settings = Settings(
                google_generative_ai_api_key="mock",
                github_personal_access_token="ghp_dummy_offline",
                supabase_url="http://mock",
                supabase_service_role_key="mock-service-role",
                sandbox_workspace_dir=None,
            )
            with self.assertRaises(RuntimeError):
                await use_case.execute(created.id, db=db, settings=settings)

            reloaded = db.get_task(created.id)
            self.assertIsNotNone(reloaded)
            self.assertEqual(reloaded.status, TaskStatus.PENDING)
            # No synthetic fallback patch may be stored when the AI fails.
            self.assertEqual(db.get_patches_by_task(created.id), [])

    async def test_task_queue_runs_inline_on_vercel_serverless(self):
        processed = []

        async def proc(tid: str) -> None:
            processed.append(tid)

        worker = TaskQueueWorker(throttle_delay=0.0, processor=proc)
        with patch.dict(os.environ, {"VERCEL": "1"}):
            await worker.enqueue("task-vercel-1", priority=1)

        self.assertEqual(processed, ["task-vercel-1"])


if __name__ == "__main__":
    unittest.main()
