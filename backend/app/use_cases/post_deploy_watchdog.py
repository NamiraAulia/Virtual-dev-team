from __future__ import annotations

"""
Post-Deploy Watchdog Use Case (Level 5 Autonomous Org).

Monitors tasks in `TaskStatus.MERGED_DEPLOYING` during the configured post-merge
watch window (default 20 minutes).
- If a matching Sentry error arrives within the watch window -> auto-reverts the
  merged commit via GitHubAdapter, transitions to `AUTO_ROLLED_BACK`, logs the
  rollback, and alerts the Owner.
- If the watch window elapses with no matching regression -> transitions to
  `HEALED_VERIFIED` and notifies the Owner.
"""

from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
from typing import Any, Callable, Optional

from app.config import Settings
from app.domain.task import TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.events.event_bus import task_event_bus
from app.infrastructure.github.adapter import GitHubAdapter
from app.infrastructure.notifications.notifier import notifier
from app.infrastructure.security.sanitizer import DataSanitizer
from app.use_cases.episodic_memory_recorder import (
    record_auto_rollback_memory,
    record_prod_verified_memory,
)

logger = logging.getLogger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _extract_stacktrace_paths(safe_payload: dict[str, Any]) -> list[str]:
    """Collect file paths from Sentry event exception stacktraces if present."""
    paths: list[str] = []
    event = safe_payload.get("event")
    if not isinstance(event, dict):
        data = safe_payload.get("data")
        if isinstance(data, dict) and isinstance(data.get("event"), dict):
            event = data["event"]
    if not isinstance(event, dict):
        return paths

    exception = event.get("exception")
    values = exception.get("values", []) if isinstance(exception, dict) else []
    if not isinstance(values, list):
        return paths

    for exc_val in values:
        if not isinstance(exc_val, dict):
            continue
        stacktrace = exc_val.get("stacktrace")
        frames = stacktrace.get("frames", []) if isinstance(stacktrace, dict) else []
        if not isinstance(frames, list):
            continue
        for frame in frames:
            if not isinstance(frame, dict):
                continue
            filename = frame.get("filename") or frame.get("abs_path")
            if isinstance(filename, str) and filename.strip():
                paths.append(filename.strip())
    return paths


def extract_sentry_context(payload: dict[str, Any], default_repo: str) -> dict[str, Any]:
    """Sanitize a Sentry webhook payload and extract regression matching metadata."""
    safe_payload = DataSanitizer.sanitize_dict(payload)
    title = "Sentry Alert"
    culprit = ""
    project_slug = ""

    if isinstance(safe_payload.get("data"), dict) and isinstance(safe_payload["data"].get("issue"), dict):
        issue = safe_payload["data"]["issue"]
        title = str(issue.get("title") or "Unhandled Runtime Error from Sentry")
        culprit = str(issue.get("culprit") or "")
        proj = issue.get("project")
        if isinstance(proj, dict):
            project_slug = str(proj.get("slug") or "")
    elif isinstance(safe_payload.get("event"), dict):
        event = safe_payload["event"]
        title = str(event.get("title") or "Runtime Crash Alert")
        culprit = str(event.get("culprit") or event.get("location") or "")
        project_slug = str(safe_payload.get("project_slug") or safe_payload.get("project") or "")
    else:
        title = str(safe_payload.get("title") or "Sentry Alert")
        culprit = str(safe_payload.get("culprit") or "")
        project_slug = str(safe_payload.get("project") or "")

    repo_full_name = project_slug if "/" in project_slug else default_repo
    return {
        "title": title,
        "culprit": culprit,
        "repo_full_name": repo_full_name,
        "stacktrace_paths": _extract_stacktrace_paths(safe_payload),
    }


class PostDeployWatchdog:
    """Monitors post-merge production health and auto-reverts regressions."""

    def __init__(self, github_factory: Optional[Callable[..., GitHubAdapter]] = None) -> None:
        self._github_factory = github_factory

    def _make_github(self, repo_full_name: str, settings: Settings) -> GitHubAdapter:
        adapter_cls = self._github_factory or GitHubAdapter
        return adapter_cls(
            token=settings.github_personal_access_token,
            repo_full_name=repo_full_name,
            read_only_mode=settings.read_only_mode,
        )

    @staticmethod
    def _parse_merged_at(task: TaskRecord) -> datetime:
        vb = task.verification_breakdown if isinstance(task.verification_breakdown, dict) else {}
        auto_merge = vb.get("auto_merge") if isinstance(vb.get("auto_merge"), dict) else {}
        merged_at_raw = auto_merge.get("merged_at")
        if isinstance(merged_at_raw, str) and merged_at_raw.strip():
            try:
                normalized = merged_at_raw.strip().replace("Z", "+00:00")
                return _ensure_utc(datetime.fromisoformat(normalized))
            except ValueError:
                pass
        return _ensure_utc(task.updated_at)

    @staticmethod
    def _matches_task_regression(
        task: TaskRecord,
        db: SupabaseClient,
        error_ctx: dict[str, Any],
    ) -> tuple[bool, str]:
        if task.repo_full_name.lower() != str(error_ctx.get("repo_full_name", "")).lower():
            return False, "repo_mismatch"

        vb = task.verification_breakdown if isinstance(task.verification_breakdown, dict) else {}
        auto_merge = vb.get("auto_merge") if isinstance(vb.get("auto_merge"), dict) else {}
        merged_sha = str(auto_merge.get("merged_sha") or "").strip()
        if not merged_sha:
            return False, "missing_merged_sha"

        patches = db.get_patches_by_task(task.id)
        patch_files = [p.file_path for p in patches if getattr(p, "file_path", None)]

        culprit = str(error_ctx.get("culprit") or "").strip()
        stacktrace_paths: list[str] = list(error_ctx.get("stacktrace_paths") or [])
        has_location = bool(stacktrace_paths) or (
            bool(culprit) and culprit.lower() not in {"unknown", "unknown location"}
        )

        if patch_files and has_location:
            haystacks = [culprit.lower(), str(error_ctx.get("title") or "").lower()]
            haystacks.extend(p.lower() for p in stacktrace_paths)
            for fp in patch_files:
                fp_lower = fp.lower()
                base_lower = Path(fp).name.lower()
                if any(fp_lower in h or (base_lower and base_lower in h) for h in haystacks):
                    return True, "matched_patch_file"
            return False, "unrelated_culprit"

        return True, "matched_repo_window"

    async def handle_sentry_regression(
        self,
        payload: dict[str, Any],
        db: SupabaseClient,
        settings: Settings,
        now: Optional[datetime] = None,
    ) -> list[dict[str, Any]]:
        """Check active MERGED_DEPLOYING tasks for a regression and auto-revert if matched."""
        current_time = _ensure_utc(now or datetime.now(timezone.utc))
        window_minutes = max(1, int(getattr(settings, "autonomous_watchdog_window_minutes", 20)))
        error_ctx = extract_sentry_context(payload, default_repo=settings.target_repo)

        candidates = [
            t for t in db.list_tasks()
            if t.status == TaskStatus.MERGED_DEPLOYING
        ]
        if not candidates:
            return []

        results: list[dict[str, Any]] = []
        for task in candidates:
            merged_at = self._parse_merged_at(task)
            elapsed = current_time - merged_at
            if elapsed < timedelta(0) or elapsed > timedelta(minutes=window_minutes):
                continue

            matched, reason = self._matches_task_regression(task, db, error_ctx)
            if not matched:
                logger.info(
                    "PostDeployWatchdog skipped task_id=%s (%s)",
                    task.id,
                    reason,
                )
                continue

            if settings.read_only_mode:
                logger.warning(
                    "PostDeployWatchdog matched regression for task_id=%s, but read_only_mode=True prevented revert.",
                    task.id,
                )
                continue

            vb = dict(task.verification_breakdown or {})
            auto_merge = dict(vb.get("auto_merge") or {})
            merged_sha = str(auto_merge.get("merged_sha") or "").strip()

            github = self._make_github(task.repo_full_name, settings)
            revert_res = github.revert_commit(
                commit_sha=merged_sha,
                base_branch="main",
                reason=f"Post-deploy Sentry regression: {error_ctx['title']}",
            )
            if not revert_res.get("reverted"):
                logger.warning(
                    "PostDeployWatchdog revert_commit returned reverted=False for task_id=%s",
                    task.id,
                )
                continue

            revert_sha = str(revert_res.get("revert_sha") or "")
            vb["auto_rollback"] = {
                "reverted_sha": merged_sha,
                "revert_sha": revert_sha,
                "error_title": error_ctx["title"],
                "culprit": error_ctx["culprit"],
                "match_reason": reason,
                "rolled_back_at": current_time.isoformat(),
            }
            db.update_task_status(
                task_id=task.id,
                status=TaskStatus.AUTO_ROLLED_BACK,
                verification_breakdown=vb,
            )
            db.append_log(
                TaskLogEntry(
                    task_id=task.id,
                    step_number=1,
                    tool_name="post_deploy_rollback",
                    tool_input={
                        "reverted_sha": merged_sha,
                        "revert_sha": revert_sha,
                        "error_title": error_ctx["title"],
                    },
                    tool_output=(
                        f"Auto-rollback triggered by Sentry regression '{error_ctx['title']}'. "
                        f"Reverted {merged_sha[:8]} via commit {revert_sha[:8]}."
                    ),
                )
            )
            record_auto_rollback_memory(
                db,
                task,
                error_title=error_ctx["title"],
                culprit=error_ctx["culprit"],
                reverted_sha=merged_sha,
            )
            await task_event_bus.publish(
                task.id,
                "status",
                {"status": TaskStatus.AUTO_ROLLED_BACK.value},
            )
            await task_event_bus.publish(
                task.id,
                "auto_rolled_back",
                vb["auto_rollback"],
            )
            try:
                await notifier.send_auto_rollback_alert(
                    task_id=task.id,
                    title=task.title,
                    repo_full_name=task.repo_full_name,
                    revert_sha=revert_sha,
                    error_title=error_ctx["title"],
                )
            except Exception as notify_err:
                logger.warning("PostDeployWatchdog failed to send rollback alert: %s", notify_err)

            results.append(
                {
                    "task_id": task.id,
                    "reverted_sha": merged_sha,
                    "revert_sha": revert_sha,
                    "reason": reason,
                }
            )

        return results

    async def sweep_expired_windows(
        self,
        db: SupabaseClient,
        settings: Settings,
        now: Optional[datetime] = None,
    ) -> list[str]:
        """Promote MERGED_DEPLOYING tasks whose watch window elapsed cleanly to HEALED_VERIFIED."""
        current_time = _ensure_utc(now or datetime.now(timezone.utc))
        window_minutes = max(1, int(getattr(settings, "autonomous_watchdog_window_minutes", 20)))

        candidates = [
            t for t in db.list_tasks()
            if t.status == TaskStatus.MERGED_DEPLOYING
        ]
        verified_ids: list[str] = []

        for task in candidates:
            merged_at = self._parse_merged_at(task)
            if current_time - merged_at < timedelta(minutes=window_minutes):
                continue

            vb = dict(task.verification_breakdown or {})
            auto_merge = dict(vb.get("auto_merge") or {})
            merged_sha = str(auto_merge.get("merged_sha") or "")

            vb["watchdog_verified"] = {
                "verified_at": current_time.isoformat(),
                "window_minutes": window_minutes,
                "merged_sha": merged_sha,
            }
            db.update_task_status(
                task_id=task.id,
                status=TaskStatus.HEALED_VERIFIED,
                verification_breakdown=vb,
            )
            db.append_log(
                TaskLogEntry(
                    task_id=task.id,
                    step_number=1,
                    tool_name="post_deploy_verified",
                    tool_input={
                        "merged_sha": merged_sha,
                        "window_minutes": window_minutes,
                    },
                    tool_output=(
                        f"Post-deploy watch window ({window_minutes}m) elapsed with no Sentry regressions. "
                        "Marked HEALED_VERIFIED."
                    ),
                )
            )
            record_prod_verified_memory(
                db,
                task,
                merged_sha=merged_sha,
                window_minutes=window_minutes,
            )
            await task_event_bus.publish(
                task.id,
                "status",
                {"status": TaskStatus.HEALED_VERIFIED.value},
            )
            await task_event_bus.publish(
                task.id,
                "healed_verified",
                vb["watchdog_verified"],
            )
            try:
                await notifier.send_healed_verified_alert(
                    task_id=task.id,
                    title=task.title,
                    repo_full_name=task.repo_full_name,
                    merged_sha=merged_sha,
                    window_minutes=window_minutes,
                )
            except Exception as notify_err:
                logger.warning("PostDeployWatchdog failed to send verified alert: %s", notify_err)

            verified_ids.append(task.id)

        return verified_ids


post_deploy_watchdog = PostDeployWatchdog()
