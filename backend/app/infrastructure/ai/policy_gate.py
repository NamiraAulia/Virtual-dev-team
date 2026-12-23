from __future__ import annotations

"""
Risk Policy Gate (Level 5 — Lab 2: Autonomous Risk Policy Engine).

Deterministic, LLM-free classifier that decides whether a verified PatchSet is
eligible for autonomous approval or must be escalated to a human owner.

Decisions (ordered by severity):
- "blocked"       : hard stop (security findings / sandbox apply failure). Never auto-approved.
- "human_review"  : high/medium risk. Human owner must decide (existing HITL flow).
- "auto_approve"  : low risk AND every deterministic gate produced positive evidence.

Principle: no evidence == no autonomy. If the sandbox did not run, the patch cannot be
auto-approved. The gate only *classifies*; execution of auto-approval is guarded
separately (kill switch / circuit breaker — Lab 3).
"""

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Optional

from app.domain.patch import PatchSet

if TYPE_CHECKING:
    from app.domain.plan import PlanOption, StandardPlan

POLICY_VERSION = "risk-policy/v1"

# Paths whose modification always requires a human (auth, secrets, infra, schema, deps, CI).
SENSITIVE_PATH_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("auth/security module", re.compile(r"(?i)(^|/)(auth|security|rbac|permissions?)[^/]*(/|\.|$)")),
    ("environment/secret file", re.compile(r"(?i)(^|/)\.env(\.|$)|secrets?")),
    ("app configuration", re.compile(r"(?i)(^|/)(config|settings)\.(py|ts|js|json|ya?ml|toml)$")),
    ("database schema/migration", re.compile(r"(?i)(^|/)(migrations?|supabase)/|\.sql$")),
    ("dependency manifest", re.compile(r"(?i)(^|/)(requirements[^/]*\.txt|package(-lock)?\.json|pyproject\.toml|poetry\.lock)$")),
    ("CI/CD or deployment config", re.compile(r"(?i)(^|/)(\.github/|dockerfile|docker-compose|vercel\.json)")),
    ("payment module", re.compile(r"(?i)(^|/)(payments?|billing)[^/]*(/|\.|$)")),
]

DEFAULT_MAX_FILES = 3
DEFAULT_MAX_CHANGED_LINES = 80
DEFAULT_MIN_CONFIDENCE = 85.0


@dataclass
class PolicyDecision:
    """Structured, auditable output of the Risk Policy Gate."""

    decision: str  # "auto_approve" | "human_review" | "blocked"
    risk_level: str  # "low" | "medium" | "high" | "critical"
    reasons: list[str] = field(default_factory=list)
    rules_triggered: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    policy_version: str = POLICY_VERSION

    @property
    def auto_approve_eligible(self) -> bool:
        return self.decision == "auto_approve"

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "risk_level": self.risk_level,
            "auto_approve_eligible": self.auto_approve_eligible,
            "reasons": self.reasons,
            "rules_triggered": self.rules_triggered,
            "metrics": self.metrics,
            "policy_version": self.policy_version,
        }


def _count_changed_lines(patch_set: PatchSet) -> int:
    total = 0
    for action in patch_set.actions:
        total += max(len(action.search_block.splitlines()), len((action.replace_block or "").splitlines()))
    return total


def _sensitive_hits(file_paths: list[str]) -> list[str]:
    hits: list[str] = []
    for path in file_paths:
        normalized = path.replace("\\", "/")
        for label, pattern in SENSITIVE_PATH_PATTERNS:
            if pattern.search(normalized):
                hits.append(f"{path} ({label})")
                break
    return hits


def evaluate_patch_risk(
    patch_set: PatchSet,
    *,
    max_files: int = DEFAULT_MAX_FILES,
    max_changed_lines: int = DEFAULT_MAX_CHANGED_LINES,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
) -> PolicyDecision:
    """Classify a PatchSet using only deterministic evidence in `verification_details`."""
    details = patch_set.verification_details or {}
    qa = details.get("qa_review") or {}
    sandbox = details.get("sandbox_test")

    file_paths = sorted({a.file_path for a in patch_set.actions})
    changed_lines = _count_changed_lines(patch_set)
    confidence = patch_set.confidence_score
    metrics: dict[str, Any] = {
        "files_changed": len(file_paths),
        "changed_lines": changed_lines,
        "confidence_score": confidence,
        "qa_verdict": qa.get("verdict"),
        "sandbox_passed": sandbox.get("passed") if isinstance(sandbox, dict) else None,
        "sandbox_repair_attempts": details.get("sandbox_repair_attempts"),
    }

    blocked: list[tuple[str, str]] = []
    high: list[tuple[str, str]] = []
    medium: list[tuple[str, str]] = []

    # --- Critical: hard blocks ---
    if qa and qa.get("security_passed") is False:
        blocked.append(("security_finding", "QA security scan found secrets or dangerous code."))
    if isinstance(sandbox, dict) and sandbox.get("stage") == "apply_patch" and not sandbox.get("passed"):
        blocked.append(("sandbox_apply_failed", "Patch could not be applied in the sandbox."))

    # --- High risk: sensitive scope or failed verification ---
    hits = _sensitive_hits(file_paths)
    if hits:
        high.append(("sensitive_path", f"Touches sensitive paths: {', '.join(hits)}."))
    if isinstance(sandbox, dict) and not sandbox.get("passed") and sandbox.get("stage") != "apply_patch":
        sb_status = sandbox.get("status")
        sb_stage = sandbox.get("stage")
        if sb_status == "timeout" or sb_stage == "timeout":
            medium.append(("sandbox_timeout", "Sandbox tests timed out before completion; unverified."))
        elif sb_status == "infra_error" or sb_stage == "skipped":
            medium.append(("sandbox_infra_error", "Sandbox execution skipped due to infrastructure error."))
        else:
            high.append(("sandbox_tests_failed", "Sandbox tests failed after bounded self-repair."))
    if qa and qa.get("passed") is False and qa.get("security_passed") is not False:
        high.append(("qa_changes_requested", "QA Gatekeeper requested changes."))

    # --- Medium risk: missing evidence or large blast radius ---
    if not isinstance(sandbox, dict):
        medium.append(("no_sandbox_evidence", "Sandbox tests did not run; no execution evidence."))
    if not qa:
        medium.append(("no_qa_evidence", "QA Gatekeeper report missing."))
    if len(file_paths) > max_files:
        medium.append(("blast_radius_files", f"{len(file_paths)} files changed (limit {max_files})."))
    if changed_lines > max_changed_lines:
        medium.append(("blast_radius_lines", f"{changed_lines} changed lines (limit {max_changed_lines})."))
    if confidence is None or confidence < min_confidence:
        medium.append(("low_confidence", f"Confidence {confidence} below threshold {min_confidence}."))

    if blocked:
        decision, risk, triggered = "blocked", "critical", blocked + high + medium
    elif high:
        decision, risk, triggered = "human_review", "high", high + medium
    elif medium:
        decision, risk, triggered = "human_review", "medium", medium
    else:
        decision, risk, triggered = "auto_approve", "low", []

    reasons = [msg for _, msg in triggered] or [
        "All deterministic gates passed with evidence (QA, sandbox, confidence, scope)."
    ]
    return PolicyDecision(
        decision=decision,
        risk_level=risk,
        reasons=reasons,
        rules_triggered=[rule for rule, _ in triggered],
        metrics=metrics,
    )


_OPTION_ID_RE = re.compile(r"\b([ABC])\b", re.IGNORECASE)


def extract_option_id(raw: Optional[str]) -> Optional[str]:
    """Extract canonical option ID ('A', 'B', or 'C') from strings like 'Option B' or 'b'."""
    if not raw:
        return None
    match = _OPTION_ID_RE.search(raw.strip())
    return match.group(1).upper() if match else None


def resolve_plan_option(plan: "StandardPlan", preferred_option: Optional[str] = None) -> "PlanOption":
    """Return the matching PlanOption for preferred_option / selected_option / recommendation."""
    target_id = (
        extract_option_id(preferred_option)
        or extract_option_id(getattr(plan, "selected_option", None))
        or extract_option_id(plan.recommendation)
    )
    if target_id:
        for opt in plan.options:
            if opt.id.upper().strip() == target_id:
                return opt
        raise ValueError(f"Opsi plan tidak ditemukan: {target_id!r}")
    if not plan.options:
        raise ValueError("Plan does not contain any options.")
    return plan.options[0]


def evaluate_plan_risk(
    plan: "StandardPlan",
    *,
    selected_option: Optional[str] = None,
    max_files: int = DEFAULT_MAX_FILES,
) -> PolicyDecision:
    """Classify a StandardPlan before patch generation using deterministic scope & risk rules."""
    option = resolve_plan_option(plan, preferred_option=selected_option)
    file_paths = sorted({f.strip() for f in (option.affected_files or []) if f and f.strip()})
    questions = [q for q in (plan.questions_for_owner or []) if q and q.strip()]
    effort = (option.estimated_effort or "").strip()

    metrics: dict[str, Any] = {
        "option_id": option.id.upper().strip(),
        "files_changed": len(file_paths),
        "affected_files": file_paths,
        "questions_count": len(questions),
        "estimated_effort": effort,
    }

    high: list[tuple[str, str]] = []
    medium: list[tuple[str, str]] = []

    hits = _sensitive_hits(file_paths)
    if hits:
        high.append(("sensitive_path", f"Plan touches sensitive paths: {', '.join(hits)}."))

    if not file_paths:
        medium.append(("no_affected_files", "Plan option lists no affected_files; scope cannot be verified."))
    elif len(file_paths) > max_files:
        medium.append(("blast_radius_files", f"{len(file_paths)} affected files in plan (limit {max_files})."))

    if questions:
        medium.append(("owner_questions_pending", f"Plan has {len(questions)} open question(s) for Owner."))

    effort_lower = effort.lower()
    if "high" in effort_lower or "tinggi" in effort_lower:
        medium.append(("high_effort_estimate", f"Plan option effort is '{effort}'."))

    if high:
        decision, risk, triggered = "human_review", "high", high + medium
    elif medium:
        decision, risk, triggered = "human_review", "medium", medium
    else:
        decision, risk, triggered = "auto_approve", "low", []

    reasons = [msg for _, msg in triggered] or [
        f"Plan Option {option.id.upper().strip()} is low-risk ({len(file_paths)} non-sensitive file(s), no open owner questions)."
    ]
    return PolicyDecision(
        decision=decision,
        risk_level=risk,
        reasons=reasons,
        rules_triggered=[rule for rule, _ in triggered],
        metrics=metrics,
    )
