"""
Autonomous Draft PR Execution & Notification Helpers.

Handles branch creation, commit, Draft PR opening, and non-blocking
patch-ready Discord notifications once all Lab 1-3 gates pass.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from app.domain.patch import PatchSet
from app.domain.task import TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.qa_reviewer import QAReviewReport
from app.infrastructure.ai.safety_guard import SafetyVerdict

if TYPE_CHECKING:
    from app.use_cases.ports import (
        EventPublisherPort,
        NotifierPort,
        RepoHostPort,
        TaskRepositoryPort,
    )

logger = logging.getLogger(__name__)


async def notify_patch_ready(
    task: TaskRecord,
    patch_set: PatchSet,
    qa_report: QAReviewReport,
    notifier_svc: NotifierPort,
) -> None:
    """Send non-blocking Discord notification when a patch set is ready for review."""
    try:
        await notifier_svc.send_patch_ready_alert(
            task_id=task.id,
            title=task.title,
            repo_full_name=task.repo_full_name,
            patch_count=len(patch_set.actions),
            qa_verdict=qa_report.verdict,
            qa_score=qa_report.qa_score,
            confidence_score=patch_set.confidence_score,
        )
    except Exception as notify_err:
        logger.warning("Use Case: Discord patch_ready notification failed (non-blocking): %s", notify_err)


async def execute_autonomous_pr(
    db: TaskRepositoryPort,
    task: TaskRecord,
    patch_set: PatchSet,
    github_adapter: RepoHostPort,
    safety: SafetyVerdict,
    event_bus: EventPublisherPort,
) -> TaskRecord | None:
    """Autonomously create an `ai-auto/*` branch and open a Draft PR when all Lab 1-3 gates pass."""
    try:
        base_branch = "main"
        if getattr(task, "project_id", None):
            proj = db.get_project(task.project_id)
            if proj and getattr(proj, "default_branch", None):
                base_branch = proj.default_branch

        branch_name = f"ai-auto/{task.id[:8]}"
        github_adapter.create_branch(branch_name, base=base_branch)
        github_adapter.commit_changes(
            branch=branch_name,
            patches=patch_set.actions,
            commit_message=f"fix(auto): {task.title[:60]}",
        )
        pr_body = (
            f"## Virtual Dev Team — Autonomous Draft PR (Level 5)\n\n"
            f"**Task ID:** `{task.id}`\n"
            f"**Summary:** {patch_set.summary or task.description[:300]}\n"
            f"**Confidence:** `{patch_set.confidence_score}%` | **Risk Policy:** `auto_approve (low)`\n"
            f"**Patch Fingerprint:** `{safety.patch_fingerprint}`\n"
            f"**Approved by:** `autonomous-policy-gate (risk-policy/v1)`\n\n"
            f"---\n*Opened automatically as a Draft PR after passing Sandbox Tests, QA Gatekeeper, Risk Policy, and Safety Circuit Breakers.*"
        )
        pr_url = github_adapter.create_pull_request(
            branch=branch_name,
            title=f"[AI Auto-Draft] {task.title[:75]}",
            body=pr_body,
            base=base_branch,
            draft=True,
        )
        pr_number = None
        try:
            pr_number = int(pr_url.rstrip("/").split("/")[-1])
        except (ValueError, IndexError):
            pass

        updated = db.update_task_status(
            task.id,
            TaskStatus.PR_CREATED,
            # pyrefly: ignore[unexpected-keyword]
            pr_number=pr_number,
            pr_url=pr_url,
            summary=patch_set.summary,
            # pyrefly: ignore[unexpected-keyword]
            confidence_score=patch_set.confidence_score,
            verification_breakdown=patch_set.verification_details,
        )
        db.append_log(
            TaskLogEntry(
                task_id=task.id,
                step_number=103,
                tool_name="autonomous_pr_created",
                tool_input={
                    "pr_url": pr_url,
                    "pr_number": pr_number,
                    "branch": branch_name,
                    "patch_fingerprint": safety.patch_fingerprint,
                },
                tool_output=f"Autonomous Draft PR opened: {pr_url} (branch={branch_name})",
                created_at=datetime.now(timezone.utc),
            )
        )
        await event_bus.publish(
            task.id,
            "pr_created",
            {
                "status": "pr_created",
                "task_id": task.id,
                "pr_url": pr_url,
                "pr_number": pr_number,
                "autonomous": True,
            },
        )
        return updated
    except Exception as err:
        logger.warning(
            "Autonomous Draft PR execution failed for task %s (falling back to patch_ready): %s",
            task.id,
            err,
        )
        return None
