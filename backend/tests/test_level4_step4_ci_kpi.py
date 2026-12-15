import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from tests._auth_helper import auth_headers

from app.domain.episodic_memory import EpisodicMemoryCreate
from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
from app.domain.task import TaskCreate, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.database.supabase_client import SupabaseClient
from app.main import app


class TestLevel4Step4CIAndKPI(unittest.TestCase):
    """Tests for Level 4 Step 4: GitHub CI Self-Healing, Episodic Memory & Phase 5 KPI."""

    def setUp(self) -> None:
        SupabaseClient._mem_tasks.clear()
        SupabaseClient._mem_patches.clear()
        SupabaseClient._mem_logs.clear()
        SupabaseClient._plans_cache.clear()
        SupabaseClient._mem_memories.clear()
        SupabaseClient._offline_mode = True
        SupabaseClient._initialized = True
        self.db = SupabaseClient(url="http://localhost", key="dummy")
        self.client = TestClient(app, headers=auth_headers())

    def _seed_plan(self, task_id: str) -> None:
        plan = StandardPlan(
            task_id=task_id,
            problem_summary="Fix CI lint error",
            knowns=["Lint failed in App.tsx"],
            unknowns=[],
            options=[
                PlanOption(
                    id="A",
                    title="Quick lint fix",
                    steps=["Fix unused import"],
                    affected_files=["src/App.tsx"],
                    estimated_effort="Low",
                    risks="Minimal",
                )
            ],
            impact=ImpactAssessment(
                functionality="None",
                data_integrity="None",
                performance="None",
                security="None",
            ),
            recommendation="Option A",
            recommendation_reason="Fastest safe fix",
            selected_option="A",
        )
        self.db.save_plan(plan)

    def test_check_run_failure_triggers_self_healing_for_existing_pr_task(self) -> None:
        task = self.db.create_task(
            TaskCreate(
                title="Fix checkout button",
                description="Button alignment issue",
                repo_full_name="NamiraAulia/gopos-app",
            )
        )
        self.db.update_task_status(task.id, TaskStatus.PR_CREATED, pr_number=42)
        self._seed_plan(task.id)

        payload = {
            "action": "completed",
            "check_run": {
                "name": "Frontend CI Build",
                "conclusion": "failure",
                "html_url": "https://github.com/NamiraAulia/gopos-app/runs/123",
                "pull_requests": [{"number": 42}],
                "output": {
                    "title": "TypeScript error TS2304",
                    "summary": "Cannot find name 'unusedVar' using secret ghp_1234567890abcdef1234567890abcdef1234",
                },
            },
            "repository": {"full_name": "NamiraAulia/gopos-app"},
        }

        with patch(
            "app.presentation.api_v1.webhooks.github._schedule_self_healing_patch"
        ) as mock_sched:
            resp = self.client.post(
                "/api/v1/webhooks/github",
                json=payload,
                headers={"X-GitHub-Event": "check_run"},
            )

        self.assertEqual(resp.status_code, 201)
        body = resp.json()
        self.assertEqual(body["status"], "self_healing_triggered")
        self.assertEqual(body["task_id"], task.id)
        mock_sched.assert_called_once()

        logs = self.db.get_logs_by_task(task.id)
        ci_logs = [l for l in logs if l.tool_name == "github_ci_failure"]
        self.assertEqual(len(ci_logs), 1)
        self.assertNotIn("ghp_1234567890", ci_logs[0].tool_output)

    def test_check_run_failure_creates_new_task_when_pr_not_matched(self) -> None:
        payload = {
            "action": "completed",
            "check_run": {
                "name": "Backend Unit Tests",
                "conclusion": "failure",
                "pull_requests": [{"number": 999}],
                "output": {
                    "title": "AssertionError in test_auth",
                    "summary": "Expected 200 got 403",
                },
            },
            "repository": {"full_name": "NamiraAulia/Virtual-dev-team"},
        }

        with patch(
            "app.presentation.api_v1.webhooks.github.task_queue.enqueue",
            new=AsyncMock(),
        ) as mock_enqueue:
            resp = self.client.post(
                "/api/v1/webhooks/github",
                json=payload,
                headers={"X-GitHub-Event": "check_run"},
            )

        self.assertEqual(resp.status_code, 201)
        body = resp.json()
        self.assertEqual(body["status"], "created")
        self.assertIsNotNone(body["task_id"])
        mock_enqueue.assert_awaited_once()

    def test_pull_request_review_saves_episodic_memory_and_logs(self) -> None:
        task = self.db.create_task(
            TaskCreate(
                title="Refactor header",
                description="Improve header responsiveness",
                repo_full_name="NamiraAulia/gopos-app",
            )
        )
        self.db.update_task_status(task.id, TaskStatus.PR_CREATED, pr_number=77)
        self._seed_plan(task.id)

        payload = {
            "action": "submitted",
            "review": {
                "state": "changes_requested",
                "user": {"login": "owner-dev"},
                "body": "Selalu gunakan Tailwind CSS class dan hindari inline style.",
            },
            "pull_request": {"number": 77, "title": "Refactor header"},
            "repository": {"full_name": "NamiraAulia/gopos-app"},
        }

        with patch(
            "app.presentation.api_v1.webhooks.github._schedule_self_healing_patch"
        ) as mock_sched:
            resp = self.client.post(
                "/api/v1/webhooks/github",
                json=payload,
                headers={"X-GitHub-Event": "pull_request_review"},
            )

        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["status"], "self_healing_triggered")
        mock_sched.assert_called_once()

        memories = self.db.list_episodic_memories(repo_full_name="NamiraAulia/gopos-app")
        self.assertEqual(len(memories), 1)
        self.assertEqual(memories[0].source, "pr_review")
        self.assertIn("Tailwind CSS", memories[0].lesson)

    def test_kpi_summary_and_episodic_memory_endpoints(self) -> None:
        t1 = self.db.create_task(
            TaskCreate(
                title="Task Accepted",
                description="Desc 1",
                repo_full_name="NamiraAulia/gopos-app",
            )
        )
        self.db.update_task_status(t1.id, TaskStatus.PATCH_READY)
        self.db.append_log(
            TaskLogEntry(
                task_id=t1.id,
                step_number=1,
                tool_name="token_usage_metrics",
                tool_input={"api_calls": 2},
                tool_output="API Calls: 2 | Prompt Tokens: 1000 | Completion Tokens: 500 | Total Tokens: 1500",
            )
        )
        self.db.append_log(
            TaskLogEntry(
                task_id=t1.id,
                step_number=2,
                tool_name="github_ci_failure",
                tool_input={},
                tool_output="CI check failed",
            )
        )

        # Create & list memory via API
        create_resp = self.client.post(
            "/api/v1/kpi/memories",
            json={
                "repo_full_name": "NamiraAulia/gopos-app",
                "source": "manual",
                "lesson": "Gunakan Bahasa Indonesia untuk UI label.",
                "tags": ["i18n"],
            },
        )
        self.assertEqual(create_resp.status_code, 201)
        mem_id = create_resp.json()["id"]

        summary_resp = self.client.get("/api/v1/kpi/summary")
        self.assertEqual(summary_resp.status_code, 200)
        summary = summary_resp.json()
        metrics = summary["metrics"]
        self.assertEqual(metrics["accepted_tasks"], 1)
        self.assertEqual(metrics["acceptance_rate_pct"], 100.0)
        self.assertTrue(metrics["acceptance_target_met"])
        self.assertEqual(metrics["total_tokens"], 1500)
        self.assertGreater(metrics["estimated_cost_usd"], 0)
        self.assertEqual(metrics["ci_self_heal_events"], 1)
        self.assertEqual(metrics["episodic_memories_count"], 1)

        del_resp = self.client.delete(f"/api/v1/kpi/memories/{mem_id}")
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(len(self.db.list_episodic_memories()), 0)


if __name__ == "__main__":
    unittest.main()
