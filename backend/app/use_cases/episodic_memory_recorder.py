from __future__ import annotations

"""
Automated Episodic Memory Recorder (Level 5 Continuous Learning).

Captures sanitized lessons automatically from:
- `ci_failure`: GitHub Actions check_run failures on AI PRs
- `auto_rollback`: PostDeployWatchdog reverts triggered by Sentry regressions
- `prod_verified`: Auto-merged fixes that survive the post-deploy watch window
"""

import logging
from typing import Optional

from app.domain.episodic_memory import EpisodicMemoryCreate, EpisodicMemoryRecord
from app.domain.task import TaskRecord
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.security.sanitizer import DataSanitizer

logger = logging.getLogger(__name__)


def record_episodic_lesson(
    db: SupabaseClient,
    *,
    repo_full_name: str,
    project_id: Optional[str],
    source: str,
    task_id: Optional[str],
    lesson: str,
    tags: Optional[list[str]] = None,
) -> Optional[EpisodicMemoryRecord]:
    """Sanitize and persist an episodic memory entry without interrupting callers."""
    clean_lesson = DataSanitizer.sanitize_text(lesson or "").strip()
    if len(clean_lesson) < 3:
        clean_lesson = f"Automated {source} event recorded."
    if len(clean_lesson) > 1000:
        clean_lesson = clean_lesson[:997].rstrip() + "..."

    clean_tags = [
        DataSanitizer.sanitize_text(str(t)).strip()
        for t in (tags or [])
        if str(t).strip()
    ][:10]

    try:
        return db.save_episodic_memory(
            EpisodicMemoryCreate(
                repo_full_name=repo_full_name or "*",
                project_id=project_id,
                source=source,
                task_id=task_id,
                lesson=clean_lesson,
                tags=clean_tags,
            )
        )
    except Exception as err:
        logger.warning(
            "EpisodicMemoryRecorder failed to save source=%s task_id=%s: %s",
            source,
            task_id,
            err,
        )
        return None


def record_ci_failure_memory(
    db: SupabaseClient,
    task: TaskRecord,
    *,
    check_name: str,
    failure_title: str,
    failure_summary: str,
) -> Optional[EpisodicMemoryRecord]:
    """Record a sanitized lesson when GitHub CI fails on an AI-generated PR."""
    summary_snippet = (failure_summary or "").strip().splitlines()[0][:240] if failure_summary else ""
    lesson = (
        f"CI check '{check_name}' failed on '{task.title}': {failure_title}. "
        f"{summary_snippet}"
    ).strip()
    return record_episodic_lesson(
        db,
        repo_full_name=task.repo_full_name,
        project_id=task.project_id,
        source="ci_failure",
        task_id=task.id,
        lesson=lesson,
        tags=["ci_failure", "github_actions", check_name],
    )


def record_auto_rollback_memory(
    db: SupabaseClient,
    task: TaskRecord,
    *,
    error_title: str,
    culprit: str,
    reverted_sha: str,
) -> Optional[EpisodicMemoryRecord]:
    """Record a lesson when PostDeployWatchdog auto-reverts a merged commit."""
    location = f" at {culprit}" if culprit else ""
    lesson = (
        f"Auto-rollback triggered for '{task.title}' (sha={reverted_sha[:8]}): "
        f"Sentry regression '{error_title}'{location}. Avoid this pattern without stronger guards/tests."
    )
    return record_episodic_lesson(
        db,
        repo_full_name=task.repo_full_name,
        project_id=task.project_id,
        source="auto_rollback",
        task_id=task.id,
        lesson=lesson,
        tags=["auto_rollback", "sentry_regression", "post_deploy"],
    )


def record_prod_verified_memory(
    db: SupabaseClient,
    task: TaskRecord,
    *,
    merged_sha: str,
    window_minutes: int,
) -> Optional[EpisodicMemoryRecord]:
    """Record a positive pattern when an auto-merged fix passes the post-deploy window."""
    lesson = (
        f"Production-verified fix for '{task.title}' (sha={merged_sha[:8]}): "
        f"clean for {window_minutes}m post-merge with zero Sentry regressions."
    )
    return record_episodic_lesson(
        db,
        repo_full_name=task.repo_full_name,
        project_id=task.project_id,
        source="prod_verified",
        task_id=task.id,
        lesson=lesson,
        tags=["prod_verified", "auto_merge", "healed_verified"],
    )
