from __future__ import annotations

"""
Notification Dispatcher.

Sends real-time Discord Webhook notifications (rich embeds) when
AI tasks reach plan_ready, patch_ready, or when Morning Digest is dispatched.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app.config import get_settings
from app.infrastructure.security.sanitizer import DataSanitizer

logger = logging.getLogger(__name__)

# Discord embed colors (decimal RGB)
COLOR_BLUE = 3447003    # Plan Ready (info / deliberation)
COLOR_GREEN = 3066993   # Patch Ready (pass)
COLOR_AMBER = 15105570  # Patch Ready (needs_attention)
COLOR_RED = 15158332    # Patch Ready (blocked / security warning)
COLOR_INDIGO = 5793266  # Morning Digest


def _truncate(text: str, limit: int) -> str:
    """Safely sanitize and truncate text to respect Discord embed limits."""
    clean = DataSanitizer.sanitize_text(text or "")
    if len(clean) <= limit:
        return clean
    return clean[: limit - 3].rstrip() + "..."


class NotificationService:
    """Dispatches Discord webhook alerts for task events and digests."""

    def __init__(self, webhook_url: Optional[str] = None) -> None:
        self.webhook_url = webhook_url

    def _resolve_webhook_url(self, override_url: Optional[str] = None) -> Optional[str]:
        """Resolve webhook URL from explicit override, instance config, or Settings."""
        if override_url:
            return override_url
        if self.webhook_url:
            return self.webhook_url
        try:
            return get_settings().discord_webhook_url
        except Exception:
            return None

    async def send_discord_embed(
        self,
        *,
        title: str,
        description: str,
        color: int = COLOR_BLUE,
        fields: Optional[list[dict[str, Any]]] = None,
        footer_text: str = "Virtual Dev Team • Plan-First Multi-Role",
        webhook_url: Optional[str] = None,
    ) -> bool:
        """Send a formatted Discord embed payload via webhook."""
        target_url = self._resolve_webhook_url(webhook_url)
        if not target_url:
            logger.info("NotificationService: No Discord webhook_url configured. Skipping alert.")
            return False

        embed: dict[str, Any] = {
            "title": _truncate(title, 256),
            "description": _truncate(description, 4096),
            "color": color,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "footer": {"text": _truncate(footer_text, 2048)},
        }
        if fields:
            embed["fields"] = [
                {
                    "name": _truncate(str(f.get("name", "")), 256),
                    "value": _truncate(str(f.get("value", "-")), 1024),
                    "inline": bool(f.get("inline", True)),
                }
                for f in fields[:25]
            ]

        payload = {
            "username": "Virtual Dev Team",
            "embeds": [embed],
        }

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.post(target_url, json=payload)
                response.raise_for_status()
                logger.info("NotificationService: Dispatched Discord embed '%s'", title)
                return True
        except Exception as e:
            logger.error("NotificationService: Failed to dispatch Discord alert: %s", e)
            return False

    async def send_plan_ready_alert(
        self,
        task_id: str,
        title: str,
        repo_full_name: str,
        recommendation: str,
        options_count: int = 3,
        webhook_url: Optional[str] = None,
    ) -> bool:
        """Send a Discord notification when PM formulates a 3-option StandardPlan."""
        return await self.send_discord_embed(
            title=f"Plan Ready: {title}",
            description=(
                "PM & arsitek AI telah menyusun opsi rencana implementasi.\n"
                "Silakan pilih opsi (A/B/C) atau lanjutkan deliberasi di Command Board."
            ),
            color=COLOR_BLUE,
            fields=[
                {"name": "Repo", "value": f"`{repo_full_name}`", "inline": True},
                {"name": "Rekomendasi PM", "value": f"Opsi **{recommendation}** ({options_count} opsi)", "inline": True},
                {"name": "Task ID", "value": f"`{task_id}`", "inline": False},
            ],
            webhook_url=webhook_url,
        )

    async def send_patch_ready_alert(
        self,
        task_id: str,
        title: str,
        repo_full_name: str,
        patch_count: int,
        qa_verdict: Optional[str] = None,
        qa_score: Optional[float] = None,
        confidence_score: Optional[float] = None,
        webhook_url: Optional[str] = None,
    ) -> bool:
        """Send a Discord notification when an AI patch passes QA Gatekeeper and is ready for review."""
        verdict = (qa_verdict or "pass").lower()
        if verdict == "blocked":
            color = COLOR_RED
        elif verdict == "needs_attention":
            color = COLOR_AMBER
        else:
            color = COLOR_GREEN

        fields: list[dict[str, Any]] = [
            {"name": "Repo", "value": f"`{repo_full_name}`", "inline": True},
            {"name": "Patches", "value": str(patch_count), "inline": True},
        ]
        if qa_verdict is not None:
            score_label = f" ({qa_score:.0f}/100)" if qa_score is not None else ""
            fields.append({"name": "QA Gatekeeper", "value": f"`{qa_verdict.upper()}`{score_label}", "inline": True})
        if confidence_score is not None:
            fields.append({"name": "Confidence", "value": f"{confidence_score:.0f}%", "inline": True})
        fields.append({"name": "Task ID", "value": f"`{task_id}`", "inline": False})

        return await self.send_discord_embed(
            title=f"Patch Ready for Review: {title}",
            description="Patch telah diverifikasi AST & QA Reviewer Gatekeeper. Silakan review & approve di Command Board.",
            color=color,
            fields=fields,
            webhook_url=webhook_url,
        )

    async def send_morning_digest(
        self,
        digest: Any,
        webhook_url: Optional[str] = None,
    ) -> bool:
        """Send the daily MorningDigest summary as a Discord embed."""
        metrics = getattr(digest, "metrics", None)
        fields: list[dict[str, Any]] = []
        if metrics is not None:
            fields.extend(
                [
                    {"name": "Active Tasks", "value": str(metrics.total_active_tasks), "inline": True},
                    {"name": "Waiting Decision", "value": str(metrics.tasks_waiting_decision), "inline": True},
                    {"name": "New (24h)", "value": str(metrics.new_issues_24h), "inline": True},
                    {"name": "Open PRs", "value": str(metrics.stale_prs_count), "inline": True},
                ]
            )
        top_action = getattr(digest, "top_action_today", None)
        if top_action:
            fields.append({"name": "Top Action Today", "value": str(top_action), "inline": False})

        date_str = getattr(digest, "date", "Today")
        narrative = getattr(digest, "narrative_summary", "") or getattr(digest, "formatted_markdown", "")
        return await self.send_discord_embed(
            title=f"Morning Digest — {date_str}",
            description=narrative,
            color=COLOR_INDIGO,
            fields=fields,
            webhook_url=webhook_url,
        )

    async def send_auto_rollback_alert(
        self,
        task_id: str,
        title: str,
        repo_full_name: str,
        revert_sha: str,
        error_title: str,
        webhook_url: Optional[str] = None,
    ) -> bool:
        """Send an urgent Discord alert when PostDeployWatchdog auto-reverts a merge."""
        return await self.send_discord_embed(
            title=f"Auto-Rollback Triggered: {title}",
            description=(
                "Sentry mendeteksi regresi dalam jendela pemantauan pasca-merge.\n"
                "Perubahan telah di-revert otomatis ke commit aman sebelumnya."
            ),
            color=COLOR_RED,
            fields=[
                {"name": "Repo", "value": f"`{repo_full_name}`", "inline": True},
                {"name": "Revert SHA", "value": f"`{revert_sha[:10] if revert_sha else 'N/A'}`", "inline": True},
                {"name": "Sentry Error", "value": _truncate(error_title, 256), "inline": False},
                {"name": "Task ID", "value": f"`{task_id}`", "inline": False},
            ],
            webhook_url=webhook_url,
        )

    async def send_healed_verified_alert(
        self,
        task_id: str,
        title: str,
        repo_full_name: str,
        merged_sha: str,
        window_minutes: int,
        webhook_url: Optional[str] = None,
    ) -> bool:
        """Send a Discord confirmation when a merged task passes the post-deploy watch window."""
        return await self.send_discord_embed(
            title=f"Healed & Verified: {title}",
            description=(
                f"Tidak ada regresi Sentry selama {window_minutes} menit pasca-merge.\n"
                "Perbaikan dinyatakan aman di produksi."
            ),
            color=COLOR_GREEN,
            fields=[
                {"name": "Repo", "value": f"`{repo_full_name}`", "inline": True},
                {"name": "Merged SHA", "value": f"`{merged_sha[:10] if merged_sha else 'N/A'}`", "inline": True},
                {"name": "Task ID", "value": f"`{task_id}`", "inline": False},
            ],
            webhook_url=webhook_url,
        )


notifier = NotificationService()
