from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from app.config import get_settings
from app.domain.patch import PatchAction, PatchSet
from app.domain.task import TaskRecord, TaskStatus
from app.main import app
from app.presentation.api_v1.webhooks.discord import get_db


class TestDiscordInteractionsWebhook(unittest.TestCase):
    def setUp(self) -> None:
        self._priv_key = Ed25519PrivateKey.generate()
        pub_bytes = self._priv_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self._pub_hex = pub_bytes.hex()

        self._settings = get_settings().model_copy(
            update={
                "discord_public_key": self._pub_hex,
                "discord_application_id": "app-123456",
                "discord_bot_token": "bot-token-dummy",
            }
        )
        self.mock_db = MagicMock()
        self.sample_task = TaskRecord(
            id="12345678-aaaa-bbbb-cccc-1234567890ab",
            title="Fix auth check",
            description="Ensure token expiry is validated",
            repo_full_name="NamiraAulia/Virtual-dev-team",
            status=TaskStatus.PLAN_READY,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        self.mock_db.get_task.return_value = self.sample_task
        self.mock_db.get_plan.return_value = None
        self.mock_db.list_episodic_memories.return_value = []

        app.dependency_overrides[get_settings] = lambda: self._settings
        app.dependency_overrides[get_db] = lambda: self.mock_db
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()

    def _signed_post(self, payload: dict) -> tuple[int, dict]:
        raw = json.dumps(payload).encode("utf-8")
        ts = "1700000000"
        sig = self._priv_key.sign(ts.encode("utf-8") + raw).hex()
        resp = self.client.post(
            "/api/v1/webhooks/discord",
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-Signature-Ed25519": sig,
                "X-Signature-Timestamp": ts,
            },
        )
        return resp.status_code, resp.json()

    def test_ping_valid_and_invalid_signature(self) -> None:
        code, body = self._signed_post({"type": 1})
        self.assertEqual(code, 200)
        self.assertEqual(body, {"type": 1})

        bad_resp = self.client.post(
            "/api/v1/webhooks/discord",
            json={"type": 1},
            headers={
                "X-Signature-Ed25519": "00" * 64,
                "X-Signature-Timestamp": "1700000000",
            },
        )
        self.assertEqual(bad_resp.status_code, 401)

    def test_slash_chat_returns_deferred_and_posts_followup(self) -> None:
        from app.infrastructure.ai.roles import TeamRole
        from app.use_cases.deliberation import RoleChatMessage

        fake_reply = RoleChatMessage(role=TeamRole.PM, message="Prioritaskan validasi token dulu.")
        with (
            patch(
                "app.presentation.api_v1.webhooks.discord.deliberation_engine.chat_with_role",
                new=AsyncMock(return_value=fake_reply),
            ),
            patch(
                "app.presentation.api_v1.webhooks.discord._send_followup",
                new=AsyncMock(),
            ) as mock_followup,
        ):
            code, body = self._signed_post(
                {
                    "type": 2,
                    "application_id": "app-123456",
                    "token": "tok-xyz",
                    "data": {
                        "name": "chat",
                        "options": [
                            {"name": "role", "value": "pm"},
                            {"name": "task_id", "value": "12345678"},
                            {"name": "message", "value": "Apa prioritasnya?"},
                        ],
                    },
                }
            )

        self.assertEqual(code, 200)
        self.assertEqual(body, {"type": 5})
        mock_followup.assert_awaited_once()
        sent_text = mock_followup.await_args.args[2]
        self.assertIn("[PM]", sent_text)
        self.assertIn("Prioritaskan validasi token dulu.", sent_text)

    def test_button_approve_and_reject(self) -> None:
        fake_patch = PatchSet(
            task_id=self.sample_task.id,
            summary="Added expiry check",
            actions=[
                PatchAction(
                    file_path="auth.py",
                    search_block="return True",
                    replace_block="return not expired",
                    explanation="Check expiry",
                )
            ],
        )
        with (
            patch(
                "app.presentation.api_v1.webhooks.discord._patch_use_case.execute",
                new=AsyncMock(return_value=(self.sample_task, fake_patch)),
            ),
            patch(
                "app.presentation.api_v1.webhooks.discord._send_followup",
                new=AsyncMock(),
            ) as mock_followup,
        ):
            code, body = self._signed_post(
                {
                    "type": 3,
                    "application_id": "app-123456",
                    "token": "tok-btn",
                    "data": {"custom_id": f"approve:{self.sample_task.id}:B"},
                }
            )
        self.assertEqual(code, 200)
        self.assertEqual(body, {"type": 5})
        mock_followup.assert_awaited_once()
        self.assertIn("Opsi **B** disetujui", mock_followup.await_args.args[2])

        code_rej, body_rej = self._signed_post(
            {
                "type": 3,
                "application_id": "app-123456",
                "token": "tok-btn-2",
                "data": {"custom_id": f"reject:{self.sample_task.id}"},
            }
        )
        self.assertEqual(code_rej, 200)
        self.assertEqual(body_rej["type"], 4)
        self.mock_db.update_task_status.assert_called_with(self.sample_task.id, TaskStatus.REJECTED)

    def test_slash_tanya_and_scan_commands(self) -> None:
        from app.domain.project import ProjectRecord
        from app.infrastructure.ai.roles import TeamRole
        from app.use_cases.deliberation import RoleChatMessage
        from app.use_cases.repo_scanner import ScanResult

        fake_reply = RoleChatMessage(role=TeamRole.DEVELOPER, message="Struktur repo bersih.")
        with (
            patch(
                "app.presentation.api_v1.webhooks.discord.deliberation_engine.chat_with_role",
                new=AsyncMock(return_value=fake_reply),
            ),
            patch(
                "app.presentation.api_v1.webhooks.discord._send_followup",
                new=AsyncMock(),
            ) as mock_followup,
        ):
            code, body = self._signed_post(
                {
                    "type": 2,
                    "application_id": "app-123456",
                    "token": "tok-tanya",
                    "data": {
                        "name": "tanya",
                        "options": [
                            {"name": "message", "value": "Apakah repo ini aman?"},
                            {"name": "role", "value": "developer"},
                        ],
                    },
                }
            )
        self.assertEqual(code, 200)
        self.assertEqual(body, {"type": 5})
        self.assertIn("[DEVELOPER]", mock_followup.await_args.args[2])

        self.mock_db.list_projects.return_value = [
            ProjectRecord(
                id="proj-1",
                name="Virtual-dev-team",
                repo_full_name="NamiraAulia/Virtual-dev-team",
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )
        ]
        fake_scan = ScanResult(
            project_id="proj-1",
            status="completed",
            files_scanned=5,
            proposed_task_ids=[],
            message="Tidak ditemukan masalah kritis.",
        )
        with (
            patch(
                "app.presentation.api_v1.webhooks.discord.repo_scanner_use_case.execute",
                new=AsyncMock(return_value=fake_scan),
            ),
            patch(
                "app.presentation.api_v1.webhooks.discord._send_followup",
                new=AsyncMock(),
            ) as mock_scan_followup,
        ):
            code_s, body_s = self._signed_post(
                {
                    "type": 2,
                    "application_id": "app-123456",
                    "token": "tok-scan",
                    "data": {"name": "scan", "options": [{"name": "repo", "value": "Virtual-dev-team"}]},
                }
            )
        self.assertEqual(code_s, 200)
        self.assertEqual(body_s, {"type": 5})
        self.assertIn("Hasil Scan `NamiraAulia/Virtual-dev-team`", mock_scan_followup.await_args.args[2])


if __name__ == "__main__":
    unittest.main()
