from __future__ import annotations

import base64
import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-key")

from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.ai.safety_guard import reset_runtime_kill_switch, set_runtime_kill_switch
from app.infrastructure.github.adapter import GitHubAdapter
from app.presentation.api_v1.webhooks.github import _handle_check_run


def _make_pr_task(
    *,
    status: TaskStatus = TaskStatus.PR_CREATED,
    pr_number: int = 42,
    policy_decision: str = "auto_approve",
    safety_allowed: bool = True,
) -> TaskRecord:
    now = datetime.now(timezone.utc)
    return TaskRecord(
        id="task-merge-1",
        title="Fix null check",
        description="Safe fix",
        repo_full_name="owner/repo",
        status=status,
        pr_number=pr_number,
        pr_url=f"https://github.com/owner/repo/pull/{pr_number}",
        verification_breakdown={
            "policy_decision": {"decision": policy_decision, "risk_level": "low"},
            "safety_verdict": {"allowed": safety_allowed},
        },
        created_at=now,
        updated_at=now,
    )


def _make_settings(**overrides) -> SimpleNamespace:
    defaults = {
        "target_repo": "owner/repo",
        "github_personal_access_token": "ghp_test",
        "read_only_mode": False,
        "autonomous_mode": True,
        "autonomous_auto_merge": True,
        "autonomous_kill_switch": False,
        "autonomous_daily_budget_usd": 1.00,
        "autonomous_task_max_tokens": 120_000,
        "autonomous_max_loop_cycles": 3,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _make_check_run_payload(
    *,
    pr_number: int = 42,
    branch: str = "ai-auto/task-mer",
    conclusion: str = "success",
) -> dict:
    return {
        "action": "completed",
        "repository": {"full_name": "owner/repo"},
        "check_run": {
            "name": "pytest",
            "conclusion": conclusion,
            "check_suite": {"head_branch": branch},
            "pull_requests": [{"number": pr_number, "head": {"ref": branch}}],
        },
    }


class TestGitHubAdapterAutoMergeAndRevert(unittest.TestCase):
    def test_merge_pull_request_blocks_read_only(self):
        adapter = GitHubAdapter(repo_full_name="owner/repo", token="", read_only_mode=True)
        with self.assertRaises(PermissionError):
            adapter.merge_pull_request(42)

    def test_merge_pull_request_blocks_non_ai_auto_branch(self):
        adapter = GitHubAdapter(repo_full_name="owner/repo", token="", read_only_mode=False)
        adapter._offline_mode = False
        mock_repo = MagicMock()
        mock_pr = MagicMock()
        mock_pr.head.ref = "ai-fix/manual-123"
        mock_repo.get_pull.return_value = mock_pr
        adapter._repo = mock_repo

        with self.assertRaises(ValueError):
            adapter.merge_pull_request(42)
        mock_pr.merge.assert_not_called()

    def test_merge_pull_request_marks_ready_and_squashes_ai_auto(self):
        adapter = GitHubAdapter(repo_full_name="owner/repo", token="", read_only_mode=False)
        adapter._offline_mode = False
        mock_repo = MagicMock()
        mock_pr = MagicMock()
        mock_pr.head.ref = "ai-auto/task-mer"
        mock_pr.draft = True
        mock_pr.merge.return_value = SimpleNamespace(merged=True, sha="abc12345", message="Pull Request successfully merged")
        mock_repo.get_pull.return_value = mock_pr
        adapter._repo = mock_repo

        res = adapter.merge_pull_request(42)
        self.assertTrue(res["merged"])
        self.assertEqual(res["sha"], "abc12345")
        mock_pr.mark_ready_for_review.assert_called_once()
        mock_pr.merge.assert_called_once()

    def test_revert_commit_restores_modified_and_deletes_added(self):
        adapter = GitHubAdapter(repo_full_name="owner/repo", token="", read_only_mode=False)
        adapter._offline_mode = False
        mock_repo = MagicMock()

        mock_commit = MagicMock()
        mock_commit.parents = [SimpleNamespace(sha="parent001")]
        mock_commit.files = [
            SimpleNamespace(filename="src/app.py", status="modified"),
            SimpleNamespace(filename="src/temp.py", status="added"),
        ]
        mock_repo.get_commit.return_value = mock_commit

        prev_b64 = base64.b64encode(b"print('old')\n").decode("utf-8")
        def _get_contents(path, ref=None):
            if path == "src/app.py" and ref == "parent001":
                return SimpleNamespace(content=prev_b64, sha="sha-prev")
            if path == "src/app.py" and ref == "main":
                return SimpleNamespace(sha="sha-cur-app")
            if path == "src/temp.py" and ref == "main":
                return SimpleNamespace(sha="sha-cur-temp")
            raise AssertionError(f"Unexpected get_contents({path}, {ref})")

        mock_repo.get_contents.side_effect = _get_contents
        mock_repo.update_file.return_value = {"commit": SimpleNamespace(sha="rev-sha-1")}
        mock_repo.delete_file.return_value = {"commit": SimpleNamespace(sha="rev-sha-2")}
        adapter._repo = mock_repo

        res = adapter.revert_commit("merge1234", base_branch="main", reason="Sentry regression")
        self.assertTrue(res["reverted"])
        self.assertEqual(res["files_reverted"], 2)
        self.assertEqual(res["revert_sha"], "rev-sha-2")
        mock_repo.update_file.assert_called_once()
        mock_repo.delete_file.assert_called_once()


class TestCheckRunSuccessAutoMerge(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        reset_runtime_kill_switch()

    def tearDown(self) -> None:
        reset_runtime_kill_switch()

    async def test_check_run_success_auto_merges_when_all_guards_pass(self):
        task = _make_pr_task()
        db = MagicMock()
        db.list_tasks.return_value = [task]
        db.get_logs_by_task.return_value = []
        db.get_logs.return_value = []
        db.get_daily_token_logs.return_value = []

        settings = _make_settings()
        payload = _make_check_run_payload()

        with patch("app.presentation.api_v1.webhooks.github.GitHubAdapter") as MockAdapter:
            MockAdapter.return_value.merge_pull_request.return_value = {
                "merged": True,
                "sha": "merged999",
                "branch": "ai-auto/task-mer",
                "message": "Merged",
            }
            resp = await _handle_check_run(payload, db, settings)

        self.assertEqual(resp.status, "auto_merged")
        self.assertEqual(resp.task_id, "task-merge-1")
        MockAdapter.return_value.merge_pull_request.assert_called_once_with(pr_number=42, merge_method="squash")
        db.update_task_status.assert_called_once()
        args, kwargs = db.update_task_status.call_args
        self.assertEqual(args[0], "task-merge-1")
        self.assertEqual(args[1], TaskStatus.MERGED_DEPLOYING)
        self.assertEqual(kwargs["verification_breakdown"]["auto_merge"]["merged_sha"], "merged999")

    async def test_check_run_success_skips_when_auto_merge_flag_disabled(self):
        task = _make_pr_task()
        db = MagicMock()
        db.list_tasks.return_value = [task]
        settings = _make_settings(autonomous_auto_merge=False)
        payload = _make_check_run_payload()

        resp = await _handle_check_run(payload, db, settings)
        self.assertEqual(resp.status, "ignored")
        db.update_task_status.assert_not_called()

    async def test_check_run_success_skips_non_ai_auto_branch(self):
        task = _make_pr_task()
        db = MagicMock()
        db.list_tasks.return_value = [task]
        settings = _make_settings()
        payload = _make_check_run_payload(branch="ai-fix/manual-1")

        resp = await _handle_check_run(payload, db, settings)
        self.assertEqual(resp.status, "ignored")
        db.update_task_status.assert_not_called()

    async def test_check_run_success_skips_when_not_auto_approve(self):
        task = _make_pr_task(policy_decision="human_review")
        db = MagicMock()
        db.list_tasks.return_value = [task]
        settings = _make_settings()
        payload = _make_check_run_payload()

        resp = await _handle_check_run(payload, db, settings)
        self.assertEqual(resp.status, "ignored")
        db.update_task_status.assert_not_called()

    async def test_check_run_success_halts_when_kill_switch_engaged(self):
        set_runtime_kill_switch(True, actor="owner@example.com", reason="Deploy freeze")
        task = _make_pr_task()
        db = MagicMock()
        db.list_tasks.return_value = [task]
        db.get_logs_by_task.return_value = []
        db.get_logs.return_value = []
        db.get_daily_token_logs.return_value = []
        settings = _make_settings()
        payload = _make_check_run_payload()

        resp = await _handle_check_run(payload, db, settings)
        self.assertEqual(resp.status, "halted_by_safety_guard")
        db.update_task_status.assert_not_called()
