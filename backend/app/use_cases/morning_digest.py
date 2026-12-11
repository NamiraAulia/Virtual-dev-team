from __future__ import annotations

"""
Morning Digest Service (Phase 3: Automated Daily Report).

Generates a token-efficient daily morning digest for the project owner:
1. Calculates numerical aggregates via deterministic Python code (0 tokens).
2. Generates a 1-paragraph narrative and top focus recommendation using a lightweight Gemini call.
3. Formats notification payload ready for Telegram / Discord / Chat.
"""

import logging
from datetime import datetime, timezone, timedelta
from typing import Any, List, Optional
from pydantic import BaseModel, Field

from google import genai
from google.genai import types

from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.database.supabase_client import SupabaseClient

logger = logging.getLogger(__name__)


class PendingDecisionItem(BaseModel):
    task_id: str
    title: str
    status: str
    created_at: datetime


class DigestMetrics(BaseModel):
    total_active_tasks: int
    tasks_waiting_decision: int
    new_issues_24h: int
    stale_prs_count: int
    pending_items: List[PendingDecisionItem]


class MorningDigest(BaseModel):
    date: str
    metrics: DigestMetrics
    greeting: str
    narrative_summary: str
    top_action_today: str
    formatted_markdown: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MorningDigestService:
    """Service to compute and format the Morning Digest."""

    def __init__(self, model_name: str = "gemini-flash-latest") -> None:
        self.model_name = model_name

    def compute_metrics(self, db: SupabaseClient) -> DigestMetrics:
        """Compute system metrics using pure Python scripts (0 LLM tokens)."""
        tasks = db.list_tasks()
        now = datetime.now(timezone.utc)
        cutoff_24h = now - timedelta(hours=24)

        total_active = 0
        waiting_decision = 0
        new_24h = 0
        stale_prs = 0
        pending_items: List[PendingDecisionItem] = []

        for t in tasks:
            if t.status in [TaskStatus.PENDING, TaskStatus.EXPLORING, TaskStatus.PLAN_READY]:
                total_active += 1

            if t.status in [TaskStatus.PLAN_READY, TaskStatus.PATCH_READY]:
                waiting_decision += 1
                pending_items.append(
                    PendingDecisionItem(
                        task_id=t.id,
                        title=t.title,
                        status=t.status.value,
                        created_at=t.created_at,
                    )
                )

            if t.status == TaskStatus.PR_CREATED:
                stale_prs += 1

            # Check 24h creation
            if t.created_at and t.created_at >= cutoff_24h:
                new_24h += 1

        return DigestMetrics(
            total_active_tasks=total_active,
            tasks_waiting_decision=waiting_decision,
            new_issues_24h=new_24h,
            stale_prs_count=stale_prs,
            pending_items=pending_items[:5],  # top 5
        )

    async def generate_digest(
        self,
        db: SupabaseClient,
        api_key: str,
        language: str = "id",
    ) -> MorningDigest:
        """Generate the complete Morning Digest with aggregated stats and AI narrative."""
        metrics = self.compute_metrics(db)
        today_str = datetime.now(timezone.utc).strftime("%d %B %Y")

        # Compact prompt with raw numbers to minimize token consumption
        prompt = (
            f"Statistik Proyek Hari Ini ({today_str}):\n"
            f"- Total Tugas Aktif: {metrics.total_active_tasks}\n"
            f"- Tugas Menunggu Keputusan Pemilik: {metrics.tasks_waiting_decision}\n"
            f"- Masalah/Issue Baru 24 Jam Terakhir: {metrics.new_issues_24h}\n"
            f"- Pull Request Menggantung: {metrics.stale_prs_count}\n"
            f"- Contoh Tugas Menunggu: {[item.title for item in metrics.pending_items]}\n\n"
            "Tugas Anda: Tuliskan salam pembuka ramah, 1 paragraf ringkasan naratif tentang kesehatan proyek, "
            "dan 1 tindakan utama yang paling mendesak untuk pemilik hari ini."
        )

        sys_inst = (
            "You are the Virtual Dev Team PM preparing the daily morning briefing for the project owner. "
            "Respond in professional, encouraging Bahasa Indonesia. Be concise and actionable."
            if language == "id"
            else "You are the Virtual Dev Team PM preparing the daily morning briefing. Be concise and actionable."
        )

        client = genai.Client(api_key=api_key)
        try:
            resp = client.models.generate_content(
                model=self.model_name,
                contents=[types.Content(role="user", parts=[types.Part.from_text(text=prompt)])],
                config=types.GenerateContentConfig(temperature=0.2, system_instruction=sys_inst),
            )
            narrative = (resp.text or "").strip()
        except Exception as e:
            logger.warning("Failed to generate AI narrative for morning digest: %s", e)
            narrative = (
                f"Selamat pagi! Proyek sampingan Anda memiliki {metrics.total_active_tasks} tugas aktif, "
                f"dengan {metrics.tasks_waiting_decision} tugas menunggu persetujuan Anda."
            )

        top_action = (
            f"Review dan putuskan {metrics.tasks_waiting_decision} tugas yang menunggu opsi rencana."
            if metrics.tasks_waiting_decision > 0
            else "Semua tugas terpantau rapi. Tidak ada blocker hari ini."
        )

        # Formatted markdown output suitable for Telegram, Discord, or UI display
        pending_lines = (
            "\n".join([f"  • `{item.status}`: {item.title}" for item in metrics.pending_items])
            if metrics.pending_items
            else "  • Tidak ada tugas menunggu keputusan."
        )

        formatted_md = (
            f"🌅 **Laporan Pagi Virtual Dev Team — {today_str}**\n\n"
            f"{narrative}\n\n"
            f"📊 **Ringkasan Angka:**\n"
            f"- 📌 Tugas Aktif: **{metrics.total_active_tasks}**\n"
            f"- ⏳ Menunggu Keputusan: **{metrics.tasks_waiting_decision}**\n"
            f"- 🆕 Masukan Baru 24 Jam: **{metrics.new_issues_24h}**\n"
            f"- 🔀 PR Draft Menggantung: **{metrics.stale_prs_count}**\n\n"
            f"🎯 **Tugas Memerlukan Keputusan:**\n"
            f"{pending_lines}\n\n"
            f"⚡ **Fokus Utama Hari Ini:** {top_action}"
        )

        return MorningDigest(
            date=today_str,
            metrics=metrics,
            greeting=f"Selamat Pagi! Briefing {today_str}",
            narrative_summary=narrative,
            top_action_today=top_action,
            formatted_markdown=formatted_md,
        )


morning_digest_service = MorningDigestService()

