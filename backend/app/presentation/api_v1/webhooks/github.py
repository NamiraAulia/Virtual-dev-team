from __future__ import annotations

"""
GitHub Webhook Endpoint.

Ingests new GitHub Issues (action: 'opened') and client requests,
sanitizes the content, creates a Task in Supabase, and queues it
for AI planning (Plan-First workflow).
"""

import asyncio
from datetime import datetime, timezone
import hashlib
import hmac
import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.domain.episodic_memory import EpisodicMemoryCreate
from app.domain.project import ProjectAutonomyLevel, ProjectRecord
from app.domain.task import TaskCreate, TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.safety_guard import evaluate_self_healing_safety
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.github.adapter import GitHubAdapter
from app.infrastructure.queue.task_queue import PRIORITY_HIGH, PRIORITY_NORMAL, task_queue
from app.infrastructure.security.sanitizer import DataSanitizer
from app.use_cases.episodic_memory_recorder import record_ci_failure_memory
from app.use_cases.patch_generator import PatchGeneratorUseCase

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])
_ci_patch_use_case = PatchGeneratorUseCase()
_background_tasks: set[asyncio.Task[Any]] = set()


def get_db(settings: Settings = Depends(get_settings)) -> SupabaseClient:
    return SupabaseClient(url=settings.supabase_url, key=settings.supabase_service_role_key)


class GitHubWebhookResponse(BaseModel):
    status: str
    message: str
    task_id: Optional[str] = None


async def verify_github_signature(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> bool:
    """Verify GitHub webhook HMAC-SHA256 signature if secret is configured."""
    secret = getattr(settings, "github_webhook_secret", None)
    if not secret:
        return True

    signature = request.headers.get("x-hub-signature-256")
    if not signature:
        logger.warning("GitHub webhook missing 'x-hub-signature-256' header.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: Missing GitHub webhook signature",
        )

    body = await request.body()
    computed = "sha256=" + hmac.new(
        key=secret.encode("utf-8"),
        msg=body,
        digestmod=hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(computed, signature):
        logger.warning("GitHub webhook signature mismatch.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: Invalid GitHub webhook signature",
        )

    return True


def _find_task_by_pr(
    db: SupabaseClient,
    repo_full_name: str,
    pr_numbers: list[int],
) -> Optional[TaskRecord]:
    """Find an existing task matching repo and any of the given PR numbers."""
    if not pr_numbers:
        return None
    pr_set = set(pr_numbers)
    for t in db.list_tasks():
        if t.repo_full_name == repo_full_name and t.pr_number in pr_set:
            return t
    return None


def _schedule_self_healing_patch(
    task_id: str,
    db: SupabaseClient,
    settings: Settings,
) -> None:
    """Trigger PatchGeneratorUseCase asynchronously for an existing PR task."""
    async def _runner() -> None:
        try:
            await _ci_patch_use_case.execute(
                task_id=task_id,
                db=db,
                settings=settings,
                language="id",
            )
        except Exception as err:
            logger.error("CI Self-Healing failed for task id=%s: %s", task_id, err)

    bg_task = asyncio.create_task(_runner())
    _background_tasks.add(bg_task)
    bg_task.add_done_callback(_background_tasks.discard)


async def _handle_check_run_success(
    payload: dict[str, Any],
    check_run: dict[str, Any],
    db: SupabaseClient,
    settings: Settings,
) -> GitHubWebhookResponse:
    """Auto-merge eligible `ai-auto/*` PRs when GitHub CI check_run passes."""
    repo_full_name = payload.get("repository", {}).get("full_name", settings.target_repo)
    check_name = DataSanitizer.sanitize_text(check_run.get("name", "CI Check"))
    pr_entries = [pr for pr in (check_run.get("pull_requests") or []) if isinstance(pr, dict) and pr.get("number") is not None]
    pr_numbers = [int(pr["number"]) for pr in pr_entries]

    if not pr_numbers:
        return GitHubWebhookResponse(
            status="ignored",
            message=f"check_run '{check_name}' succeeded with no associated pull_requests.",
        )

    existing = _find_task_by_pr(db, repo_full_name, pr_numbers)
    if not existing or existing.status != TaskStatus.PR_CREATED:
        return GitHubWebhookResponse(
            status="ignored",
            message="No active PR_CREATED task matched for auto-merge.",
            task_id=existing.id if existing else None,
        )

    if not bool(getattr(settings, "autonomous_mode", False)) or not bool(getattr(settings, "autonomous_auto_merge", False)):
        return GitHubWebhookResponse(
            status="ignored",
            message="Auto-merge is disabled (requires autonomous_mode=true and autonomous_auto_merge=true).",
            task_id=existing.id,
        )

    if bool(getattr(settings, "read_only_mode", False)):
        return GitHubWebhookResponse(
            status="halted_by_safety_guard",
            message="Read-only mode (Mode Intip) is active; auto-merge is disabled.",
            task_id=existing.id,
        )

    head_branch = (
        (check_run.get("check_suite") or {}).get("head_branch")
        or (pr_entries[0].get("head") or {}).get("ref")
        or ""
    )
    if head_branch and not head_branch.startswith("ai-auto/"):
        return GitHubWebhookResponse(
            status="ignored",
            message=f"Branch '{head_branch}' is not 'ai-auto/*'; skipping auto-merge.",
            task_id=existing.id,
        )

    vb = dict(existing.verification_breakdown) if existing.verification_breakdown else {}
    policy_decision = vb.get("policy_decision") or {}
    if policy_decision.get("decision") != "auto_approve":
        return GitHubWebhookResponse(
            status="ignored",
            message=f"PolicyDecision is '{policy_decision.get('decision')}'; auto-merge requires 'auto_approve'.",
            task_id=existing.id,
        )

    stored_safety = vb.get("safety_verdict") or {}
    if stored_safety and stored_safety.get("allowed") is False:
        return GitHubWebhookResponse(
            status="halted_by_safety_guard",
            message=f"Stored SafetyVerdict disallowed auto-merge ({stored_safety.get('halted_by')}).",
            task_id=existing.id,
        )

    safety = evaluate_self_healing_safety(db, existing.id, settings)
    step_num = len(db.get_logs_by_task(existing.id)) + 1
    if not safety.allowed:
        db.append_log(
            TaskLogEntry(
                task_id=existing.id,
                step_number=step_num,
                tool_name="autonomous_safety_halt",
                tool_input={"halted_by": safety.halted_by, "source": "check_run_success"},
                tool_output=safety.reason,
                created_at=datetime.now(timezone.utc),
            )
        )
        return GitHubWebhookResponse(
            status="halted_by_safety_guard",
            message=safety.reason,
            task_id=existing.id,
        )

    # Per-project autonomy ceiling: stop at Draft PR unless project explicitly opts into AUTO_MERGE
    project = None
    if getattr(existing, "project_id", None):
        project = db.get_project(existing.project_id)
    if not isinstance(project, ProjectRecord) and repo_full_name:
        project = db.get_project_by_repo(repo_full_name)
    if isinstance(project, ProjectRecord) and project.autonomy_level != ProjectAutonomyLevel.AUTO_MERGE:
        db.append_log(
            TaskLogEntry(
                task_id=existing.id,
                step_number=step_num,
                tool_name="project_policy_halt",
                tool_input={
                    "project_id": project.id,
                    "autonomy_level": project.autonomy_level.value,
                    "source": "check_run_success",
                },
                tool_output=(
                    f"Auto-merge halted by project policy '{project.autonomy_level.value}' "
                    f"for '{project.name}'. PR remains open for manual owner merge."
                ),
                created_at=datetime.now(timezone.utc),
            )
        )
        return GitHubWebhookResponse(
            status="halted_by_project_policy",
            message=(
                f"Project '{project.name}' is set to '{project.autonomy_level.value}' "
                f"(stop at Draft PR); auto-merge skipped."
            ),
            task_id=existing.id,
        )

    pr_number = existing.pr_number or pr_numbers[0]
    adapter = GitHubAdapter(
        repo_full_name=repo_full_name,
        token=settings.github_personal_access_token,
        read_only_mode=settings.read_only_mode,
    )
    try:
        merge_res = adapter.merge_pull_request(pr_number=pr_number, merge_method="squash")
    except Exception as exc:
        logger.warning("GitHub auto-merge failed for task id=%s PR #%s: %s", existing.id, pr_number, exc)
        return GitHubWebhookResponse(
            status="merge_failed",
            message=f"Auto-merge failed for PR #{pr_number}: {exc}",
            task_id=existing.id,
        )

    if not merge_res.get("merged"):
        return GitHubWebhookResponse(
            status="merge_failed",
            message=merge_res.get("message") or f"GitHub did not merge PR #{pr_number}.",
            task_id=existing.id,
        )

    vb["auto_merge"] = {
        "merged_sha": merge_res.get("sha", ""),
        "branch": merge_res.get("branch", head_branch),
        "check_name": check_name,
        "pr_number": pr_number,
        "merged_at": datetime.now(timezone.utc).isoformat(),
    }
    db.update_task_status(
        existing.id,
        TaskStatus.MERGED_DEPLOYING,
        verification_breakdown=vb,
    )
    db.append_log(
        TaskLogEntry(
            task_id=existing.id,
            step_number=step_num,
            tool_name="github_auto_merge",
            tool_input={"pr_number": pr_number, "check_name": check_name, "merged_sha": merge_res.get("sha", "")},
            tool_output=f"Auto-merged PR #{pr_number} (sha={merge_res.get('sha', '')}); status -> merged_deploying.",
            created_at=datetime.now(timezone.utc),
        )
    )
    return GitHubWebhookResponse(
        status="auto_merged",
        message=f"PR #{pr_number} auto-merged (sha={merge_res.get('sha', '')}); monitoring post-deploy.",
        task_id=existing.id,
    )


async def _handle_check_run(
    payload: dict[str, Any],
    db: SupabaseClient,
    settings: Settings,
) -> GitHubWebhookResponse:
    """Handle GitHub Actions check_run completion (success -> auto-merge, failure -> self-healing)."""
    action = payload.get("action", "")
    check_run = payload.get("check_run", {})
    conclusion = (check_run.get("conclusion") or "").lower()

    if action == "completed" and conclusion == "success":
        return await _handle_check_run_success(payload, check_run, db, settings)

    if action != "completed" or conclusion not in ("failure", "timed_out", "action_required"):
        return GitHubWebhookResponse(
            status="ignored",
            message=f"check_run action='{action}' conclusion='{conclusion}' ignored.",
        )

    repo_full_name = payload.get("repository", {}).get("full_name", settings.target_repo)
    check_name = DataSanitizer.sanitize_text(check_run.get("name", "CI Check"))
    output = check_run.get("output") or {}
    failure_title = DataSanitizer.sanitize_text(output.get("title") or f"{check_name} failed")
    failure_summary = DataSanitizer.sanitize_text(
        (output.get("summary") or output.get("text") or "No failure output provided.")[:1200]
    )
    html_url = check_run.get("html_url", "")
    pr_numbers = [
        int(pr["number"])
        for pr in (check_run.get("pull_requests") or [])
        if isinstance(pr, dict) and pr.get("number") is not None
    ]

    ci_log_text = (
        f"CI Check '{check_name}' concluded with '{conclusion}'. "
        f"Title: {failure_title}. Summary: {failure_summary}"
    )

    existing = _find_task_by_pr(db, repo_full_name, pr_numbers)
    if existing:
        safety = evaluate_self_healing_safety(db, existing.id, settings)
        step_num = len(db.get_logs_by_task(existing.id)) + 1
        db.append_log(
            TaskLogEntry(
                task_id=existing.id,
                step_number=step_num,
                tool_name="github_ci_failure",
                tool_input={"check_name": check_name, "conclusion": conclusion, "pr_numbers": pr_numbers},
                tool_output=ci_log_text[:500],
                created_at=datetime.now(timezone.utc),
            )
        )
        record_ci_failure_memory(
            db,
            existing,
            check_name=check_name,
            failure_title=failure_title,
            failure_summary=failure_summary,
        )
        if not safety.allowed:
            db.append_log(
                TaskLogEntry(
                    task_id=existing.id,
                    step_number=step_num + 1,
                    tool_name="autonomous_safety_halt",
                    tool_input={"halted_by": safety.halted_by, "source": "check_run"},
                    tool_output=safety.reason,
                    created_at=datetime.now(timezone.utc),
                )
            )
            return GitHubWebhookResponse(
                status="halted_by_safety_guard",
                message=safety.reason,
                task_id=existing.id,
            )
        if db.get_plan(existing.id):
            db.update_task_status(existing.id, TaskStatus.APPROVED)
            _schedule_self_healing_patch(existing.id, db, settings)
            return GitHubWebhookResponse(
                status="self_healing_triggered",
                message=f"CI failure on '{check_name}' triggered self-healing patch for task {existing.id}",
                task_id=existing.id,
            )

        await task_queue.enqueue(existing.id, priority=PRIORITY_HIGH)
        return GitHubWebhookResponse(
            status="self_healing_queued",
            message=f"CI failure logged and task {existing.id} queued for re-planning",
            task_id=existing.id,
        )

    title = DataSanitizer.sanitize_text(f"[CI Self-Heal] {check_name}: {failure_title}")[:200]
    description = DataSanitizer.sanitize_text(
        f"**GitHub CI Failure**: {check_name} (`{conclusion}`)\n"
        f"**Pull Requests**: {pr_numbers or 'N/A'}\n"
        f"**Check URL**: {html_url}\n\n"
        f"### Failure Output:\n{failure_summary}"
    )
    created = db.create_task(
        TaskCreate(title=title, description=description, repo_full_name=repo_full_name)
    )
    db.append_log(
        TaskLogEntry(
            task_id=created.id,
            step_number=1,
            tool_name="github_ci_failure",
            tool_input={"check_name": check_name, "conclusion": conclusion, "pr_numbers": pr_numbers},
            tool_output=ci_log_text[:500],
            created_at=datetime.now(timezone.utc),
        )
    )
    await task_queue.enqueue(created.id, priority=PRIORITY_HIGH)
    return GitHubWebhookResponse(
        status="created",
        message="CI failure task created and queued for self-healing planning",
        task_id=created.id,
    )


async def _handle_pull_request_review(
    payload: dict[str, Any],
    db: SupabaseClient,
    settings: Settings,
) -> GitHubWebhookResponse:
    """Handle pull_request_review (changes_requested) for self-healing & Episodic Memory."""
    action = payload.get("action", "")
    review = payload.get("review", {})
    state = (review.get("state") or "").lower()

    if action != "submitted" or state != "changes_requested":
        return GitHubWebhookResponse(
            status="ignored",
            message=f"pull_request_review action='{action}' state='{state}' ignored.",
        )

    repo_full_name = payload.get("repository", {}).get("full_name", settings.target_repo)
    pr = payload.get("pull_request", {})
    pr_number = pr.get("number")
    pr_numbers = [int(pr_number)] if pr_number is not None else []
    reviewer = DataSanitizer.sanitize_text(review.get("user", {}).get("login", "reviewer"))
    review_body = DataSanitizer.sanitize_text(review.get("body") or "Changes requested on PR.")

    existing = _find_task_by_pr(db, repo_full_name, pr_numbers)
    db.save_episodic_memory(
        EpisodicMemoryCreate(
            repo_full_name=repo_full_name,
            source="pr_review",
            task_id=existing.id if existing else None,
            lesson=review_body[:1000],
            tags=["pr_review", f"pr_{pr_number}" if pr_number else "pr"],
        )
    )

    if existing:
        safety = evaluate_self_healing_safety(db, existing.id, settings)
        step_num = len(db.get_logs_by_task(existing.id)) + 1
        db.append_log(
            TaskLogEntry(
                task_id=existing.id,
                step_number=step_num,
                tool_name="github_pr_review",
                tool_input={"pr_number": pr_number, "reviewer": reviewer, "state": state},
                tool_output=f"PR #{pr_number} review by {reviewer}: {review_body}"[:500],
                created_at=datetime.now(timezone.utc),
            )
        )
        if not safety.allowed:
            db.append_log(
                TaskLogEntry(
                    task_id=existing.id,
                    step_number=step_num + 1,
                    tool_name="autonomous_safety_halt",
                    tool_input={"halted_by": safety.halted_by, "source": "pull_request_review"},
                    tool_output=safety.reason,
                    created_at=datetime.now(timezone.utc),
                )
            )
            return GitHubWebhookResponse(
                status="halted_by_safety_guard",
                message=safety.reason,
                task_id=existing.id,
            )
        if db.get_plan(existing.id):
            db.update_task_status(existing.id, TaskStatus.APPROVED)
            _schedule_self_healing_patch(existing.id, db, settings)
            return GitHubWebhookResponse(
                status="self_healing_triggered",
                message=f"PR #{pr_number} review triggered self-healing patch for task {existing.id}",
                task_id=existing.id,
            )
        await task_queue.enqueue(existing.id, priority=PRIORITY_HIGH)
        return GitHubWebhookResponse(
            status="self_healing_queued",
            message=f"PR #{pr_number} review logged and task {existing.id} queued",
            task_id=existing.id,
        )

    pr_title = DataSanitizer.sanitize_text(pr.get("title") or f"PR #{pr_number}")
    created = db.create_task(
        TaskCreate(
            title=f"[PR Review] {pr_title}"[:200],
            description=DataSanitizer.sanitize_text(
                f"**PR #{pr_number} Changes Requested** by `{reviewer}`\n\n{review_body}"
            ),
            repo_full_name=repo_full_name,
        )
    )
    await task_queue.enqueue(created.id, priority=PRIORITY_HIGH)
    return GitHubWebhookResponse(
        status="created",
        message="PR review task created and queued",
        task_id=created.id,
    )


@router.post("/github", response_model=GitHubWebhookResponse, status_code=201)
async def handle_github_webhook(
    request: Request,
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _verified: bool = Depends(verify_github_signature),
    x_github_event: Optional[str] = Header(None, alias="X-GitHub-Event"),
) -> GitHubWebhookResponse:
    """
    Handle GitHub webhook events:
    - issues (opened): create task and queue for Plan-First planning
    - check_run (completed + failure): trigger closed-loop CI self-healing
    - pull_request_review (submitted + changes_requested): store Episodic Memory & self-heal
    """
    try:
        payload: dict[str, Any] = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    event = x_github_event or payload.get("event") or "issues"
    action = payload.get("action", "")

    if event == "check_run":
        return await _handle_check_run(payload, db, settings)
    if event == "pull_request_review":
        return await _handle_pull_request_review(payload, db, settings)

    if event != "issues" or action != "opened":
        return GitHubWebhookResponse(
            status="ignored",
            message=f"Event '{event}' with action '{action}' is ignored.",
        )

    issue = payload.get("issue", {})
    raw_title = issue.get("title", "GitHub Issue Alert")
    raw_body = issue.get("body", "") or "No description provided."
    repo_info = payload.get("repository", {})
    repo_full_name = repo_info.get("full_name", settings.target_repo)

    # Sanitize content
    title = DataSanitizer.sanitize_text(raw_title)
    description = DataSanitizer.sanitize_text(
        f"**GitHub Issue #{issue.get('number', '')}**: {raw_title}\n"
        f"**Author**: {issue.get('user', {}).get('login', 'unknown')}\n\n"
        f"### Description:\n{raw_body}\n\n"
        f"**Issue URL**: {issue.get('html_url', '')}"
    )

    # Deduplication check
    existing_tasks = db.list_tasks()
    for t in existing_tasks:
        if t.title == title and t.status in [TaskStatus.PENDING, TaskStatus.EXPLORING, TaskStatus.PLAN_READY]:
            logger.info("GitHub Issue Deduplication: Task id=%s already exists.", t.id)
            return GitHubWebhookResponse(
                status="skipped",
                message=f"Task already active for this issue (id={t.id})",
                task_id=t.id,
            )

    task_create = TaskCreate(
        title=title[:200],
        description=description,
        repo_full_name=repo_full_name,
    )
    created_task = db.create_task(task_create)
    logger.info("GitHub Issue Ingested: Created task id=%s for repo '%s'", created_task.id, repo_full_name)

    # Enqueue task for background planning (Priority 2 - Normal)
    await task_queue.enqueue(created_task.id, priority=PRIORITY_NORMAL)

    return GitHubWebhookResponse(
        status="created",
        message="GitHub Issue task created and enqueued for planning",
        task_id=created_task.id,
    )

