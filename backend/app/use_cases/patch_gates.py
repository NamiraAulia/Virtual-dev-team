"""
Deterministic Patch Verification & Gatekeeper Helpers.

Encapsulates the post-exploration verification pipeline:
- AST & search-block verification logging
- Sandbox test execution with bounded self-repair loop (Lab 1)
- QA Reviewer Gatekeeper audit (Level 4 Step 2)
- Risk Policy Gate classification (Lab 2)
- Autonomous Safety Guard & circuit breaker (Lab 3)
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Sequence

from app.domain.patch import PatchSet
from app.domain.plan import StandardPlan
from app.domain.task import TaskRecord
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.policy_gate import PolicyDecision, evaluate_patch_risk
from app.infrastructure.ai.qa_reviewer import QAReviewReport, review_patch_against_plan
from app.infrastructure.ai.safety_guard import SafetyVerdict, evaluate_autonomous_safety
from app.infrastructure.ai.sandbox_runner import SandboxTestResult, run_sandbox_tests

if TYPE_CHECKING:
    from app.config import Settings
    from app.use_cases.ports import TaskRepositoryPort

logger = logging.getLogger(__name__)


def record_verification_log(db: TaskRepositoryPort, task_id: str, patch_set: PatchSet) -> None:
    """Persist AST & local verification breakdown into task audit logs."""
    if not patch_set.verification_details:
        return
    try:
        entry = TaskLogEntry(
            task_id=task_id,
            step_number=99,
            tool_name="ast_verification",
            tool_input={"files": patch_set.verification_details.get("checked_files", [])},
            tool_output=(
                f"AST & Search Verification PASSED | Confidence: {patch_set.confidence_score}% "
                f"(Match: {patch_set.verification_details.get('exact_match_score')}%, "
                f"AST: {patch_set.verification_details.get('ast_score')}%, "
                f"Safety: {patch_set.verification_details.get('safety_score')}%)"
            ),
            created_at=datetime.now(timezone.utc),
        )
        db.append_log(entry)
    except Exception as err:
        logger.warning("Failed to append ast_verification log: %s", err)


async def run_sandbox_gate_with_repair(
    db: TaskRepositoryPort,
    task: TaskRecord,
    engine: Any,
    run_kwargs: dict[str, Any],
    patch_set: PatchSet,
    workspace_dir: str,
    test_command: Sequence[str] | None = None,
    sandbox_runner: Callable[..., SandboxTestResult] | None = None,
    max_sandbox_repairs: int = 2,
) -> PatchSet:
    """Execute deterministic sandbox tests on `patch_set` with a bounded self-repair loop."""
    runner = sandbox_runner or run_sandbox_tests
    current_patch = patch_set
    repair_kwargs = dict(run_kwargs)
    max_repairs = max(0, max_sandbox_repairs)

    for attempt in range(max_repairs + 1):
        result = await asyncio.to_thread(
            runner,
            current_patch,
            workspace_dir=workspace_dir,
            test_command=test_command,
        )
        details = dict(current_patch.verification_details) if current_patch.verification_details else {}
        details["sandbox_test"] = result.to_dict()
        details["sandbox_repair_attempts"] = attempt
        current_patch.verification_details = details

        if result.passed:
            try:
                db.append_log(
                    TaskLogEntry(
                        task_id=task.id,
                        step_number=99,
                        tool_name="sandbox_test_gate",
                        tool_input={"attempt": attempt + 1, "command": result.command},
                        tool_output=(
                            f"Sandbox Test Gate PASSED on attempt {attempt + 1} "
                            f"({result.duration_ms:.1f}ms, files={len(result.applied_files)})"
                        ),
                        created_at=datetime.now(timezone.utc),
                    )
                )
            except Exception:
                pass
            return current_patch

        try:
            db.append_log(
                TaskLogEntry(
                    task_id=task.id,
                    step_number=99,
                    tool_name="sandbox_test_failure",
                    tool_input={"attempt": attempt + 1, "stage": result.stage, "exit_code": result.exit_code},
                    tool_output=result.error_summary or "Sandbox test failed.",
                    created_at=datetime.now(timezone.utc),
                )
            )
        except Exception:
            pass

        if attempt >= max_repairs:
            current_conf = current_patch.confidence_score if current_patch.confidence_score is not None else 35.0
            current_patch.confidence_score = min(current_conf, 35.0)
            logger.warning(
                "Use Case: Task id=%s failed sandbox test gate after %d repair(s); capping confidence at %.1f",
                task.id,
                attempt,
                current_patch.confidence_score,
            )
            return current_patch

        existing_ctx = repair_kwargs.get("plan_context") or ""
        repair_feedback = (
            f"=== SANDBOX TEST FAILURE (Attempt {attempt + 1}) ===\n"
            f"Stage: {result.stage} | Exit Code: {result.exit_code}\n"
            f"Error Output:\n{result.error_summary}\n"
            "Fix the root cause so all sandbox tests pass."
        )
        repair_kwargs["plan_context"] = f"{existing_ctx}\n\n{repair_feedback}".strip()
        logger.info(
            "Use Case: Task id=%s triggering sandbox self-repair (%d/%d)...",
            task.id,
            attempt + 1,
            max_repairs,
        )
        current_patch = await asyncio.wait_for(
            engine.run_exploration(task, **repair_kwargs),
            timeout=90.0,
        )

    return current_patch


def apply_qa_gatekeeper(
    db: TaskRepositoryPort,
    task: TaskRecord,
    patch_set: PatchSet,
    plan: StandardPlan | None,
    language: str = "en",
    is_fallback: bool = False,
    workspace_dir: str | None = None,
    last_good_contents: dict[str, str] | None = None,
) -> QAReviewReport:
    """Run QA Reviewer Gatekeeper audit, attach results to verification_details, and log."""
    qa_report = review_patch_against_plan(
        patch_set=patch_set,
        plan=plan,
        task=task,
        language=language,
        is_fallback=is_fallback,
        workspace_dir=workspace_dir,
        last_good_contents=last_good_contents,
    )
    details = dict(patch_set.verification_details) if patch_set.verification_details else {}
    details["qa_review"] = qa_report.to_dict()
    patch_set.verification_details = details

    if not qa_report.passed:
        current_conf = patch_set.confidence_score if patch_set.confidence_score is not None else 40.0
        patch_set.confidence_score = min(current_conf, 40.0)

    try:
        entry = TaskLogEntry(
            task_id=task.id,
            step_number=100,
            tool_name="qa_reviewer_gatekeeper",
            tool_input={
                "verdict": qa_report.verdict,
                "qa_score": qa_report.qa_score,
                "suggested_tests": qa_report.suggested_tests,
            },
            tool_output=(
                f"QA Gatekeeper Verdict: {qa_report.verdict.upper()} ({qa_report.qa_score}%) | "
                f"Findings: {'; '.join(qa_report.findings) or 'None'}"
            ),
            created_at=datetime.now(timezone.utc),
        )
        db.append_log(entry)
    except Exception as err:
        logger.warning("Failed to append qa_reviewer_gatekeeper log: %s", err)

    return qa_report


def apply_risk_policy_gate(
    db: TaskRepositoryPort,
    task: TaskRecord,
    patch_set: PatchSet,
) -> PolicyDecision:
    """Lab 2: deterministic risk classification (auto_approve | human_review | blocked)."""
    decision = evaluate_patch_risk(patch_set)
    details = dict(patch_set.verification_details) if patch_set.verification_details else {}
    details["policy_decision"] = decision.to_dict()
    patch_set.verification_details = details
    try:
        db.append_log(
            TaskLogEntry(
                task_id=task.id,
                step_number=101,
                tool_name="risk_policy_gate",
                tool_input={
                    "decision": decision.decision,
                    "risk_level": decision.risk_level,
                    "rules_triggered": decision.rules_triggered,
                },
                tool_output=(
                    f"Risk Policy: {decision.decision.upper()} (risk={decision.risk_level}) | "
                    f"{'; '.join(decision.reasons)}"
                ),
                created_at=datetime.now(timezone.utc),
            )
        )
    except Exception as err:
        logger.warning("Failed to append risk_policy_gate log: %s", err)
    return decision


def apply_safety_guard(
    db: TaskRepositoryPort,
    task: TaskRecord,
    patch_set: PatchSet,
    policy: PolicyDecision,
    settings: Settings,
) -> SafetyVerdict:
    """Lab 3: evaluate kill switch, token/cost circuit breaker, and loop detector."""
    verdict = evaluate_autonomous_safety(
        db=db,
        task=task,
        patch_set=patch_set,
        policy=policy,
        settings=settings,
    )
    details = dict(patch_set.verification_details) if patch_set.verification_details else {}
    details["safety_verdict"] = verdict.to_dict()
    patch_set.verification_details = details
    try:
        db.append_log(
            TaskLogEntry(
                task_id=task.id,
                step_number=102,
                tool_name="autonomous_safety_gate",
                tool_input={
                    "allowed": verdict.allowed,
                    "halted_by": verdict.halted_by,
                    "patch_fingerprint": verdict.patch_fingerprint,
                },
                tool_output=(
                    f"Safety Guard: {'ALLOWED' if verdict.allowed else 'HALTED (' + str(verdict.halted_by) + ')'} | "
                    f"{verdict.reason}"
                ),
                created_at=datetime.now(timezone.utc),
            )
        )
    except Exception as err:
        logger.warning("Failed to append autonomous_safety_gate log: %s", err)
    return verdict
