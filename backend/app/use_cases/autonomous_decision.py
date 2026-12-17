from __future__ import annotations

"""
Autonomous Decision Service (Level 5 — Early Policy Routing on `plan_ready`).

When a task finishes planning (`plan_ready`), evaluates plan-level risk
(`evaluate_plan_risk`) and safety guardrails (`evaluate_plan_safety`).
- Low-risk + `autonomous_mode=True` + all safety guards pass:
  Automatically selects the recommended option, transitions the task to
  `approved`, and triggers `PatchGeneratorUseCase` without waiting for `/decide`.
- Medium/high-risk or any guardrail halt:
  Leaves the task in `plan_ready` for Human Owner approval.
"""

from datetime import datetime, timezone
import logging
from typing import Optional

from app.config import Settings
from app.domain.patch import PatchSet
from app.domain.plan import StandardPlan
from app.domain.project import ProjectAutonomyLevel, ProjectRecord
from app.domain.task import ExecutionMode, TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.policy_gate import evaluate_plan_risk, resolve_plan_option
from app.infrastructure.ai.safety_guard import evaluate_plan_safety
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.events.event_bus import task_event_bus
from app.use_cases.patch_generator import PatchGeneratorUseCase

logger = logging.getLogger(__name__)


class AutonomousDecisionService:
    """Routes low-risk `plan_ready` tasks directly to `approved` + patch generation."""

    def __init__(self, patch_generator: Optional[PatchGeneratorUseCase] = None) -> None:
        self._patch_generator = patch_generator or PatchGeneratorUseCase()

    async def maybe_auto_decide(
        self,
        *,
        task: TaskRecord,
        plan: StandardPlan,
        db: SupabaseClient,
        settings: Settings,
        language: str = "id",
        model_name: Optional[str] = None,
    ) -> tuple[TaskRecord, Optional[PatchSet]]:
        """Evaluate plan risk & safety; auto-approve and generate patch if eligible."""
        if task.status != TaskStatus.PLAN_READY:
            return task, None

        project = None
        if getattr(task, "project_id", None):
            project = db.get_project(task.project_id)
        if not isinstance(project, ProjectRecord) and getattr(task, "repo_full_name", None):
            project = db.get_project_by_repo(task.repo_full_name)

        is_project_read_only = (
            isinstance(project, ProjectRecord)
            and project.autonomy_level == ProjectAutonomyLevel.ANALYSIS_ONLY
        )
        if (
            getattr(task, "execution_mode", ExecutionMode.PLAN_THEN_PATCH) == ExecutionMode.ANALYSIS_ONLY
            or is_project_read_only
        ):
            reason_code = "project_analysis_only" if is_project_read_only else "analysis_only_mode"
            logger.info(
                "AutonomousDecisionService: Task id=%s halted (%s); skipping autonomous patch/PR.",
                task.id,
                reason_code,
            )
            try:
                db.append_log(
                    TaskLogEntry(
                        task_id=task.id,
                        step_number=101,
                        tool_name="autonomous_decision",
                        tool_input={"allowed": False, "halted_by": reason_code},
                        tool_output=f"Autonomous Decision halted ({reason_code}): read-only advisory policy active.",
                        created_at=datetime.now(timezone.utc),
                    )
                )
            except Exception as err:
                logger.warning("AutonomousDecisionService: Failed to append analysis_only log: %s", err)
            return task, None

        option = resolve_plan_option(plan)
        option_id = option.id.upper().strip()
        policy = evaluate_plan_risk(plan, selected_option=option_id)
        safety = evaluate_plan_safety(db=db, task=task, policy=policy, settings=settings)

        self._append_gate_log(db, task.id, option_id, policy.decision, policy.risk_level, safety)

        if not safety.allowed:
            logger.info(
                "AutonomousDecisionService: Task id=%s stays in plan_ready (%s: %s)",
                task.id,
                safety.halted_by,
                safety.reason,
            )
            return task, None

        plan.selected_option = option_id
        db.save_plan(plan)
        approved_task = db.update_task_status(task.id, TaskStatus.APPROVED) or task

        try:
            await task_event_bus.publish(task.id, "status", {"status": TaskStatus.APPROVED.value})
            await task_event_bus.publish(
                task.id,
                "autonomous_decision",
                {
                    "selected_option": option_id,
                    "policy": policy.to_dict(),
                    "safety": safety.to_dict(),
                },
            )
        except Exception as err:
            logger.warning("AutonomousDecisionService: SSE publish failed (non-blocking): %s", err)

        logger.info(
            "AutonomousDecisionService: Auto-approved Option %s for low-risk task id=%s; triggering PatchGeneratorUseCase.",
            option_id,
            task.id,
        )
        synthesized_task, patch_set = await self._patch_generator.execute(
            task_id=task.id,
            db=db,
            settings=settings,
            language=language,
            model_name=model_name,
        )
        return synthesized_task, patch_set

    @staticmethod
    def _append_gate_log(
        db: SupabaseClient,
        task_id: str,
        option_id: str,
        policy_decision: str,
        risk_level: str,
        safety,
    ) -> None:
        try:
            db.append_log(
                TaskLogEntry(
                    task_id=task_id,
                    step_number=101,
                    tool_name="autonomous_decision",
                    tool_input={
                        "option_id": option_id,
                        "policy_decision": policy_decision,
                        "risk_level": risk_level,
                        "allowed": safety.allowed,
                        "halted_by": safety.halted_by,
                    },
                    tool_output=(
                        f"Autonomous Decision (Option {option_id}): "
                        f"{'AUTO-APPROVED' if safety.allowed else 'HUMAN REVIEW (' + str(safety.halted_by) + ')'} | "
                        f"{safety.reason}"
                    ),
                    created_at=datetime.now(timezone.utc),
                )
            )
        except Exception as err:
            logger.warning("AutonomousDecisionService: Failed to append log: %s", err)


autonomous_decision_service = AutonomousDecisionService()
