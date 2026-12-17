from __future__ import annotations

"""
Phase 5 KPI & Telemetry Service.

Computes deterministic engineering KPIs (0 LLM tokens):
- Acceptance Rate (target >= 80%)
- Average Turnaround Time in minutes (target <= 10 min)
- Monthly/Cumulative Token Usage & Estimated Cost (USD)
- CI Self-Healing & PR Review counts
- Episodic Memory inventory
"""

import re
from datetime import datetime, timezone
from typing import List
from pydantic import BaseModel, Field

from app.domain.episodic_memory import EpisodicMemoryRecord
from app.domain.task import TaskStatus
from app.infrastructure.database.supabase_client import SupabaseClient

# Gemini Flash reference pricing per 1M tokens (USD)
_PROMPT_COST_PER_1M = 0.075
_COMPLETION_COST_PER_1M = 0.30

_PROMPT_RE = re.compile(r"Prompt Tokens:\s*(\d+)")
_COMPLETION_RE = re.compile(r"Completion Tokens:\s*(\d+)")
_TOTAL_RE = re.compile(r"Total Tokens:\s*(\d+)")


class KPIMetrics(BaseModel):
    """Aggregated Phase 5 KPI metrics."""

    total_tasks: int
    decided_tasks: int
    accepted_tasks: int
    rejected_tasks: int
    acceptance_rate_pct: float
    acceptance_target_met: bool
    avg_turnaround_minutes: float
    turnaround_target_met: bool
    total_prompt_tokens: int
    total_completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    ci_self_heal_events: int
    pr_review_events: int
    episodic_memories_count: int
    auto_merged_count: int = 0
    healed_verified_count: int = 0
    auto_rolled_back_count: int = 0
    autonomous_success_rate_pct: float = 100.0


class KPISummaryResponse(BaseModel):
    """Full KPI & Episodic Memory response."""

    metrics: KPIMetrics
    episodic_memories: List[EpisodicMemoryRecord] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class KPIService:
    """Deterministic Phase 5 KPI aggregator."""

    def compute_summary(self, db: SupabaseClient) -> KPISummaryResponse:
        tasks = db.list_tasks()
        memories = db.list_episodic_memories(limit=25)

        accepted_statuses = {
            TaskStatus.APPROVED,
            TaskStatus.ANALYSIS_COMPLETED,
            TaskStatus.PATCH_READY,
            TaskStatus.PR_CREATED,
            TaskStatus.MERGED_DEPLOYING,
            TaskStatus.HEALED_VERIFIED,
        }
        decided_statuses = accepted_statuses | {TaskStatus.REJECTED, TaskStatus.AUTO_ROLLED_BACK}

        accepted_count = 0
        rejected_count = 0
        auto_merged_count = 0
        healed_verified_count = 0
        auto_rolled_back_count = 0
        turnaround_minutes_list: list[float] = []

        total_prompt = 0
        total_completion = 0
        total_tokens = 0
        ci_events = 0
        pr_review_events = 0

        for t in tasks:
            if t.status in accepted_statuses:
                accepted_count += 1
            elif t.status == TaskStatus.REJECTED:
                rejected_count += 1
            elif t.status == TaskStatus.AUTO_ROLLED_BACK:
                auto_rolled_back_count += 1

            if t.status == TaskStatus.HEALED_VERIFIED:
                healed_verified_count += 1

            vb = t.verification_breakdown if isinstance(t.verification_breakdown, dict) else {}
            if isinstance(vb.get("auto_merge"), dict) and vb["auto_merge"].get("merged_sha"):
                auto_merged_count += 1

            if t.status in decided_statuses and t.created_at and t.updated_at:
                delta_min = max(0.0, (t.updated_at - t.created_at).total_seconds() / 60.0)
                turnaround_minutes_list.append(delta_min)

            for log in db.get_logs_by_task(t.id):
                if log.tool_name == "token_usage_metrics":
                    out = log.tool_output or ""
                    pm = _PROMPT_RE.search(out)
                    cm = _COMPLETION_RE.search(out)
                    tm = _TOTAL_RE.search(out)
                    p_val = int(pm.group(1)) if pm else 0
                    c_val = int(cm.group(1)) if cm else 0
                    t_val = int(tm.group(1)) if tm else (p_val + c_val)
                    total_prompt += p_val
                    total_completion += c_val
                    total_tokens += t_val
                elif log.tool_name == "github_ci_failure":
                    ci_events += 1
                elif log.tool_name == "github_pr_review":
                    pr_review_events += 1

        decided_count = accepted_count + rejected_count + auto_rolled_back_count
        acceptance_rate = (
            round((accepted_count / decided_count) * 100.0, 1) if decided_count > 0 else 100.0
        )
        autonomous_outcomes = healed_verified_count + auto_rolled_back_count
        autonomous_success_rate = (
            round((healed_verified_count / autonomous_outcomes) * 100.0, 1)
            if autonomous_outcomes > 0
            else 100.0
        )
        avg_turnaround = (
            round(sum(turnaround_minutes_list) / len(turnaround_minutes_list), 2)
            if turnaround_minutes_list
            else 0.0
        )

        est_cost = round(
            (total_prompt / 1_000_000.0) * _PROMPT_COST_PER_1M
            + (total_completion / 1_000_000.0) * _COMPLETION_COST_PER_1M,
            6,
        )

        metrics = KPIMetrics(
            total_tasks=len(tasks),
            decided_tasks=decided_count,
            accepted_tasks=accepted_count,
            rejected_tasks=rejected_count,
            acceptance_rate_pct=acceptance_rate,
            acceptance_target_met=acceptance_rate >= 80.0,
            avg_turnaround_minutes=avg_turnaround,
            turnaround_target_met=avg_turnaround <= 10.0,
            total_prompt_tokens=total_prompt,
            total_completion_tokens=total_completion,
            total_tokens=total_tokens,
            estimated_cost_usd=est_cost,
            ci_self_heal_events=ci_events,
            pr_review_events=pr_review_events,
            episodic_memories_count=len(memories),
            auto_merged_count=auto_merged_count,
            healed_verified_count=healed_verified_count,
            auto_rolled_back_count=auto_rolled_back_count,
            autonomous_success_rate_pct=autonomous_success_rate,
        )

        return KPISummaryResponse(
            metrics=metrics,
            episodic_memories=memories,
        )


kpi_service = KPIService()
