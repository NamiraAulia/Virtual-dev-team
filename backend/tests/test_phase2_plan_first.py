import unittest
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from tests._auth_helper import auth_headers

from app.main import app
from app.domain.task import TaskRecord, TaskStatus
from app.domain.plan import StandardPlan, PlanOption, ImpactAssessment
from app.presentation.api_v1.tasks import get_db as get_tasks_db
from app.presentation.api_v1.webhooks.github import get_db as get_github_db

client = TestClient(app, headers=auth_headers())


class TestPhase2PlanFirst(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.mock_db = MagicMock()
        app.dependency_overrides[get_tasks_db] = lambda: self.mock_db
        app.dependency_overrides[get_github_db] = lambda: self.mock_db

        self.sample_plan = StandardPlan(
            task_id="task-plan-1",
            problem_summary="TypeError in component render",
            knowns=["Missing null check on user avatar"],
            unknowns=["Owner preference for fallback placeholder"],
            options=[
                PlanOption(
                    id="A",
                    title="Minimal Hotfix",
                    steps=["Add optional chaining (?.) on avatar"],
                    affected_files=["src/User.tsx"],
                    estimated_effort="Low (10m)",
                    risks="None",
                ),
                PlanOption(
                    id="B",
                    title="Standard Recommended Solution",
                    steps=["Add optional chaining and default Avatar component fallback"],
                    affected_files=["src/User.tsx", "src/Avatar.tsx"],
                    estimated_effort="Medium (30m)",
                    risks="Low",
                ),
                PlanOption(
                    id="C",
                    title="Comprehensive Refactor",
                    steps=["Refactor user profile state schema with strict Zod validator"],
                    affected_files=["src/User.tsx", "src/types.ts"],
                    estimated_effort="High (2h)",
                    risks="Requires updating all mock data",
                ),
            ],
            impact=ImpactAssessment(
                functionality="Fixes white-screen runtime crash on profile visit",
                data_integrity="No database changes required",
                performance="Neutral",
                security="Safe",
            ),
            recommendation="Option B",
            recommendation_reason="Balances clean code with minimal blast radius",
            test_suggestions=["Test rendering with user avatar present and null"],
            questions_for_owner=["Do you have a preferred default avatar SVG?"],
        )

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_standard_plan_schema_validation(self):
        self.assertEqual(len(self.sample_plan.options), 3)
        self.assertEqual(self.sample_plan.options[0].id, "A")
        self.assertEqual(self.sample_plan.options[1].id, "B")
        self.assertEqual(self.sample_plan.options[2].id, "C")
        self.assertEqual(self.sample_plan.impact.security, "Safe")

    def test_get_task_plan_endpoint(self):
        now = datetime.now(timezone.utc)
        mock_task = TaskRecord(
            id="task-plan-1",
            title="Fix avatar error",
            description="Null check",
            repo_full_name="test/repo",
            status=TaskStatus.PLAN_READY,
            created_at=now,
            updated_at=now,
        )
        self.mock_db.get_task.return_value = mock_task
        self.mock_db.get_plan.return_value = self.sample_plan

        res = client.get("/api/v1/tasks/task-plan-1/plan")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["task_id"], "task-plan-1")
        self.assertEqual(len(data["options"]), 3)
        self.assertEqual(data["recommendation"], "Option B")

    def test_decide_plan_approve(self):
        now = datetime.now(timezone.utc)
        mock_task = TaskRecord(
            id="task-plan-1",
            title="Fix avatar error",
            description="Null check",
            repo_full_name="test/repo",
            status=TaskStatus.PLAN_READY,
            created_at=now,
            updated_at=now,
        )
        self.mock_db.get_task.return_value = mock_task
        self.mock_db.get_plan.return_value = self.sample_plan
        self.mock_db.update_task_status.return_value = TaskRecord(
            id="task-plan-1",
            title="Fix avatar error",
            description="Null check",
            repo_full_name="test/repo",
            status=TaskStatus.APPROVED,
            created_at=now,
            updated_at=now,
        )

        res = client.post(
            "/api/v1/tasks/task-plan-1/decide",
            json={"decision": "approve", "selected_option": "B"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "approved")
        self.mock_db.update_task_status.assert_called_once_with("task-plan-1", TaskStatus.APPROVED)
        self.mock_db.save_plan.assert_called_once()
        self.assertEqual(self.sample_plan.selected_option, "B")

    def test_decide_plan_approve_missing_option(self):
        now = datetime.now(timezone.utc)
        mock_task = TaskRecord(
            id="task-plan-1",
            title="Fix avatar error",
            description="Null check",
            repo_full_name="test/repo",
            status=TaskStatus.PLAN_READY,
            created_at=now,
            updated_at=now,
        )
        self.mock_db.get_task.return_value = mock_task

        res = client.post(
            "/api/v1/tasks/task-plan-1/decide",
            json={"decision": "approve"},
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("requires selecting a valid option", res.json()["detail"])

    def test_decide_plan_revise(self):
        now = datetime.now(timezone.utc)
        mock_task = TaskRecord(
            id="task-plan-1",
            title="Fix avatar error",
            description="Null check",
            repo_full_name="test/repo",
            status=TaskStatus.PLAN_READY,
            created_at=now,
            updated_at=now,
        )
        self.mock_db.get_task.return_value = mock_task
        self.mock_db.update_task_status.return_value = TaskRecord(
            id="task-plan-1",
            title="Fix avatar error",
            description="Null check",
            repo_full_name="test/repo",
            status=TaskStatus.EXPLORING,
            created_at=now,
            updated_at=now,
        )

        res = client.post(
            "/api/v1/tasks/task-plan-1/decide",
            json={"decision": "revise", "notes": "Please check if Option A is sufficient for MVP"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertGreaterEqual(self.mock_db.append_log.call_count, 1)
        first_log = self.mock_db.append_log.call_args_list[0].args[0]
        self.assertEqual(first_log.tool_name, "owner_feedback")
        self.mock_db.update_task_status.assert_any_call("task-plan-1", TaskStatus.EXPLORING)
        self.mock_db.update_task_status.assert_any_call("task-plan-1", TaskStatus.PLAN_READY)

    @patch("app.presentation.api_v1.webhooks.github.task_queue")
    def test_github_issues_webhook_ingestion(self, mock_queue):
        self.mock_db.list_tasks.return_value = []
        now = datetime.now(timezone.utc)
        mock_task = TaskRecord(
            id="task-github-1",
            title="[Feature Request] Add dark mode toggle",
            description="User wants dark mode",
            repo_full_name="org/repo",
            status=TaskStatus.PENDING,
            created_at=now,
            updated_at=now,
        )
        self.mock_db.create_task.return_value = mock_task

        async def dummy_enqueue(task_id, priority=None):
            pass

        mock_queue.enqueue.side_effect = dummy_enqueue

        payload = {
            "action": "opened",
            "issue": {
                "number": 42,
                "title": "[Feature Request] Add dark mode toggle",
                "body": "Please add a toggle in the settings menu.",
                "user": {"login": "client-user"},
                "html_url": "https://github.com/org/repo/issues/42",
            },
            "repository": {"full_name": "org/repo"},
        }

        res = client.post(
            "/api/v1/webhooks/github",
            json=payload,
            headers={"X-GitHub-Event": "issues"},
        )
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertEqual(data["status"], "created")
        self.assertEqual(data["task_id"], "task-github-1")
        self.mock_db.create_task.assert_called_once()


if __name__ == "__main__":
    unittest.main()

