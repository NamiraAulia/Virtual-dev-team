from __future__ import annotations

"""
Task API routes (v1).

REST endpoints for the Command Board frontend to create, list,
approve tasks, and view audit logs.
"""

import asyncio
from datetime import datetime, timezone
import json
import logging
from typing import Optional, List

# pyrefly: ignore [missing-import]
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from app.config import Settings, get_settings
from app.domain.episodic_memory import EpisodicMemoryCreate
from app.domain.patch import PatchAction, PatchRecord
from app.domain.plan import StandardPlan
from app.domain.task import ExecutionMode, TaskCreate, TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.gemini_engine import GeminiEngine
from app.infrastructure.ai.roles import TeamRole
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.events.event_bus import task_event_bus
from app.infrastructure.github.adapter import GitHubAdapter
from app.infrastructure.notifications.notifier import notifier
from app.infrastructure.security.auth import Principal, verify_api_key
from app.infrastructure.security.sanitizer import DataSanitizer
from app.use_cases.autonomous_decision import autonomous_decision_service
from app.use_cases.deliberation import deliberation_engine, MeetingSummary, RoleChatMessage
from app.use_cases.plan_export import render_plan_markdown
from app.use_cases.plan_generator import plan_generator_use_case

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"], dependencies=[Depends(verify_api_key)])


def _resolve_task_discord_webhook(
    db: SupabaseClient,
    task: TaskRecord,
    settings: Settings,
) -> Optional[str]:
    """Resolve project-specific Discord webhook URL, falling back to global settings."""
    try:
        project = None
        if getattr(task, "project_id", None) and hasattr(db, "get_project"):
            project = db.get_project(task.project_id)
        if project is None and getattr(task, "repo_full_name", None) and hasattr(db, "get_project_by_repo"):
            project = db.get_project_by_repo(task.repo_full_name)
        if project and getattr(project, "discord_webhook_url", None):
            return project.discord_webhook_url
    except Exception:
        pass
    return settings.discord_webhook_url


def _record_owner_audit(
    db: SupabaseClient,
    task_id: str,
    action: str,
    principal: Principal,
    detail: Optional[str] = None,
) -> None:
    """Persist WHO performed a human-in-the-loop decision (audit trail for Level 5 autonomy)."""
    from datetime import datetime, timezone

    try:
        db.append_log(
            TaskLogEntry(
                task_id=task_id,
                step_number=200,
                tool_name="owner_audit",
                tool_input={"action": action, "actor": principal.subject, "actor_kind": principal.kind},
                tool_output=f"{action} by {principal.subject} ({principal.kind})" + (f" | {detail}" if detail else ""),
                created_at=datetime.now(timezone.utc),
            )
        )
    except Exception as err:  # audit must never break the main flow
        logger.warning("Failed to append owner_audit log: %s", err)


def get_db(settings: Settings = Depends(get_settings)) -> SupabaseClient:
    """Provide a SupabaseClient instance."""
    return SupabaseClient(url=settings.supabase_url, key=settings.supabase_service_role_key)


def get_github(
    repo_full_name: Optional[str] = None,
    settings: Settings = Depends(get_settings),
) -> GitHubAdapter:
    """Provide a GitHubAdapter instance for a specific repo."""
    repo = repo_full_name or settings.target_repo
    raw_workspace_dir = getattr(settings, "sandbox_workspace_dir", None)
    workspace_dir = raw_workspace_dir if isinstance(raw_workspace_dir, str) else None
    return GitHubAdapter(
        token=settings.github_personal_access_token,
        repo_full_name=repo,
        local_workspace_dir=workspace_dir,
    )


# pyrefly: ignore [missing-import]
from pydantic import BaseModel



class TaskDetailResponse(BaseModel):
    """Task detail with its associated patches."""

    task: TaskRecord
    patches: list[PatchRecord]


class ApproveResponse(BaseModel):
    """Response from the approve endpoint."""

    task: TaskRecord
    pr_url: str


class DecideRequest(BaseModel):
    """Request model for owner decision on a plan."""
    decision: str  # "approve", "revise", "reject"
    selected_option: Optional[str] = None  # "A", "B", "C"
    notes: Optional[str] = None
    auto_generate_patch: bool = False
    async_patch: bool = False
    language: str = "id"
    model: Optional[str] = None


_background_patch_tasks: set[asyncio.Task[Any]] = set()


async def _run_async_patch_generation(
    task_id: str,
    db: SupabaseClient,
    settings: Settings,
    language: str,
    model_name: str | None,
) -> None:
    """Run PatchGeneratorUseCase in the background and publish failure events if needed."""
    try:
        await patch_generator_use_case.execute(
            task_id=task_id,
            db=db,
            settings=settings,
            language=language,
            model_name=model_name,
        )
    except Exception as exc:
        logger.error("API: Background patch generation failed for task id=%s: %s", task_id, exc, exc_info=True)
        try:
            existing_patches = [p for p in db.get_patches_by_task(task_id) if p.status != "rejected"]
            plan = db.get_plan(task_id)
            fallback_status = (
                TaskStatus.NEEDS_REVIEW
                if existing_patches
                else (
                    TaskStatus.APPROVED
                    if (plan and getattr(plan, "selected_option", None))
                    else (TaskStatus.PLAN_READY if plan else TaskStatus.PENDING)
                )
            )
            db.update_task_status(task_id, fallback_status)
            db.append_log(
                TaskLogEntry(
                    task_id=task_id,
                    step_number=98,
                    tool_name="patch_generation_failed",
                    tool_input={"error_type": type(exc).__name__},
                    tool_output=str(exc),
                    created_at=datetime.now(timezone.utc),
                )
            )
            await task_event_bus.publish(task_id, "status_changed", {"status": fallback_status.value})
        except Exception as inner_exc:
            logger.error("API: Failed to persist background failure state for task id=%s: %s", task_id, inner_exc)
        await task_event_bus.publish(task_id, "exploration_failed", {"error": str(exc)})


class PlanExportResponse(BaseModel):
    """Structured Markdown/ADR export payload for a StandardPlan."""

    task_id: str
    filename: str
    markdown: str


@router.get("/{task_id}/plan", response_model=Optional[StandardPlan])
def get_task_plan(
    task_id: str,
    db: SupabaseClient = Depends(get_db),
) -> Optional[StandardPlan]:
    """Retrieve the 7-element Standard Plan for a task."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    return db.get_plan(task_id)


@router.get("/{task_id}/plan/export", response_model=PlanExportResponse)
def export_task_plan(
    task_id: str,
    db: SupabaseClient = Depends(get_db),
) -> PlanExportResponse:
    """Export the task's StandardPlan (including Gap Analysis & Decision Matrix) as Markdown/ADR."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    plan = db.get_plan(task_id)
    if not plan:
        raise HTTPException(status_code=404, detail=f"Plan for task '{task_id}' not found")
    markdown, filename = render_plan_markdown(task, plan)
    return PlanExportResponse(task_id=task_id, filename=filename, markdown=markdown)


@router.post("/{task_id}/plan/generate", response_model=StandardPlan)
async def generate_task_plan(
    task_id: str,
    language: str = "id",
    model: Optional[str] = None,
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _authorized: bool = Depends(verify_api_key),
) -> StandardPlan:
    """Trigger the Plan-First workflow to formulate the 7-element Standard Plan."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    db.update_task_status(task_id, task.status, clear_patch_fields=True)
    _, plan = await plan_generator_use_case.execute(
        task_id=task_id,
        db=db,
        settings=settings,
        language=language,
        model_name=model,
    )
    return plan


@router.post("/{task_id}/decide", response_model=TaskRecord)
async def decide_task_plan(
    task_id: str,
    body: DecideRequest,
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    principal: Principal = Depends(verify_api_key),
) -> TaskRecord:
    """
    Owner decision endpoint:
    - approve: Accept plan with selected_option ('A', 'B', or 'C'), transitions to 'approved'
      (and automatically synthesizes verified patch if `auto_generate_patch=True`).
    - revise: Request revisions with feedback notes, returns to 'exploring'.
    - reject: Reject plan, transitions to 'rejected'.
    """
    from datetime import datetime, timezone

    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    decision = body.decision.lower().strip()
    if decision in ("approve", "reject", "complete_analysis"):
        _record_owner_audit(db, task_id, f"decide:{decision}", principal, body.selected_option)
    if decision == "complete_analysis":
        plan = db.get_plan(task_id)
        if plan and body.selected_option and body.selected_option.upper() in ["A", "B", "C"]:
            plan.selected_option = body.selected_option.upper()
            db.save_plan(plan)
        updated_task = db.update_task_status(task_id, TaskStatus.ANALYSIS_COMPLETED)
        logger.info("API: Task id=%s ANALYSIS_COMPLETED by %s.", task_id, principal.subject)
        return updated_task or task

    if decision == "approve":
        if not body.selected_option or body.selected_option.upper() not in ["A", "B", "C"]:
            raise HTTPException(
                status_code=400,
                detail="Approval requires selecting a valid option ('A', 'B', or 'C').",
            )

        if getattr(task, "execution_mode", ExecutionMode.PLAN_THEN_PATCH) == ExecutionMode.ANALYSIS_ONLY:
            if body.auto_generate_patch:
                raise HTTPException(
                    status_code=400,
                    detail="Task is in 'analysis_only' mode and cannot auto-generate code patches.",
                )
            plan = db.get_plan(task_id)
            if plan:
                plan.selected_option = body.selected_option.upper()
                db.save_plan(plan)
            updated_task = db.update_task_status(task_id, TaskStatus.ANALYSIS_COMPLETED)
            return updated_task or task

        plan = db.get_plan(task_id)
        if plan:
            plan.selected_option = body.selected_option.upper()
            db.save_plan(plan)

        updated_task = db.update_task_status(task_id, TaskStatus.APPROVED)
        logger.info("API: Task id=%s APPROVED with Option %s by %s.", task_id, body.selected_option.upper(), principal.subject)

        if body.auto_generate_patch:
            if body.async_patch:
                logger.info(
                    "API: Scheduling async PatchGeneratorUseCase for approved Option %s on task id=%s",
                    body.selected_option.upper(),
                    task_id,
                )
                bg_task = asyncio.create_task(
                    _run_async_patch_generation(
                        task_id=task_id,
                        db=db,
                        settings=settings,
                        language=body.language,
                        model_name=body.model,
                    )
                )
                _background_patch_tasks.add(bg_task)
                bg_task.add_done_callback(_background_patch_tasks.discard)
                return updated_task or task

            logger.info(
                "API: Auto-triggering PatchGeneratorUseCase for approved Option %s on task id=%s",
                body.selected_option.upper(),
                task_id,
            )
            try:
                synthesized_task, _ = await patch_generator_use_case.execute(
                    task_id=task_id,
                    db=db,
                    settings=settings,
                    language=body.language,
                    model_name=body.model,
                )
                return synthesized_task
            except TaskNotFoundError as e:
                raise HTTPException(status_code=404, detail=str(e))
            except InvalidTaskStatusError as e:
                raise HTTPException(status_code=400, detail=str(e))
            except ExplorationExecutionError as e:
                raise HTTPException(status_code=500, detail=str(e))
            except Exception as e:
                logger.error("API: Unexpected error in decide_task_plan for task id=%s: %s", task_id, e, exc_info=True)
                raise HTTPException(status_code=500, detail=f"Unexpected error: {str(e)}")

        return updated_task or task

    elif decision == "revise":
        log_entry = TaskLogEntry(
            task_id=task_id,
            step_number=100,
            tool_name="owner_feedback",
            tool_input={"decision": "revise", "notes": body.notes, "actor": principal.subject},
            tool_output=f"Owner requested revisions: {body.notes or 'No specific notes'}",
            created_at=datetime.now(timezone.utc),
        )
        db.append_log(log_entry)
        if body.notes and body.notes.strip():
            sanitized_lesson = DataSanitizer.sanitize_text(body.notes.strip())
            db.save_episodic_memory(
                EpisodicMemoryCreate(
                    repo_full_name=task.repo_full_name,
                    source="owner_revision",
                    task_id=task_id,
                    lesson=sanitized_lesson,
                    tags=["revision", "plan_feedback"],
                )
            )
        logger.info("API: Task id=%s REVISED with feedback: %s. Re-running PlanGeneratorUseCase.", task_id, body.notes)
        revised_task, _ = await plan_generator_use_case.execute(
            task_id=task_id,
            db=db,
            settings=settings,
            language=body.language,
            model_name=body.model,
            feedback=body.notes,
        )
        return revised_task

    elif decision == "reject":
        updated_task = db.update_task_status(task_id, TaskStatus.REJECTED, clear_patch_fields=True)
        logger.info("API: Task id=%s REJECTED by Owner.", task_id)
        return updated_task or task

    else:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid decision '{body.decision}'. Must be 'approve', 'revise', 'reject', or 'complete_analysis'.",
        )


class RoleChatRequest(BaseModel):
    role: str = "pm"  # "pm", "developer", "qa"
    message: str
    history: list[dict[str, str]] = []


class MeetingRequest(BaseModel):
    topic: Optional[str] = None


@router.post("/{task_id}/chat", response_model=RoleChatMessage)
async def chat_with_task_role(
    task_id: str,
    body: RoleChatRequest,
    language: str = "id",
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _authorized: bool = Depends(verify_api_key),
) -> RoleChatMessage:
    """Chat directly with a specific virtual team member (PM, Developer, QA)."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    plan = db.get_plan(task_id)
    plan_summary = plan.problem_summary if plan else None
    memories = [m.lesson for m in db.list_episodic_memories(repo_full_name=task.repo_full_name, limit=5)]

    chat_reply = await deliberation_engine.chat_with_role(
        task_id=task_id,
        role=body.role,
        user_message=body.message,
        task_title=task.title,
        task_description=task.description,
        plan_summary=plan_summary,
        api_key=settings.google_generative_ai_api_key,
        language=language,
        history=body.history,
        plan=plan,
        episodic_memories=memories,
    )

    # Log dialogue
    try:
        log_entry = TaskLogEntry(
            task_id=task_id,
            step_number=888,
            tool_name=f"chat_{body.role}",
            tool_input={"message": body.message},
            tool_output=chat_reply.message,
            created_at=datetime.now(timezone.utc),
        )
        db.append_log(log_entry)
    except Exception as log_err:
        logger.warning("Failed to record chat log: %s", log_err)

    webhook_url = _resolve_task_discord_webhook(db, task, settings)
    if webhook_url:
        try:
            role_val = body.role.value if hasattr(body.role, "value") else str(body.role)
            await notifier.send_role_message(
                role="owner",
                task_id=task_id,
                task_title=task.title,
                message=f"*(Kepada {role_val.upper()})* {body.message}",
                subtitle="Chat Tim",
                webhook_url=webhook_url,
            )
            await notifier.send_role_message(
                role=role_val,
                task_id=task_id,
                task_title=task.title,
                message=chat_reply.message,
                subtitle="Balasan Agen",
                webhook_url=webhook_url,
            )
        except Exception as discord_err:
            logger.warning("Failed to mirror role chat to Discord: %s", discord_err)

    return chat_reply


@router.post("/{task_id}/meeting", response_model=MeetingSummary)
async def conduct_task_meeting(
    task_id: str,
    body: Optional[MeetingRequest] = None,
    language: str = "id",
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _authorized: bool = Depends(verify_api_key),
) -> MeetingSummary:
    """
    Run a 3-round interactive brainstorm meeting among PM, Developer, and QA:
    Round 1: PM (Scope & Priority)
    Round 2: Developer (Technical Approach)
    Round 3: QA (Risks & Tests)
    Synthesis: PM Consensus Summary
    """
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    plan = db.get_plan(task_id)
    plan_summary = plan.problem_summary if plan else None
    memories = [m.lesson for m in db.list_episodic_memories(repo_full_name=task.repo_full_name, limit=5)]

    summary = await deliberation_engine.conduct_meeting(
        task_id=task_id,
        task_title=task.title,
        task_description=task.description,
        plan_summary=plan_summary,
        api_key=settings.google_generative_ai_api_key,
        language=language,
        topic=body.topic if body else None,
        plan=plan,
        episodic_memories=memories,
    )

    # Record meeting summary in task audit logs
    try:
        log_entry = TaskLogEntry(
            task_id=task_id,
            step_number=889,
            tool_name="team_meeting_3_rounds",
            tool_input={"task_id": task_id},
            tool_output=f"Consensus: {summary.consensus_summary}",
            created_at=datetime.now(timezone.utc),
        )
        db.append_log(log_entry)
    except Exception as log_err:
        logger.warning("Failed to record meeting log: %s", log_err)

    webhook_url = _resolve_task_discord_webhook(db, task, settings)
    if webhook_url:
        try:
            await notifier.send_meeting_transcript(
                task_id=task_id,
                task_title=task.title,
                topic=summary.topic,
                turns=summary.turns,
                consensus_summary=summary.consensus_summary,
                recommended_action=summary.recommended_action,
                webhook_url=webhook_url,
            )
        except Exception as discord_err:
            logger.warning("Failed to mirror meeting transcript to Discord: %s", discord_err)

    return summary


@router.post("", response_model=TaskRecord, status_code=201)
def create_task(
    body: TaskCreate,
    db: SupabaseClient = Depends(get_db),
) -> TaskRecord:
    """Create a new maintenance task."""
    task = db.create_task(body)
    logger.info("API: Created task id=%s", task.id)
    return task


@router.get("", response_model=list[TaskRecord])
def list_tasks(
    project_id: Optional[str] = None,
    status: Optional[TaskStatus] = None,
    db: SupabaseClient = Depends(get_db),
) -> list[TaskRecord]:
    """List tasks (newest first), optionally filtered by project_id and/or status."""
    return db.list_tasks(project_id=project_id, status=status)


class ProposedDecisionRequest(BaseModel):
    """Optional payload when approving or rejecting a proposed scanner task."""

    reason: Optional[str] = None


@router.post("/{task_id}/approve-proposed", response_model=TaskRecord)
def approve_proposed_task(
    task_id: str,
    db: SupabaseClient = Depends(get_db),
    _: None = Depends(verify_api_key),
) -> TaskRecord:
    """Human-in-the-loop gate: promote a 'proposed' task into 'pending' for execution."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    if task.status != TaskStatus.PROPOSED:
        raise HTTPException(
            status_code=400,
            detail=f"Task must be in 'proposed' status to approve (current: '{task.status.value}').",
        )
    updated = db.update_task_status(task_id, TaskStatus.PENDING, clear_patch_fields=True)
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to update task status")
    return updated


@router.post("/{task_id}/reject-proposed", response_model=TaskRecord)
def reject_proposed_task(
    task_id: str,
    payload: Optional[ProposedDecisionRequest] = None,
    db: SupabaseClient = Depends(get_db),
    _: None = Depends(verify_api_key),
) -> TaskRecord:
    """Human-in-the-loop gate: reject a 'proposed' task and store reason in project EpisodicMemory."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    if task.status != TaskStatus.PROPOSED:
        raise HTTPException(
            status_code=400,
            detail=f"Task must be in 'proposed' status to reject (current: '{task.status.value}').",
        )
    updated = db.update_task_status(task_id, TaskStatus.REJECTED)
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to update task status")

    reason = (payload.reason or "").strip() if payload else ""
    if reason:
        sanitized_reason = DataSanitizer.sanitize_text(reason)
        db.save_episodic_memory(
            EpisodicMemoryCreate(
                repo_full_name=task.repo_full_name,
                project_id=task.project_id,
                source="owner_revision",
                task_id=task.id,
                lesson=f"Rejected proposed task '{task.title}': {sanitized_reason}",
                tags=["proposed_rejected", task.source],
            )
        )
    return updated


@router.get("/{task_id}", response_model=TaskDetailResponse)
def get_task(
    task_id: str,
    db: SupabaseClient = Depends(get_db),
) -> TaskDetailResponse:
    """Get a single task with its patches."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    patches = db.get_patches_by_task(task_id)
    return TaskDetailResponse(task=task, patches=patches)


@router.get("/{task_id}/stream")
async def stream_task_events(
    task_id: str,
    request: Request,
    db: SupabaseClient = Depends(get_db),
) -> StreamingResponse:
    """
    Server-Sent Events (SSE) stream for real-time task logs, status updates, and patches.
    Eliminates the need for frontend HTTP polling.
    """
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    async def event_generator():
        queue = task_event_bus.subscribe(task_id)
        try:
            # Send initial connection event
            init_msg = json.dumps({
                "type": "connected",
                "data": {"task_id": task_id, "status": task.status.value},
            })
            yield f"data: {init_msg}\n\n"

            while True:
                if await request.is_disconnected():
                    break

                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {json.dumps(payload)}\n\n"
                except asyncio.TimeoutError:
                    # Keep-alive heartbeat ping
                    yield ": ping\n\n"
        finally:
            task_event_bus.unsubscribe(task_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


from app.use_cases.patch_generator import (
    PatchGeneratorUseCase,
    TaskNotFoundError,
    InvalidTaskStatusError,
    ExplorationExecutionError,
)

patch_generator_use_case = PatchGeneratorUseCase()


@router.post("/{task_id}/run", response_model=TaskRecord)
async def run_task(
    task_id: str,
    language: str = "en",
    model: Optional[str] = None,
    async_patch: bool = False,
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TaskRecord:
    """
    Sequential Multi-Role Team Pipeline:
    - If status is 'pending': Runs Detective & PM (PlanGeneratorUseCase) -> 'plan_ready'.
    - If status is 'plan_ready': Requires Owner decision via /decide first.
    - If status is 'approved': Runs Coder & QA (PatchGeneratorUseCase) -> 'patch_ready'.
    """
    try:
        task = db.get_task(task_id)
        if not task:
            raise TaskNotFoundError(f"Task '{task_id}' not found")

        if task.status == TaskStatus.PENDING:
            if async_patch:
                async def _run_pending_pipeline() -> None:
                    try:
                        updated_t, plan = await plan_generator_use_case.execute(
                            task_id=task_id,
                            db=db,
                            settings=settings,
                            language=language,
                            model_name=model,
                        )
                        await autonomous_decision_service.maybe_auto_decide(
                            task=updated_t,
                            plan=plan,
                            db=db,
                            settings=settings,
                            language=language,
                            model_name=model,
                        )
                    except Exception as exc:
                        logger.error("API: Background /run (pending) failed for task id=%s: %s", task_id, exc, exc_info=True)
                        try:
                            plan = db.get_plan(task_id)
                            fallback_status = TaskStatus.PLAN_READY if plan else TaskStatus.PENDING
                            db.update_task_status(task_id, fallback_status)
                            db.append_log(
                                TaskLogEntry(
                                    task_id=task_id,
                                    step_number=98,
                                    tool_name="pipeline_failed",
                                    tool_input={"error_type": type(exc).__name__},
                                    tool_output=str(exc),
                                    created_at=datetime.now(timezone.utc),
                                )
                            )
                            await task_event_bus.publish(task_id, "status_changed", {"status": fallback_status.value})
                        except Exception as inner_exc:
                            logger.error("API: Failed to revert pending pipeline state for task id=%s: %s", task_id, inner_exc)
                        await task_event_bus.publish(task_id, "exploration_failed", {"error": str(exc)})

                exploring_task = db.update_task_status(task_id, TaskStatus.EXPLORING) or task
                bg_task = asyncio.create_task(_run_pending_pipeline())
                _background_patch_tasks.add(bg_task)
                bg_task.add_done_callback(_background_patch_tasks.discard)
                return exploring_task

            updated_task, plan = await plan_generator_use_case.execute(
                task_id=task_id,
                db=db,
                settings=settings,
                language=language,
                model_name=model,
            )
            updated_task, _ = await autonomous_decision_service.maybe_auto_decide(
                task=updated_task,
                plan=plan,
                db=db,
                settings=settings,
                language=language,
                model_name=model,
            )
            return updated_task

        if task.status == TaskStatus.PLAN_READY:
            existing_plan = db.get_plan(task_id)
            if existing_plan and getattr(existing_plan, "selected_option", None):
                task = db.update_task_status(task_id, TaskStatus.APPROVED) or task
            else:
                raise InvalidTaskStatusError(
                    "Plan is ready. Please approve an option (A/B/C) via /decide before running Coder & QA."
                )

        if async_patch:
            bg_task = asyncio.create_task(
                _run_async_patch_generation(
                    task_id=task_id,
                    db=db,
                    settings=settings,
                    language=language,
                    model_name=model,
                )
            )
            _background_patch_tasks.add(bg_task)
            bg_task.add_done_callback(_background_patch_tasks.discard)
            return task

        updated_task, _ = await patch_generator_use_case.execute(
            task_id=task_id,
            db=db,
            settings=settings,
            language=language,
            model_name=model,
        )
        return updated_task
    except TaskNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except InvalidTaskStatusError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ExplorationExecutionError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        logger.error("API: Unexpected error in run_task for task id=%s: %s", task_id, e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Unexpected error: {str(e)}")


@router.post("/{task_id}/reset", response_model=TaskRecord)
async def reset_task(
    task_id: str,
    preserve_plan: bool = True,
    db: SupabaseClient = Depends(get_db),
    _authorized: bool = Depends(verify_api_key),
) -> TaskRecord:
    """Reset a stuck or failed task, preserving existing StandardPlan ('plan_ready') by default."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    existing_plan = db.get_plan(task_id) if preserve_plan else None
    target_status = TaskStatus.PLAN_READY if existing_plan is not None else TaskStatus.PENDING
    updated = db.update_task_status(task_id, target_status, clear_patch_fields=True)
    await task_event_bus.publish(task_id, "status_changed", {"status": target_status.value})
    logger.info("API: Task id=%s reset to '%s' (preserve_plan=%s)", task_id, target_status.value, preserve_plan)
    return updated or task


@router.post("/{task_id}/verify", response_model=TaskRecord)
async def verify_task_patches(
    task_id: str,
    language: str = "en",
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _authorized: bool = Depends(verify_api_key),
) -> TaskRecord:
    """Re-run AST, targeted sandbox tests, and QA gates on existing patches without calling an LLM."""
    try:
        updated_task, _ = await patch_generator_use_case.reverify_existing_patches(
            task_id=task_id,
            db=db,
            settings=settings,
            language=language,
        )
        return updated_task
    except TaskNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except InvalidTaskStatusError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("API: Re-verification failed for task id=%s: %s", task_id, e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Unexpected error: {str(e)}")


@router.delete("/{task_id}")
def delete_task(
    task_id: str,
    db: SupabaseClient = Depends(get_db),
    _authorized: bool = Depends(verify_api_key),
) -> dict[str, str]:
    """Delete a task and its associated patches/logs."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    db.delete_task(task_id)
    logger.info("API: Deleted task id=%s", task_id)
    return {"status": "deleted", "task_id": task_id}




@router.get("/{task_id}/patch")
def export_task_patch(
    task_id: str,
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _authorized: bool = Depends(verify_api_key),
) -> Response:
    """Export all patches for a task as a downloadable unified diff (.patch)."""
    from app.use_cases.patch_export import generate_unified_patch

    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    patches = [p for p in db.get_patches_by_task(task_id) if getattr(p, "status", "pending") != "rejected"]
    if not patches:
        raise HTTPException(status_code=400, detail="No active patches available to export for this task")

    github = GitHubAdapter(
        token=settings.github_personal_access_token,
        repo_full_name=task.repo_full_name,
    )
    patch_text = generate_unified_patch(patches, github=github)
    filename = f"task-{task_id[:8]}.patch"
    return Response(
        content=patch_text,
        media_type="text/x-diff; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{task_id}/approve", response_model=ApproveResponse)
async def approve_task(
    task_id: str,
    language: str = "en",
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    principal: Principal = Depends(verify_api_key),
) -> ApproveResponse:
    """Create an 'ai-fix/*' branch, commit synthesized patches, and open a Draft PR."""
    if settings.read_only_mode:
        raise HTTPException(
            status_code=403,
            detail=(
                "Read-only mode (Mode Intip) is active: /approve and GitHub PR creation are disabled. "
                f"Use GET /api/v1/tasks/{task_id}/patch to download the .patch file."
            ),
        )

    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    # Gate PR creation on QA verdict and non-fallback status so placeholder or
    # QA-rejected patches can never be pushed to GitHub.
    if task.status != TaskStatus.PATCH_READY:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot create Draft PR while task status is '{task.status.value}'. "
                "Task must pass verification gates and reach 'patch_ready' first."
            ),
        )

    if (task.summary or "").lstrip().startswith("[Fallback Mode"):
        raise HTTPException(
            status_code=400,
            detail="Cannot create Draft PR from a fallback placeholder patch. Please reset or re-run the task.",
        )

    vb = task.verification_breakdown if isinstance(task.verification_breakdown, dict) else {}
    qa_info = vb.get("qa_review") if isinstance(vb, dict) else None
    if isinstance(qa_info, dict):
        qa_verdict = str(qa_info.get("verdict") or "").lower()
        qa_passed = qa_info.get("passed", True)
        if qa_verdict == "changes_requested" or qa_passed is False:
            findings_list = qa_info.get("findings") or []
            reason_hint = f" Findings: {'; '.join(str(x) for x in findings_list[:2])}" if findings_list else ""
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Cannot create Draft PR: QA Gatekeeper verdict is '{qa_verdict or 'failed'}'."
                    f"{reason_hint}"
                ),
            )

    all_patches = db.get_patches_by_task(task_id)
    patches = [p for p in all_patches if getattr(p, "status", "pending") != "rejected"]
    if not patches:
        raise HTTPException(status_code=400, detail="No active synthesized patches found for this task.")

    for p in patches:
        for ln in (p.replace_block or "").splitlines():
            stripped = ln.strip()
            if (stripped.startswith("# Applied ") or stripped.startswith("// Applied ")) and " for: " in stripped:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot create Draft PR from a synthetic placeholder comment patch.",
                )

    base_branch = "main"
    if task.project_id:
        proj = db.get_project(task.project_id)
        if proj and proj.default_branch:
            base_branch = proj.default_branch

    gh = GitHubAdapter(
        token=settings.github_personal_access_token,
        repo_full_name=task.repo_full_name,
        read_only_mode=settings.read_only_mode,
    )
    token_val = (settings.github_personal_access_token or "").strip()
    is_explicit_test_token = not token_val or token_val.startswith("ghp_dummy") or token_val == "test-gh-token"
    if not is_explicit_test_token and (gh._offline_mode or not gh._repo):
        raise HTTPException(
            status_code=502,
            detail=(
                f"Cannot access GitHub repository '{task.repo_full_name}' to create Draft PR. "
                "Verify the repository name exists and your GITHUB_PERSONAL_ACCESS_TOKEN has repo write access."
            ),
        )
    branch_name = f"ai-fix/{task_id[:8]}"
    gh.create_branch(branch_name, base=base_branch)

    actions = [
        PatchAction(
            file_path=p.file_path,
            search_block=p.search_block,
            replace_block=p.replace_block,
            explanation=p.explanation,
        )
        for p in patches
    ]
    gh.commit_changes(
        branch=branch_name,
        patches=actions,
        commit_message=f"fix: {task.title[:60]}",
    )
    pr_body = (
        f"## Virtual Dev Team — Draft PR\n\n"
        f"**Task ID:** `{task.id}`\n"
        f"**Summary:** {task.summary or task.description[:300]}\n"
        f"**Approved by:** {principal.subject} ({principal.kind})\n\n"
        f"---\n*Generated as a Draft PR for human review before merge.*"
    )
    pr_url = gh.create_pull_request(
        branch=branch_name,
        title=f"[AI Draft] {task.title[:80]}",
        body=pr_body,
        base=base_branch,
        draft=True,
    )

    pr_number: Optional[int] = None
    try:
        pr_number = int(pr_url.rstrip("/").split("/")[-1])
    except (ValueError, IndexError):
        pass

    updated = db.update_task_status(
        task_id,
        TaskStatus.PR_CREATED,
        pr_number=pr_number,
        pr_url=pr_url,
    )
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to update task status after PR creation")

    _record_owner_audit(db, task_id, "approve_pr", principal, pr_url)
    return ApproveResponse(task=updated, pr_url=pr_url)


class RejectRequest(BaseModel):
    """Optional rejection reason."""
    reason: Optional[str] = None


@router.post("/{task_id}/reject", response_model=TaskRecord)
def reject_task(
    task_id: str,
    body: Optional[RejectRequest] = None,
    db: SupabaseClient = Depends(get_db),
    _authorized: bool = Depends(verify_api_key),
) -> TaskRecord:
    """
    Reject the patches proposed for a task.
    Updates task status to 'rejected' and marks associated patches as rejected.
    """
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    patches = db.get_patches_by_task(task_id)
    for p in patches:
        db.update_patch_status(p.id, "rejected")

    updated_task = db.update_task_status(task_id, TaskStatus.REJECTED, clear_patch_fields=True)
    reason_text = body.reason if body and body.reason else "No reason provided"
    db.append_log(
        TaskLogEntry(
            task_id=task_id,
            step_number=999,
            tool_name="owner_rejected",
            tool_input={"reason": reason_text},
            tool_output=f"Rejected: {reason_text}",
            created_at=datetime.now(timezone.utc),
        )
    )
    logger.info("API: Task id=%s was rejected (reason: %s)", task_id, reason_text)
    return updated_task or task



@router.get("/{task_id}/logs", response_model=list[TaskLogEntry])
def get_task_logs(
    task_id: str,
    db: SupabaseClient = Depends(get_db),
) -> list[TaskLogEntry]:
    """Get all audit log entries for a task."""
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    return db.get_logs_by_task(task_id)

