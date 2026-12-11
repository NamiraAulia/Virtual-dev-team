import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from app.domain.patch import PatchAction, PatchRecord, PatchSet
from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.ai.ast_verifier import verify_patch_set
from app.infrastructure.github.adapter import GitHubAdapter
from app.main import app
from app.presentation.api_v1.tasks import get_db
from app.use_cases.patch_export import generate_unified_patch

client = TestClient(app)


class TestModeIntipReadOnly(unittest.TestCase):
    def setUp(self):
        self.mock_db = MagicMock()
        app.dependency_overrides[get_db] = lambda: self.mock_db

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_approve_endpoint_disabled_in_mode_intip(self):
        res = client.post("/api/v1/tasks/task-123/approve")
        self.assertEqual(res.status_code, 403)
        self.assertIn("Mode Intip", res.json()["detail"])

    def test_github_adapter_write_methods_raise_permission_error(self):
        adapter = GitHubAdapter(token="ghp_dummy_offline", repo_full_name="NamiraAulia/gopos-app")
        with self.assertRaises(PermissionError):
            adapter.create_branch("ai-fix/test")
        with self.assertRaises(PermissionError):
            adapter.commit_changes("ai-fix/test", [], "fix: test")
        with self.assertRaises(PermissionError):
            adapter.create_pull_request("ai-fix/test", "title", "body")

    def test_export_patch_endpoint_returns_unified_diff(self):
        now = datetime.now(timezone.utc)
        self.mock_db.get_task.return_value = TaskRecord(
            id="task-12345678",
            title="Fix header",
            description="desc",
            repo_full_name="NamiraAulia/gopos-app",
            status=TaskStatus.PATCH_READY,
            created_at=now,
            updated_at=now,
        )
        self.mock_db.get_patches_by_task.return_value = [
            PatchRecord(
                id="p1",
                task_id="task-12345678",
                file_path="src/App.tsx",
                search_block='export default function App() {\n  return (\n    <div className="min-h-screen bg-slate-50">\n      <POSScreen />\n    </div>\n  );\n}',
                replace_block='export default function App() {\n  return (\n    <div className="min-h-screen bg-white">\n      <POSScreen />\n    </div>\n  );\n}',
                explanation="Change bg",
                status="pending",
                created_at=now,
            )
        ]

        res = client.get("/api/v1/tasks/task-12345678/patch")
        self.assertEqual(res.status_code, 200)
        self.assertIn("diff --git a/src/App.tsx b/src/App.tsx", res.text)
        self.assertIn("-    <div className=\"min-h-screen bg-slate-50\">", res.text)
        self.assertIn("+    <div className=\"min-h-screen bg-white\">", res.text)

    def test_generate_unified_patch_fallback_when_no_github(self):
        now = datetime.now(timezone.utc)
        patches = [
            PatchRecord(
                id="p1",
                task_id="task-1",
                file_path="app.py",
                search_block="x = 1",
                replace_block="x = 2",
                explanation="update x",
                status="pending",
                created_at=now,
            )
        ]
        diff = generate_unified_patch(patches, github=None)
        self.assertIn("diff --git a/app.py b/app.py", diff)
        self.assertIn("-x = 1", diff)
        self.assertIn("+x = 2", diff)

    def test_search_block_must_match_exactly_once(self):
        mock_github = MagicMock(spec=GitHubAdapter)
        mock_github.read_file.return_value = {
            "content": "def a():\n    return 1\n\ndef b():\n    return 1\n"
        }
        patch_set = PatchSet(
            task_id="t1",
            summary="ambiguous",
            actions=[
                PatchAction(
                    file_path="dup.py",
                    search_block="    return 1",
                    replace_block="    return 2",
                    explanation="change return",
                )
            ],
        )
        report = verify_patch_set(patch_set, mock_github)
        self.assertFalse(report.passed)
        self.assertIn("matched 2 times", report.error_message)

    def test_delete_task_endpoint(self):
        now = datetime.now(timezone.utc)
        self.mock_db.get_task.return_value = TaskRecord(
            id="task-del-1",
            title="Old task",
            description="desc",
            repo_full_name="NamiraAulia/gopos-app",
            status=TaskStatus.PENDING,
            created_at=now,
            updated_at=now,
        )
        self.mock_db.delete_task.return_value = True

        res = client.delete("/api/v1/tasks/task-del-1")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "deleted")
        self.mock_db.delete_task.assert_called_once_with("task-del-1")

        self.mock_db.get_task.return_value = None
        res_404 = client.delete("/api/v1/tasks/missing-id")
        self.assertEqual(res_404.status_code, 404)


if __name__ == "__main__":
    unittest.main()
