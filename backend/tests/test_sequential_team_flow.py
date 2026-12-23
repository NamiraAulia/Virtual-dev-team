import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from tests._auth_helper import auth_headers

from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
from app.domain.task import TaskCreate, TaskRecord, TaskStatus
from app.infrastructure.database.supabase_client import SupabaseClient
from app.main import _process_queued_task, app
from app.presentation.api_v1.tasks import get_db
from app.use_cases.plan_generator import PlanGeneratorUseCase


def _make_task(task_id: str, status: TaskStatus) -> TaskRecord:
    now = datetime.now(timezone.utc)
    return TaskRecord(
        id=task_id,
        title="Fix null pointer in checkout",
        description="Checkout crashes when cart is empty",
        repo_full_name="owner/repo",
        status=status,
        created_at=now,
        updated_at=now,
    )


def _make_plan(task_id: str) -> StandardPlan:
    return StandardPlan(
        task_id=task_id,
        problem_summary="Cart can be None on checkout.",
        root_cause="Missing null guard.",
        options=[
            PlanOption(id="A", title="Quick Guard", steps=["Add if"], affected_files=["a.py"], estimated_effort="Low", risks="Low"),
            PlanOption(id="B", title="Standard Fix", steps=["Guard + log"], affected_files=["a.py"], estimated_effort="Med", risks="Low"),
            PlanOption(id="C", title="Refactor", steps=["Refactor service"], affected_files=["a.py", "b.py"], estimated_effort="High", risks="Med"),
        ],
        impact=ImpactAssessment(functionality="Safe", data_integrity="None", performance="None", security="None"),
        recommendation="Option B",
        recommendation_reason="Balanced",
        test_suggestions=["Test empty cart"],
        questions_for_owner=[],
        created_at=datetime.now(timezone.utc),
    )


class TestSequentialTeamFlow(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._persist_patcher = patch.object(SupabaseClient, "_persist_to_file", return_value=None)
        self._load_patcher = patch.object(SupabaseClient, "_load_from_file", return_value=None)
        self._persist_patcher.start()
        self._load_patcher.start()
        self.mock_db = MagicMock(spec=SupabaseClient)
        app.dependency_overrides[get_db] = lambda: self.mock_db
        self.client = TestClient(app, headers=auth_headers())

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self._persist_patcher.stop()
        self._load_patcher.stop()

    @patch("app.main.get_settings")
    @patch("app.main.plan_generator_use_case")
    async def test_queued_task_runs_plan_first(self, mock_plan_uc, mock_get_settings):
        mock_settings = MagicMock()
        mock_settings.autonomous_decision_enabled = False
        mock_get_settings.return_value = mock_settings
        mock_plan_uc.execute = AsyncMock(return_value=(_make_task("t-q1", TaskStatus.PLAN_READY), _make_plan("t-q1")))
        await _process_queued_task("t-q1")
        mock_plan_uc.execute.assert_awaited_once()
        self.assertEqual(mock_plan_uc.execute.call_args.kwargs["task_id"], "t-q1")

    @patch("app.presentation.api_v1.tasks.autonomous_decision_service")
    @patch("app.presentation.api_v1.tasks.plan_generator_use_case")
    def test_run_on_pending_triggers_detective_and_pm(self, mock_plan_uc, mock_auto_decide):
        pending_task = _make_task("t-run-1", TaskStatus.PENDING)
        plan_ready_task = _make_task("t-run-1", TaskStatus.PLAN_READY)
        self.mock_db.get_task.return_value = pending_task
        mock_plan_uc.execute = AsyncMock(return_value=(plan_ready_task, _make_plan("t-run-1")))
        mock_auto_decide.maybe_auto_decide = AsyncMock(return_value=(plan_ready_task, None))

        res = self.client.post("/api/v1/tasks/t-run-1/run")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "plan_ready")
        mock_plan_uc.execute.assert_awaited_once()

    def test_run_on_plan_ready_requires_owner_decision(self):
        self.mock_db.get_task.return_value = _make_task("t-run-2", TaskStatus.PLAN_READY)
        res = self.client.post("/api/v1/tasks/t-run-2/run")
        self.assertEqual(res.status_code, 400)
        self.assertIn("approve", res.json()["detail"].lower())

    @patch("app.presentation.api_v1.tasks.plan_generator_use_case")
    def test_decide_revise_reruns_plan_with_feedback(self, mock_plan_uc):
        plan_ready_task = _make_task("t-rev-1", TaskStatus.PLAN_READY)
        self.mock_db.get_task.return_value = plan_ready_task
        mock_plan_uc.execute = AsyncMock(return_value=(plan_ready_task, _make_plan("t-rev-1")))

        res = self.client.post(
            "/api/v1/tasks/t-rev-1/decide",
            json={"decision": "revise", "notes": "Fokus ke validasi input saja", "language": "id"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "plan_ready")
        self.mock_db.append_log.assert_called_once()
        mock_plan_uc.execute.assert_awaited_once()
        self.assertEqual(mock_plan_uc.execute.call_args.kwargs["feedback"], "Fokus ke validasi input saja")

    async def test_plan_generator_emits_detective_and_pm_logs(self):
        db = SupabaseClient(url="", key="")
        task = db.create_task(
            TaskCreate(
                title="Test log emission",
                description="Check logs",
                repo_full_name="owner/repo",
            )
        )
        mock_gh = MagicMock()
        mock_gh.read_project_context.return_value = None
        mock_gh.prefetch_relevant_files.return_value = {}
        mock_gh_cls = MagicMock(return_value=mock_gh)

        mock_settings = MagicMock()
        mock_settings.github_personal_access_token = "ghp_test"
        mock_settings.google_generative_ai_api_key = ""  # triggers fallback plan cleanly

        uc = PlanGeneratorUseCase(github_factory=mock_gh_cls)
        updated_task, plan = await uc.execute(task.id, db=db, settings=mock_settings, language="id")
        self.assertEqual(updated_task.status, TaskStatus.PLAN_READY)
        self.assertEqual(len(plan.options), 3)
        logs = db.get_logs_by_task(task.id)
        tool_names = [entry.tool_name for entry in logs]
        self.assertIn("detective_start", tool_names)
        self.assertIn("pm_plan", tool_names)


if __name__ == "__main__":
    unittest.main()
