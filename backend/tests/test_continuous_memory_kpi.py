from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app.config import Settings
from app.domain.episodic_memory import EpisodicMemoryRecord
from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.events.event_bus import task_event_bus
from app.infrastructure.notifications.notifier import notifier
from app.presentation.api_v1.webhooks.github import _handle_check_run
from app.use_cases.episodic_memory_recorder import (
    record_auto_rollback_memory,
    record_ci_failure_memory,
    record_prod_verified_memory,
)
from app.use_cases.kpi_service import KPIService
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


def _make_task(
    *,
    task_id: str = "task-mem-1",
    status: TaskStatus = TaskStatus.PR_CREATED,
    created_at: datetime | None = None,
    updated_at: datetime | None = None,
    verification_breakdown: dict | None = None,
) -> TaskRecord:
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    return TaskRecord(
        id=task_id,
        title="Fix null pointer in handler",
        description="Handle empty payload",
        repo_full_name="owner/repo",
        project_id="proj-1",
        status=status,
        pr_number=42,
        created_at=created_at or (now - timedelta(minutes=5)),
        updated_at=updated_at or now,
        verification_breakdown=verification_breakdown or {},
    )


class TestContinuousEpisodicMemoryAndKPI(unittest.IsolatedAsyncioTestCase):
    def test_recorders_sanitize_and_save_sources(self) -> None:
        task = _make_task()
        db = MagicMock()
        db.save_episodic_memory.side_effect = lambda m: EpisodicMemoryRecord(
            id="mem-1", **m.model_dump()
        )

        rec_ci = record_ci_failure_memory(
            db,
            task,
            check_name="pytest",
            failure_title="AssertionError with token ghp_1234567890abcdef1234567890abcdef1234",
            failure_summary="expected 200 got 500",
        )
        self.assertIsNotNone(rec_ci)
        self.assertEqual(rec_ci.source, "ci_failure")
        self.assertNotIn("ghp_1234567890abcdef1234567890abcdef1234", rec_ci.lesson)

        rec_rb = record_auto_rollback_memory(
            db,
            task,
            error_title="TypeError in parser",
            culprit="app/parser.py",
            reverted_sha="abcdef123456",
        )
        self.assertEqual(rec_rb.source, "auto_rollback")
        self.assertIn("auto_rollback", rec_rb.tags)

        rec_ok = record_prod_verified_memory(
            db,
            task,
            merged_sha="123456abcdef",
            window_minutes=20,
        )
        self.assertEqual(rec_ok.source, "prod_verified")
        self.assertIn("prod_verified", rec_ok.tags)

    async def test_ci_failure_webhook_records_episodic_memory(self) -> None:
        task = _make_task(status=TaskStatus.PR_CREATED)
        db = MagicMock()
        db.list_tasks.return_value = [task]
        db.get_logs_by_task.return_value = []
        settings = _make_settings()

        payload = {
            "action": "completed",
            "repository": {"full_name": "owner/repo"},
            "check_run": {
                "name": "backend-tests",
                "conclusion": "failure",
                "output": {"title": "Unit tests failed", "summary": "1 failed"},
                "pull_requests": [{"number": 42}],
            },
        }

        with (
            patch("app.presentation.api_v1.webhooks.github.evaluate_self_healing_safety") as mock_safety,
            patch("app.presentation.api_v1.webhooks.github.task_queue.enqueue", new_callable=AsyncMock),
        ):
            mock_safety.return_value = MagicMock(allowed=False, halted_by="kill_switch", reason="paused")
            resp = await _handle_check_run(payload, db, settings)

        self.assertEqual(resp.status, "halted_by_safety_guard")
        db.save_episodic_memory.assert_called_once()
        saved = db.save_episodic_memory.call_args.args[0]
        self.assertEqual(saved.source, "ci_failure")
        self.assertEqual(saved.task_id, "task-mem-1")

    async def test_watchdog_records_auto_rollback_and_prod_verified_memories(self) -> None:
        now = datetime(2026, 12, 15, 12, 30, tzinfo=timezone.utc)
        task_rb = _make_task(
            task_id="task-rb",
            status=TaskStatus.MERGED_DEPLOYING,
            updated_at=now - timedelta(minutes=5),
            verification_breakdown={
                "auto_merge": {"merged_sha": "sha11112222", "merged_at": (now - timedelta(minutes=5)).isoformat()}
            },
        )
        task_ok = _make_task(
            task_id="task-ok",
            status=TaskStatus.MERGED_DEPLOYING,
            updated_at=now - timedelta(minutes=25),
            verification_breakdown={
                "auto_merge": {"merged_sha": "sha33334444", "merged_at": (now - timedelta(minutes=25)).isoformat()}
            },
        )

        db = MagicMock()
        db.list_tasks.return_value = [task_rb]
        db.get_patches_by_task.return_value = []
        mock_github = MagicMock()
        mock_github.revert_commit.return_value = {"reverted": True, "revert_sha": "rev0001"}
        watchdog = PostDeployWatchdog(github_factory=lambda **_kw: mock_github)
        settings = _make_settings()

        with (
            patch.object(task_event_bus, "publish", new_callable=AsyncMock),
            patch.object(notifier, "send_auto_rollback_alert", new_callable=AsyncMock),
            patch.object(notifier, "send_healed_verified_alert", new_callable=AsyncMock),
        ):
            await watchdog.handle_sentry_regression(
                {"title": "Crash", "culprit": "Unknown", "project": "owner/repo"},
                db,
                settings,
                now=now,
            )
            self.assertEqual(db.save_episodic_memory.call_args.args[0].source, "auto_rollback")

            db.save_episodic_memory.reset_mock()
            db.list_tasks.return_value = [task_ok]
            await watchdog.sweep_expired_windows(db, settings, now=now)
            self.assertEqual(db.save_episodic_memory.call_args.args[0].source, "prod_verified")

    def test_kpi_service_computes_autonomous_metrics(self) -> None:
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        tasks = [
            _make_task(
                task_id="t1",
                status=TaskStatus.HEALED_VERIFIED,
                created_at=now - timedelta(minutes=4),
                updated_at=now,
                verification_breakdown={"auto_merge": {"merged_sha": "aaa111"}},
            ),
            _make_task(
                task_id="t2",
                status=TaskStatus.AUTO_ROLLED_BACK,
                created_at=now - timedelta(minutes=6),
                updated_at=now,
                verification_breakdown={"auto_merge": {"merged_sha": "bbb222"}},
            ),
            _make_task(
                task_id="t3",
                status=TaskStatus.APPROVED,
                created_at=now - timedelta(minutes=2),
                updated_at=now,
            ),
        ]
        db = MagicMock()
        db.list_tasks.return_value = tasks
        db.list_episodic_memories.return_value = []
        db.get_logs_by_task.return_value = []

        summary = KPIService().compute_summary(db)
        m = summary.metrics
        self.assertEqual(m.auto_merged_count, 2)
        self.assertEqual(m.healed_verified_count, 1)
        self.assertEqual(m.auto_rolled_back_count, 1)
        self.assertEqual(m.autonomous_success_rate_pct, 50.0)
        self.assertEqual(m.decided_tasks, 3)
        self.assertEqual(m.accepted_tasks, 2)
        self.assertEqual(m.acceptance_rate_pct, 66.7)


if __name__ == "__main__":
    unittest.main()
