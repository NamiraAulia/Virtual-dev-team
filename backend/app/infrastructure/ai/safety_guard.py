from __future__ import annotations

"""
Autonomous Safety Guard, Circuit Breaker, Loop Detector & Kill Switch (Level 5 — Lab 3).

Deterministic, zero-LLM safety harness sitting between `policy_gate.py` (Lab 2)
and autonomous side effects (Draft PR creation & GitHub CI self-healing loops):

1. Emergency Kill Switch (`AUTONOMOUS_KILL_SWITCH` env var OR runtime Owner toggle).
2. Read-Only (`Mode Intip`) & `AUTONOMOUS_MODE` opt-in check.
3. Cost & Token Circuit Breaker (daily UTC USD budget + per-task token cap).
4. Loop Detector (max self-healing cycles per task + duplicate patch fingerprint check).
"""

import hashlib
import json
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Optional

from app.domain.patch import PatchSet
from app.infrastructure.ai.policy_gate import PolicyDecision

if TYPE_CHECKING:
    from app.config import Settings
    from app.domain.task import TaskRecord
    from app.infrastructure.database.supabase_client import SupabaseClient

# Reference pricing matching KPIService (USD per 1M tokens)
_PROMPT_COST_PER_1M = 0.075
_COMPLETION_COST_PER_1M = 0.30

_PROMPT_RE = re.compile(r"Prompt Tokens:\s*(\d+)")
_COMPLETION_RE = re.compile(r"Completion Tokens:\s*(\d+)")
_TOTAL_RE = re.compile(r"Total Tokens:\s*(\d+)")


@dataclass
class RuntimeKillSwitchState:
    engaged: bool = False
    updated_by: Optional[str] = None
    reason: Optional[str] = None
    updated_at: Optional[datetime] = None


_kill_switch_lock = threading.Lock()
_runtime_kill_switch = RuntimeKillSwitchState()


def get_runtime_kill_switch() -> RuntimeKillSwitchState:
    with _kill_switch_lock:
        return RuntimeKillSwitchState(
            engaged=_runtime_kill_switch.engaged,
            updated_by=_runtime_kill_switch.updated_by,
            reason=_runtime_kill_switch.reason,
            updated_at=_runtime_kill_switch.updated_at,
        )


def set_runtime_kill_switch(
    engaged: bool,
    *,
    actor: str = "owner",
    reason: Optional[str] = None,
) -> RuntimeKillSwitchState:
    with _kill_switch_lock:
        _runtime_kill_switch.engaged = bool(engaged)
        _runtime_kill_switch.updated_by = actor
        _runtime_kill_switch.reason = (reason or "").strip() or None
        _runtime_kill_switch.updated_at = datetime.now(timezone.utc)
        return RuntimeKillSwitchState(
            engaged=_runtime_kill_switch.engaged,
            updated_by=_runtime_kill_switch.updated_by,
            reason=_runtime_kill_switch.reason,
            updated_at=_runtime_kill_switch.updated_at,
        )


def reset_runtime_kill_switch() -> None:
    """Reset in-memory runtime kill switch (used by tests)."""
    with _kill_switch_lock:
        _runtime_kill_switch.engaged = False
        _runtime_kill_switch.updated_by = None
        _runtime_kill_switch.reason = None
        _runtime_kill_switch.updated_at = None


def is_kill_switch_engaged(settings: Any) -> tuple[bool, Optional[str]]:
    """Return `(engaged, source)` combining env `AUTONOMOUS_KILL_SWITCH` and runtime toggle."""
    if bool(getattr(settings, "autonomous_kill_switch", False)):
        return True, "env:AUTONOMOUS_KILL_SWITCH"
    rt = get_runtime_kill_switch()
    if rt.engaged:
        suffix = f" ({rt.reason})" if rt.reason else ""
        return True, f"runtime:{rt.updated_by or 'owner'}{suffix}"
    return False, None


def compute_patch_fingerprint(patch_set: PatchSet) -> str:
    """Stable SHA-256 fingerprint of a PatchSet's target files and replacement blocks."""
    canonical = [
        {
            "file_path": a.file_path.strip(),
            "search_block": a.search_block.strip(),
            "replace_block": (a.replace_block or "").strip(),
        }
        for a in sorted(patch_set.actions, key=lambda x: (x.file_path, x.search_block))
    ]
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _parse_token_log(output: str) -> tuple[int, int, int]:
    pm = _PROMPT_RE.search(output)
    cm = _COMPLETION_RE.search(output)
    tm = _TOTAL_RE.search(output)
    p_val = int(pm.group(1)) if pm else 0
    c_val = int(cm.group(1)) if cm else 0
    t_val = int(tm.group(1)) if tm else (p_val + c_val)
    return p_val, c_val, t_val


def compute_token_spend(
    db: SupabaseClient,
    task_id: Optional[str] = None,
    *,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Compute today's UTC token cost across all tasks plus total tokens for `task_id`."""
    ref_now = now or datetime.now(timezone.utc)
    today = ref_now.astimezone(timezone.utc).date()

    daily_prompt = 0
    daily_completion = 0
    daily_tokens = 0
    task_tokens = 0

    try:
        tasks = db.list_tasks() or []
    except Exception:
        tasks = []

    seen_task_ids: set[str] = set()
    for t in tasks:
        tid = getattr(t, "id", None)
        if not isinstance(tid, str):
            continue
        seen_task_ids.add(tid)
        for log in db.get_logs_by_task(tid) or []:
            if getattr(log, "tool_name", None) != "token_usage_metrics":
                continue
            p_val, c_val, t_val = _parse_token_log(getattr(log, "tool_output", "") or "")
            if tid == task_id:
                task_tokens += t_val
            created_at = getattr(log, "created_at", None)
            if isinstance(created_at, datetime):
                log_date = (
                    created_at.astimezone(timezone.utc).date()
                    if created_at.tzinfo
                    else created_at.date()
                )
                if log_date == today:
                    daily_prompt += p_val
                    daily_completion += c_val
                    daily_tokens += t_val
            else:
                daily_prompt += p_val
                daily_completion += c_val
                daily_tokens += t_val

    if task_id and task_id not in seen_task_ids:
        for log in db.get_logs_by_task(task_id) or []:
            if getattr(log, "tool_name", None) == "token_usage_metrics":
                _, _, t_val = _parse_token_log(getattr(log, "tool_output", "") or "")
                task_tokens += t_val

    daily_cost_usd = round(
        (daily_prompt / 1_000_000.0) * _PROMPT_COST_PER_1M
        + (daily_completion / 1_000_000.0) * _COMPLETION_COST_PER_1M,
        6,
    )
    return {
        "daily_tokens": daily_tokens,
        "daily_cost_usd": daily_cost_usd,
        "task_tokens": task_tokens,
    }


def inspect_task_loop_history(
    db: SupabaseClient,
    task_id: str,
    patch_fingerprint: Optional[str] = None,
) -> dict[str, Any]:
    """Inspect task logs for self-healing cycle counts and repeated patch fingerprints."""
    ci_cycles = 0
    auto_pr_count = 0
    prior_fingerprints: set[str] = set()

    for log in db.get_logs_by_task(task_id) or []:
        name = getattr(log, "tool_name", "")
        t_input = getattr(log, "tool_input", None) or {}
        if name in ("github_ci_failure", "github_pr_review"):
            ci_cycles += 1
        elif name in ("autonomous_pr_created", "autonomous_safety_gate"):
            if name == "autonomous_pr_created":
                auto_pr_count += 1
            fp = t_input.get("patch_fingerprint") if isinstance(t_input, dict) else None
            if isinstance(fp, str) and fp:
                prior_fingerprints.add(fp)

    duplicate_patch = bool(patch_fingerprint and patch_fingerprint in prior_fingerprints)
    return {
        "ci_cycles": ci_cycles,
        "auto_pr_count": auto_pr_count,
        "total_cycles": max(ci_cycles, auto_pr_count),
        "duplicate_patch": duplicate_patch,
    }


@dataclass
class SafetyVerdict:
    """Auditable decision from the Level 5 Safety Guard."""

    allowed: bool
    halted_by: Optional[str]  # None when allowed
    reason: str
    patch_fingerprint: Optional[str] = None
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "halted_by": self.halted_by,
            "reason": self.reason,
            "patch_fingerprint": self.patch_fingerprint,
            "metrics": self.metrics,
        }


def evaluate_autonomous_safety(
    db: SupabaseClient,
    task: TaskRecord,
    patch_set: PatchSet,
    policy: PolicyDecision,
    settings: Settings,
) -> SafetyVerdict:
    """Decide whether an `auto_approve` patch may autonomously open a Draft PR."""
    daily_budget = float(getattr(settings, "autonomous_daily_budget_usd", 1.00))
    max_task_tokens = int(getattr(settings, "autonomous_task_max_tokens", 120_000))
    max_loops = int(getattr(settings, "autonomous_max_loop_cycles", 3))

    fingerprint = compute_patch_fingerprint(patch_set)
    spend = compute_token_spend(db, task.id)
    loops = inspect_task_loop_history(db, task.id, fingerprint)
    engaged, ks_source = is_kill_switch_engaged(settings)

    metrics = {
        **spend,
        **loops,
        "daily_budget_usd": daily_budget,
        "task_max_tokens": max_task_tokens,
        "max_loop_cycles": max_loops,
        "kill_switch_engaged": engaged,
        "kill_switch_source": ks_source,
        "autonomous_mode": bool(getattr(settings, "autonomous_mode", False)),
    }

    if engaged:
        return SafetyVerdict(
            allowed=False,
            halted_by="kill_switch",
            reason=f"Emergency kill switch is engaged ({ks_source}).",
            patch_fingerprint=fingerprint,
            metrics=metrics,
        )

    if bool(getattr(settings, "read_only_mode", False)):
        return SafetyVerdict(
            allowed=False,
            halted_by="read_only_mode",
            reason="Read-only mode (Mode Intip) is active; GitHub PR writes are disabled.",
            patch_fingerprint=fingerprint,
            metrics=metrics,
        )

    if not policy.auto_approve_eligible:
        return SafetyVerdict(
            allowed=False,
            halted_by="policy_gate",
            reason=f"Risk Policy decision is '{policy.decision}' (risk={policy.risk_level}).",
            patch_fingerprint=fingerprint,
            metrics=metrics,
        )

    if not bool(getattr(settings, "autonomous_mode", False)):
        return SafetyVerdict(
            allowed=False,
            halted_by="autonomous_mode_disabled",
            reason="Patch is eligible for auto_approve, but AUTONOMOUS_MODE is disabled (advisory mode).",
            patch_fingerprint=fingerprint,
            metrics=metrics,
        )

    if spend["daily_cost_usd"] >= daily_budget:
        return SafetyVerdict(
            allowed=False,
            halted_by="daily_cost_circuit_breaker",
            reason=(
                f"Daily cost circuit breaker tripped: ${spend['daily_cost_usd']:.4f} "
                f">= budget ${daily_budget:.2f}."
            ),
            patch_fingerprint=fingerprint,
            metrics=metrics,
        )

    if spend["task_tokens"] >= max_task_tokens:
        return SafetyVerdict(
            allowed=False,
            halted_by="task_token_circuit_breaker",
            reason=(
                f"Task token circuit breaker tripped: {spend['task_tokens']} tokens "
                f">= limit {max_task_tokens}."
            ),
            patch_fingerprint=fingerprint,
            metrics=metrics,
        )

    if loops["duplicate_patch"]:
        return SafetyVerdict(
            allowed=False,
            halted_by="loop_detector",
            reason=f"Loop detected: identical patch fingerprint ({fingerprint}) was already tried.",
            patch_fingerprint=fingerprint,
            metrics=metrics,
        )

    if loops["total_cycles"] >= max_loops:
        return SafetyVerdict(
            allowed=False,
            halted_by="loop_detector",
            reason=(
                f"Loop detected: task reached {loops['total_cycles']} autonomous cycles "
                f"(limit {max_loops})."
            ),
            patch_fingerprint=fingerprint,
            metrics=metrics,
        )

    return SafetyVerdict(
        allowed=True,
        halted_by=None,
        reason="All safety guards passed (kill switch off, within budget, no loop detected).",
        patch_fingerprint=fingerprint,
        metrics=metrics,
    )


def evaluate_self_healing_safety(
    db: SupabaseClient,
    task_id: Optional[str],
    settings: Settings,
) -> SafetyVerdict:
    """Guard GitHub CI / PR review self-healing webhooks against runaway loops or kill switch."""
    daily_budget = float(getattr(settings, "autonomous_daily_budget_usd", 1.00))
    max_task_tokens = int(getattr(settings, "autonomous_task_max_tokens", 120_000))
    max_loops = int(getattr(settings, "autonomous_max_loop_cycles", 3))

    engaged, ks_source = is_kill_switch_engaged(settings)
    spend = compute_token_spend(db, task_id)
    loops = inspect_task_loop_history(db, task_id) if task_id else {
        "ci_cycles": 0,
        "auto_pr_count": 0,
        "total_cycles": 0,
        "duplicate_patch": False,
    }
    metrics = {
        **spend,
        **loops,
        "daily_budget_usd": daily_budget,
        "task_max_tokens": max_task_tokens,
        "max_loop_cycles": max_loops,
        "kill_switch_engaged": engaged,
        "kill_switch_source": ks_source,
    }

    if engaged:
        return SafetyVerdict(
            allowed=False,
            halted_by="kill_switch",
            reason=f"Self-healing halted: emergency kill switch is engaged ({ks_source}).",
            metrics=metrics,
        )

    if spend["daily_cost_usd"] >= daily_budget:
        return SafetyVerdict(
            allowed=False,
            halted_by="daily_cost_circuit_breaker",
            reason=(
                f"Self-healing halted: daily cost ${spend['daily_cost_usd']:.4f} "
                f">= budget ${daily_budget:.2f}."
            ),
            metrics=metrics,
        )

    if task_id and spend["task_tokens"] >= max_task_tokens:
        return SafetyVerdict(
            allowed=False,
            halted_by="task_token_circuit_breaker",
            reason=(
                f"Self-healing halted: task used {spend['task_tokens']} tokens "
                f"(limit {max_task_tokens})."
            ),
            metrics=metrics,
        )

    if task_id and loops["ci_cycles"] >= max_loops:
        return SafetyVerdict(
            allowed=False,
            halted_by="loop_detector",
            reason=(
                f"Self-healing halted: task reached {loops['ci_cycles']} CI/review cycles "
                f"(limit {max_loops})."
            ),
            metrics=metrics,
        )

    return SafetyVerdict(
        allowed=True,
        halted_by=None,
        reason="Self-healing safety checks passed.",
        metrics=metrics,
    )


def evaluate_plan_safety(
    db: SupabaseClient,
    task: TaskRecord,
    policy: PolicyDecision,
    settings: Settings,
) -> SafetyVerdict:
    """Guard autonomous plan approval (`plan_ready` -> `approved`) before patch generation."""
    daily_budget = float(getattr(settings, "autonomous_daily_budget_usd", 1.00))
    max_task_tokens = int(getattr(settings, "autonomous_task_max_tokens", 120_000))
    max_loops = int(getattr(settings, "autonomous_max_loop_cycles", 3))

    spend = compute_token_spend(db, task.id)
    loops = inspect_task_loop_history(db, task.id)
    engaged, ks_source = is_kill_switch_engaged(settings)

    metrics = {
        **spend,
        **loops,
        "daily_budget_usd": daily_budget,
        "task_max_tokens": max_task_tokens,
        "max_loop_cycles": max_loops,
        "kill_switch_engaged": engaged,
        "kill_switch_source": ks_source,
        "autonomous_mode": bool(getattr(settings, "autonomous_mode", False)),
    }

    if engaged:
        return SafetyVerdict(
            allowed=False,
            halted_by="kill_switch",
            reason=f"Emergency kill switch is engaged ({ks_source}).",
            metrics=metrics,
        )

    if bool(getattr(settings, "read_only_mode", False)):
        return SafetyVerdict(
            allowed=False,
            halted_by="read_only_mode",
            reason="Read-only mode (Mode Intip) is active; autonomous decision is disabled.",
            metrics=metrics,
        )

    if not policy.auto_approve_eligible:
        return SafetyVerdict(
            allowed=False,
            halted_by="policy_gate",
            reason=f"Plan risk policy decision is '{policy.decision}' (risk={policy.risk_level}).",
            metrics=metrics,
        )

    if not bool(getattr(settings, "autonomous_mode", False)):
        return SafetyVerdict(
            allowed=False,
            halted_by="autonomous_mode_disabled",
            reason="Plan is low-risk, but AUTONOMOUS_MODE is disabled (waiting for Owner decision).",
            metrics=metrics,
        )

    if spend["daily_cost_usd"] >= daily_budget:
        return SafetyVerdict(
            allowed=False,
            halted_by="daily_cost_circuit_breaker",
            reason=(
                f"Daily cost circuit breaker tripped: ${spend['daily_cost_usd']:.4f} "
                f">= budget ${daily_budget:.2f}."
            ),
            metrics=metrics,
        )

    if spend["task_tokens"] >= max_task_tokens:
        return SafetyVerdict(
            allowed=False,
            halted_by="task_token_circuit_breaker",
            reason=(
                f"Task token circuit breaker tripped: {spend['task_tokens']} tokens "
                f">= limit {max_task_tokens}."
            ),
            metrics=metrics,
        )

    if loops["total_cycles"] >= max_loops:
        return SafetyVerdict(
            allowed=False,
            halted_by="loop_detector",
            reason=(
                f"Loop detected: task reached {loops['total_cycles']} autonomous cycles "
                f"(limit {max_loops})."
            ),
            metrics=metrics,
        )

    return SafetyVerdict(
        allowed=True,
        halted_by=None,
        reason="Plan safety checks passed (low risk, autonomous mode active, within budget).",
        metrics=metrics,
    )
