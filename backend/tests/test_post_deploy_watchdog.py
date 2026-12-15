from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app.config import Settings
from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.events.event_bus import task_event_bus
from app.infrastructure.notifications.notifier import notifier
from app.presentation.api_v1.webhooks.sentry import handle_sentry_webhook
from app.use_cases.post_deploy_watchdog import PostDeployWatchdog


def _make_settings(**overrides) -> Settings:
    defaults = {
        "supabase_url": "https://example.supabase.co",
        "supabase_service_role_key": "test-key",
        "github_personal_access_token": "ghp_test",
        "target_repo": "owner/repo",
        "read_only_mode": False,
        "autonomous_mode": True,
        "autonomous_auto_merge": True,
        "autonomous_watchdog_window_minutes": 20,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _make_merged_task(
    *,
    task_id: str = "task-wd-1",
    repo: str = "owner/repo",
    merged_at: datetime,
    merged_sha: str = "abc1234567890",
) -> TaskRecord:
    return TaskRecord(
        id=task_id,
        title="Fix null check in parser",
        description="Fix crash",
        repo_full_name=repo,
        status=TaskStatus.MERGED_DEPLOYING,
        created_at=merged_at - timedelta(minutes=5),
        updated_at=merged_at,
        verification_breakdown={
            "auto_merge": {
                "merged_sha": merged_sha,
                "branch": "ai-auto/task-wd-1",
                "merged_at": merged_at.isoformat(),
            }
        },
    )


class TestPostDeployWatchdog(unittest.IsolatedAsyncioTestCase):
    async def test_regression_within_window_triggers_auto_rollback(self) -> None:
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        merged_at = now - timedelta(minutes=8)
        task = _make_merged_task(merged_at=merged_at)

        db = MagicMock()
        db.list_tasks.return_value = [task]
        db.get_patches_by_task.return_value = [
            SimpleNamespace(file_path="backend/app/parser.py")
        ]

        mock_github = MagicMock()
        mock_github.revert_commit.return_value = {
            "reverted": True,
            "revert_sha": "rev999888777",
            "files_reverted": 1,
            "base_branch": "main",
        }
        watchdog = PostDeployWatchdog(github_factory=lambda **_kw: mock_github)
        settings = _make_settings()

        payload = {
            "data": {
                "issue": {
                    "title": "TypeError: NoneType in parser",
                    "culprit": "backend/app/parser.py in parse_item",
                    "project": {"slug": "owner/repo"},
                }
            }
        }

        with (
            patch.object(task_event_bus, "publish", new_callable=AsyncMock) as mock_bus,
            patch.object(notifier, "send_auto_rollback_alert", new_callable=AsyncMock) as mock_alert,
        ):
            results = await watchdog.handle_sentry_regression(payload, db, settings, now=now)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["task_id"], "task-wd-1")
        self.assertEqual(results[0]["revert_sha"], "rev999888777")
        mock_github.revert_commit.assert_called_once()
        db.update_task_status.assert_called_once()
        call_kwargs = db.update_task_status.call_args.kwargs
        self.assertEqual(call_kwargs["status"], TaskStatus.AUTO_ROLLED_BACK)
        self.assertEqual(
            call_kwargs["verification_breakdown"]["auto_rollback"]["revert_sha"],
            "rev999888777",
        )
        db.append_log.assert_called_once()
        self.assertEqual(db.append_log.call_args.args[0].tool_name, "post_deploy_rollback")
        self.assertGreaterEqual(mock_bus.await_count, 2)
        mock_alert.assert_awaited_once()

    async def test_unrelated_culprit_skips_rollback(self) -> None:
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        task = _make_merged_task(merged_at=now - timedelta(minutes=5))

        db = MagicMock()
        db.list_tasks.return_value = [task]
        db.get_patches_by_task.return_value = [
            SimpleNamespace(file_path="backend/app/parser.py")
        ]

        mock_github = MagicMock()
        watchdog = PostDeployWatchdog(github_factory=lambda **_kw: mock_github)
        settings = _make_settings()

        payload = {
            "data": {
                "issue": {
                    "title": "ValueError in billing",
                    "culprit": "backend/app/billing/invoice.py in charge",
                    "project": {"slug": "owner/repo"},
                }
            }
        }

        results = await watchdog.handle_sentry_regression(payload, db, settings, now=now)
        self.assertEqual(results, [])
        mock_github.revert_commit.assert_not_called()
        db.update_task_status.assert_not_called()

    async def test_expired_window_ignores_sentry_regression(self) -> None:
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        task = _make_merged_task(merged_at=now - timedelta(minutes=25))

        db = MagicMock()
        db.list_tasks.return_value = [task]
        mock_github = MagicMock()
        watchdog = PostDeployWatchdog(github_factory=lambda **_kw: mock_github)
        settings = _make_settings(autonomous_watchdog_window_minutes=20)

        payload = {"title": "Some Error", "culprit": "Unknown", "project": "owner/repo"}
        results = await watchdog.handle_sentry_regression(payload, db, settings, now=now)
        self.assertEqual(results, [])
        mock_github.revert_commit.assert_not_called()

    async def test_read_only_mode_blocks_revert(self) -> None:
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        task = _make_merged_task(merged_at=now - timedelta(minutes=5))

        db = MagicMock()
        db.list_tasks.return_value = [task]
        db.get_patches_by_task.return_value = []
        mock_github = MagicMock()
        watchdog = PostDeployWatchdog(github_factory=lambda **_kw: mock_github)
        settings = _make_settings(read_only_mode=True)

        payload = {"title": "RuntimeError", "culprit": "Unknown", "project": "owner/repo"}
        results = await watchdog.handle_sentry_regression(payload, db, settings, now=now)
        self.assertEqual(results, [])
        mock_github.revert_commit.assert_not_called()

    async def test_sweep_expired_windows_promotes_to_healed_verified(self) -> None:
        now = datetime(2026, 12, 15, 12, 30, tzinfo=timezone.utc)
        expired_task = _make_merged_task(task_id="task-exp", merged_at=now - timedelta(minutes=22))
        fresh_task = _make_merged_task(task_id="task-fresh", merged_at=now - timedelta(minutes=5))

        db = MagicMock()
        db.list_tasks.return_value = [expired_task, fresh_task]
        watchdog = PostDeployWatchdog()
        settings = _make_settings(autonomous_watchdog_window_minutes=20)

        with (
            patch.object(task_event_bus, "publish", new_callable=AsyncMock) as mock_bus,
            patch.object(notifier, "send_healed_verified_alert", new_callable=AsyncMock) as mock_alert,
        ):
            verified_ids = await watchdog.sweep_expired_windows(db, settings, now=now)

        self.assertEqual(verified_ids, ["task-exp"])
        db.update_task_status.assert_called_once()
        call_kwargs = db.update_task_status.call_args.kwargs
        self.assertEqual(call_kwargs["task_id"], "task-exp")
        self.assertEqual(call_kwargs["status"], TaskStatus.HEALED_VERIFIED)
        self.assertEqual(db.append_log.call_args.args[0].tool_name, "post_deploy_verified")
        self.assertGreaterEqual(mock_bus.await_count, 2)
        mock_alert.assert_awaited_once()

    async def test_sentry_webhook_returns_rolled_back_when_watchdog_triggers(self) -> None:
        db = MagicMock()
        settings = _make_settings()
        payload = {"title": "ZeroDivisionError", "culprit": "app.py", "project": "owner/repo"}

        with patch(
            "app.presentation.api_v1.webhooks.sentry.post_deploy_watchdog.handle_sentry_regression",
            new_callable=AsyncMock,
            return_value=[{"task_id": "task-wd-1", "reverted_sha": "abc1234567", "revert_sha": "def7654321", "reason": "matched_patch_file"}],
        ):
            resp = await handle_sentry_webhook(
                payload=payload,
                db=db,
                settings=settings,
                _verified=True,
            )

        self.assertEqual(resp.status, "rolled_back")
        self.assertEqual(resp.task_id, "task-wd-1")
        db.create_task.assert_not_called()


if __name__ == "__main__":
    unittest.main()
