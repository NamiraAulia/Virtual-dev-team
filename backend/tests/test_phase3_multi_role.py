import unittest
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
from tests._auth_helper import auth_headers

from app.main import app
from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.ai.roles import TeamRole, get_role_instruction
from app.presentation.api_v1.tasks import get_db as get_tasks_db
from app.presentation.api_v1.digest import get_db as get_digest_db
from app.use_cases.morning_digest import morning_digest_service

client = TestClient(app, headers=auth_headers())


class TestPhase3MultiRole(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.mock_db = MagicMock()
        app.dependency_overrides[get_tasks_db] = lambda: self.mock_db
        app.dependency_overrides[get_digest_db] = lambda: self.mock_db

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_role_instructions(self):
        pm_inst = get_role_instruction(TeamRole.PM)
        self.assertIn("Product Manager", pm_inst)
        self.assertIn("DO NOT write code", pm_inst)

        dev_inst = get_role_instruction(TeamRole.DEVELOPER)
        self.assertIn("Lead Software Developer", dev_inst)
        self.assertIn("do NOT commit or merge", dev_inst)

        qa_inst = get_role_instruction(TeamRole.QA)
        self.assertIn("Quality Assurance", qa_inst)
        self.assertIn("DO NOT write application feature code", qa_inst)

    def test_morning_digest_deterministic_metrics(self):
        now = datetime.now(timezone.utc)
        yesterday = now - timedelta(hours=5)
        old = now - timedelta(days=3)

        tasks = [
            TaskRecord(
                id="t1",
                title="Bug 1",
                description="desc",
                repo_full_name="repo",
                status=TaskStatus.PLAN_READY,
                created_at=yesterday,
                updated_at=now,
            ),
            TaskRecord(
                id="t2",
                title="Bug 2",
                description="desc",
                repo_full_name="repo",
                status=TaskStatus.PR_CREATED,
                created_at=old,
                updated_at=now,
            ),
            TaskRecord(
                id="t3",
                title="Bug 3",
                description="desc",
                repo_full_name="repo",
                status=TaskStatus.PENDING,
                created_at=yesterday,
                updated_at=now,
            ),
        ]
        self.mock_db.list_tasks.return_value = tasks

        metrics = morning_digest_service.compute_metrics(self.mock_db)
        self.assertEqual(metrics.total_active_tasks, 2)  # t1 (plan_ready) + t3 (pending)
        self.assertEqual(metrics.tasks_waiting_decision, 1)  # t1 (plan_ready)
        self.assertEqual(metrics.stale_prs_count, 1)  # t2 (pr_created)
        self.assertEqual(metrics.new_issues_24h, 2)  # t1 & t3 created in last 24h

    @patch("app.use_cases.deliberation.genai.Client")
    def test_task_chat_endpoint(self, mock_client_cls):
        now = datetime.now(timezone.utc)
        mock_task = TaskRecord(
            id="task-100",
            title="Database timeout issue",
            description="DB connection drops after 30s",
            repo_full_name="test/repo",
            status=TaskStatus.PLAN_READY,
            created_at=now,
            updated_at=now,
        )
        self.mock_db.get_task.return_value = mock_task
        self.mock_db.get_plan.return_value = None

        mock_genai_instance = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "Sebagai PM, ini prioritas tinggi karena mempengaruhi ketersediaan database pelanggan."
        mock_genai_instance.models.generate_content.return_value = mock_resp
        mock_client_cls.return_value = mock_genai_instance

        res = client.post(
            "/api/v1/tasks/task-100/chat",
            json={"role": "pm", "message": "Berapa prioritas bug ini?"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["role"], "pm")
        self.assertIn("prioritas tinggi", data["message"])
        self.mock_db.append_log.assert_called_once()

    @patch("app.use_cases.deliberation.genai.Client")
    def test_task_meeting_endpoint(self, mock_client_cls):
        now = datetime.now(timezone.utc)
        mock_task = TaskRecord(
            id="task-100",
            title="Database timeout issue",
            description="DB connection drops after 30s",
            repo_full_name="test/repo",
            status=TaskStatus.PLAN_READY,
            created_at=now,
            updated_at=now,
        )
        self.mock_db.get_task.return_value = mock_task
        self.mock_db.get_plan.return_value = None

        mock_genai_instance = MagicMock()
        # 4 responses: Round 1 (PM), Round 2 (Dev), Round 3 (QA), Final Synthesis
        r1 = MagicMock(text="PM: Masalah ini urgent karena memblokir user login.")
        r2 = MagicMock(text="Dev: Kita perlu tingkatkan pool_size dan connection_timeout di db.py.")
        r3 = MagicMock(text="QA: Uji dengan 50 concurrent connection untuk memastikan tidak leak.")
        r4 = MagicMock(text="Ringkasan: Tim sepakat meningkatkan pool_size dan menambahkan stress test.")
        mock_genai_instance.models.generate_content.side_effect = [r1, r2, r3, r4]
        mock_client_cls.return_value = mock_genai_instance

        res = client.post("/api/v1/tasks/task-100/meeting")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["task_id"], "task-100")
        self.assertEqual(len(data["turns"]), 3)
        self.assertEqual(data["turns"][0]["role"], "pm")
        self.assertEqual(data["turns"][1]["role"], "developer")
        self.assertEqual(data["turns"][2]["role"], "qa")
        self.assertIn("Ringkasan", data["consensus_summary"])
        self.mock_db.append_log.assert_called_once()

    @patch("app.use_cases.morning_digest.genai.Client")
    def test_get_morning_digest_endpoint(self, mock_client_cls):
        self.mock_db.list_tasks.return_value = []
        mock_genai_instance = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "Semua sistem berjalan normal, tidak ada error baru."
        mock_genai_instance.models.generate_content.return_value = mock_resp
        mock_client_cls.return_value = mock_genai_instance

        res = client.get("/api/v1/digest/morning")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("metrics", data)
        self.assertIn("narrative_summary", data)
        self.assertIn("formatted_markdown", data)


if __name__ == "__main__":
    unittest.main()

