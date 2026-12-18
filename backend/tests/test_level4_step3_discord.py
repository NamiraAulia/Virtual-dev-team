from __future__ import annotations

import importlib
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException

from app.infrastructure.notifications.notifier import (
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_INDIGO,
    COLOR_RED,
    NotificationService,
)
from app.infrastructure.security.auth import verify_cron_or_api_key
from app.presentation.api_v1.digest import cron_dispatch_morning_digest, dispatch_morning_digest
from app.use_cases.morning_digest import DigestMetrics, MorningDigest

notifier_mod = importlib.import_module("app.infrastructure.notifications.notifier")


class TestDiscordNotifications(unittest.IsolatedAsyncioTestCase):
    async def test_skips_when_webhook_not_configured(self) -> None:
        service = NotificationService(webhook_url=None)
        with patch.object(notifier_mod, "get_settings") as mock_settings:
            mock_settings.return_value = SimpleNamespace(discord_webhook_url=None)
            ok = await service.send_patch_ready_alert(
                task_id="task-1",
                title="Fix checkout",
                repo_full_name="org/repo",
                patch_count=2,
            )
        self.assertFalse(ok)

    async def test_send_plan_ready_alert_formats_discord_embed_and_sanitizes(self) -> None:
        captured: dict = {}

        class DummyResp:
            def raise_for_status(self) -> None:
                return None

        async def fake_post(url: str, json: dict) -> DummyResp:
            captured["url"] = url
            captured["json"] = json
            return DummyResp()

        mock_client = MagicMock()
        mock_client.post = AsyncMock(side_effect=fake_post)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        service = NotificationService(webhook_url="https://discord.example/webhook")
        with patch.object(notifier_mod.httpx, "AsyncClient", return_value=mock_client):
            ok = await service.send_plan_ready_alert(
                task_id="task-plan-1",
                title="Fix token leak ghp_1234567890abcdef1234567890abcdef",
                repo_full_name="org/repo",
                recommendation="A",
                options_count=3,
            )

        self.assertTrue(ok)
        self.assertEqual(captured["url"], "https://discord.example/webhook")
        embed = captured["json"]["embeds"][0]
        self.assertEqual(embed["color"], COLOR_BLUE)
        self.assertNotIn("ghp_1234567890abcdef1234567890abcdef", embed["title"])
        self.assertIn("Plan Ready:", embed["title"])

    async def test_send_patch_ready_alert_colors_by_qa_verdict(self) -> None:
        captured_payloads: list[dict] = []

        class DummyResp:
            def raise_for_status(self) -> None:
                return None

        async def fake_post(url: str, json: dict) -> DummyResp:
            captured_payloads.append(json)
            return DummyResp()

        mock_client = MagicMock()
        mock_client.post = AsyncMock(side_effect=fake_post)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        service = NotificationService(webhook_url="https://discord.example/webhook")
        with patch.object(notifier_mod.httpx, "AsyncClient", return_value=mock_client):
            ok_pass = await service.send_patch_ready_alert(
                task_id="t-pass",
                title="Add button",
                repo_full_name="org/repo",
                patch_count=1,
                qa_verdict="pass",
                qa_score=95.0,
                confidence_score=92.0,
            )
            ok_blocked = await service.send_patch_ready_alert(
                task_id="t-blocked",
                title="Risky change",
                repo_full_name="org/repo",
                patch_count=1,
                qa_verdict="blocked",
                qa_score=35.0,
                confidence_score=40.0,
            )

        self.assertTrue(ok_pass)
        self.assertTrue(ok_blocked)
        self.assertEqual(captured_payloads[0]["embeds"][0]["color"], COLOR_GREEN)
        self.assertEqual(captured_payloads[1]["embeds"][0]["color"], COLOR_RED)

    async def test_http_error_returns_false_without_raising(self) -> None:
        mock_client = MagicMock()
        mock_client.post = AsyncMock(side_effect=RuntimeError("Discord 429 rate limited"))
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        service = NotificationService(webhook_url="https://discord.example/webhook")
        with patch.object(notifier_mod.httpx, "AsyncClient", return_value=mock_client):
            ok = await service.send_discord_embed(title="Test", description="Body")

        self.assertFalse(ok)

    async def test_dispatch_morning_digest_includes_discord(self) -> None:
        fake_digest = MorningDigest(
            date="2026-12-10",
            metrics=DigestMetrics(
                total_active_tasks=3,
                tasks_waiting_decision=1,
                new_issues_24h=2,
                stale_prs_count=0,
                pending_items=[],
            ),
            greeting="Selamat pagi!",
            narrative_summary="Ringkasan harian sistem.",
            top_action_today="Review task #1",
            formatted_markdown="**Morning Digest**",
            created_at=datetime.now(timezone.utc),
        )
        fake_settings = SimpleNamespace(
            google_generative_ai_api_key="dummy-key",
            discord_webhook_url="https://discord.example/webhook",
        )

        with (
            patch(
                "app.presentation.api_v1.digest.morning_digest_service.generate_digest",
                new=AsyncMock(return_value=fake_digest),
            ),
            patch(
                "app.presentation.api_v1.digest.notifier.send_morning_digest",
                new=AsyncMock(return_value=True),
            ) as mock_send,
        ):
            resp = await dispatch_morning_digest(
                language="id",
                db=MagicMock(),
                settings=fake_settings,
                _authorized=True,
            )

        self.assertEqual(resp.status, "success")
        self.assertIn("discord", resp.dispatched_to)
        mock_send.assert_awaited_once()
        self.assertEqual(COLOR_INDIGO, 5793266)

    async def test_cron_dispatch_morning_digest_endpoint(self) -> None:
        fake_digest = MorningDigest(
            date="2026-12-10",
            metrics=DigestMetrics(
                total_active_tasks=1,
                tasks_waiting_decision=1,
                new_issues_24h=0,
                stale_prs_count=0,
                pending_items=[],
            ),
            greeting="Pagi!",
            narrative_summary="Ringkasan cron.",
            top_action_today="Approve plan",
            formatted_markdown="**Cron Digest**",
            created_at=datetime.now(timezone.utc),
        )
        fake_settings = SimpleNamespace(
            google_generative_ai_api_key="dummy-key",
            discord_webhook_url="https://discord.example/webhook",
        )

        with (
            patch(
                "app.presentation.api_v1.digest.morning_digest_service.generate_digest",
                new=AsyncMock(return_value=fake_digest),
            ),
            patch(
                "app.presentation.api_v1.digest.notifier.send_morning_digest",
                new=AsyncMock(return_value=True),
            ) as mock_send,
        ):
            resp = await cron_dispatch_morning_digest(
                language="id",
                db=MagicMock(),
                settings=fake_settings,
                _authorized=True,
            )

        self.assertEqual(resp.status, "success")
        self.assertIn("discord", resp.dispatched_to)
        mock_send.assert_awaited_once()

    def test_verify_cron_or_api_key_accepts_cron_secret_and_rejects_invalid(self) -> None:
        sec_settings = SimpleNamespace(cron_secret="cron-123", api_auth_token="api-456")
        self.assertTrue(
            verify_cron_or_api_key(
                x_api_key=None,
                authorization="Bearer cron-123",
                settings=sec_settings,
            )
        )
        self.assertTrue(
            verify_cron_or_api_key(
                x_api_key="api-456",
                authorization=None,
                settings=sec_settings,
            )
        )
        with self.assertRaises(HTTPException) as ctx:
            verify_cron_or_api_key(
                x_api_key="wrong",
                authorization="Bearer wrong",
                settings=sec_settings,
            )
        self.assertEqual(ctx.exception.status_code, 401)

    async def test_discord_role_personas_and_meeting_transcript(self) -> None:
        from app.infrastructure.ai.roles import TeamRole
        from app.infrastructure.notifications.notifier import NotificationService
        from app.use_cases.deliberation import MeetingTurn

        svc = NotificationService(webhook_url="https://discord.example/webhook")
        captured_payloads: list[dict] = []

        class _FakeResp:
            def raise_for_status(self) -> None:
                return None

        class _FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, json=None):
                captured_payloads.append(json)
                return _FakeResp()

        turns = [
            MeetingTurn(role=TeamRole.PM, speaker_name="PM", round_number=1, statement="Fokus pada MVP dulu."),
            MeetingTurn(role=TeamRole.DEVELOPER, speaker_name="Dev", round_number=2, statement="Patch cukup 20 baris."),
            MeetingTurn(role=TeamRole.QA, speaker_name="QA", round_number=3, statement="Tambahkan unit test edge-case."),
        ]

        with patch("httpx.AsyncClient", _FakeClient):
            sent = await svc.send_meeting_transcript(
                task_id="task-discord-role-1",
                task_title="Mirror meeting to Discord",
                topic="Arsitektur",
                turns=turns,
                consensus_summary="Jalankan Opsi B.",
                recommended_action="Approve Opsi B",
            )

        self.assertEqual(sent, 4)
        usernames = [p["username"] for p in captured_payloads]
        self.assertEqual(
            usernames,
            [
                "PM Agent (Product Manager)",
                "Dev Agent (Software Engineer)",
                "QA Agent (Quality Assurance)",
                "Tech Lead (Consensus)",
            ],
        )


if __name__ == "__main__":
    unittest.main()
