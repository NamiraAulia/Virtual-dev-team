"""
Pre-run Stale / False-Positive Static Task Revalidation.

Before burning LLM tokens on a task created by the static Repo Scanner or Code
Health dashboard (which may have been generated from an older commit or from a
truncated 200-line view), re-scan the target file's full current content using
`StaticPreFilter.scan_files(..., include_cross_file=False)`.

- Cross-file categories (`unused_function`, `similar_code_blocks`) cannot be
  validated with a single file read and are skipped.
- Regular manual/Sentry/feature tasks that do not carry a static issue category
  and target file are never touched.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from app.domain.task import TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.repo_scanner import StaticPreFilter

if TYPE_CHECKING:
    from app.use_cases.ports import RepoHostPort, TaskRepositoryPort

logger = logging.getLogger(__name__)

_CROSS_FILE_CATEGORIES = frozenset({"unused_function", "similar_code_blocks"})

_SINGLE_FILE_CATEGORIES = frozenset(
    {
        "syntax_error",
        "high_complexity",
        "large_file",
        "highly_coupled",
        "architecture_violation",
        "hardcoded_secret",
        "code_injection_risk",
        "command_injection_risk",
        "tls_verification_disabled",
        "sql_string_interpolation",
        "go_command_exec",
        "go_panic_call",
        "wildcard_cors",
        "bare_except",
        "swallowed_exception",
        "debug_leftover",
        "todo_fixme",
    }
)


def extract_static_task_target(task: TaskRecord) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Extract `(file_path, category, function_name)` if `task` originated from the
    static scanner or Code Health dashboard; otherwise `(None, None, None)`.
    """
    title = task.title or ""
    desc = task.description or ""
    fp = (task.fingerprint or "").strip()

    file_path: Optional[str] = None
    category: Optional[str] = None

    # 1) Fingerprint `path/to/file.py:category`
    if ":" in fp:
        fp_path, fp_cat = fp.rsplit(":", 1)
        fp_path = fp_path.strip().lstrip("/")
        fp_cat = fp_cat.strip().lower()
        if fp_path and fp_cat in (_SINGLE_FILE_CATEGORIES | _CROSS_FILE_CATEGORIES):
            file_path = fp_path
            category = fp_cat

    # 2) Explicit markdown metadata in description (`**File:** \`path:line\``, `**Category:** cat`)
    if not file_path:
        m_file = re.search(r"\*\*File:\*\*\s*`([^`:\n]+)(?::\d+)?`", desc)
        if m_file:
            file_path = m_file.group(1).strip().lstrip("/")

    if not category:
        m_cat = re.search(r"\*\*Category:\*\*\s*([a-zA-Z0-9_]+)", desc)
        if m_cat:
            cand = m_cat.group(1).strip().lower()
            if cand in (_SINGLE_FILE_CATEGORIES | _CROSS_FILE_CATEGORIES):
                category = cand

    # 3) `[HEALTH] Refactor <category> in <file_path>` title pattern
    if "[HEALTH]" in title and (not category or not file_path):
        m_health = re.search(r"Refactor\s+([a-zA-Z0-9_]+)\s+in\s+([^\s`]+)", title)
        if m_health:
            cand_cat = m_health.group(1).strip().lower()
            cand_path = m_health.group(2).strip().lstrip("/")
            if not category and cand_cat in (_SINGLE_FILE_CATEGORIES | _CROSS_FILE_CATEGORIES):
                category = cand_cat
            if not file_path and cand_path:
                file_path = cand_path

    # 4) Scanner title fallback for syntax errors when source == 'scanner'
    if not category and (task.source or "").lower() == "scanner":
        if "syntaxerror" in title.lower() or "syntax_error" in desc.lower():
            category = "syntax_error"

    if not file_path or not category:
        return None, None, None

    func_name: Optional[str] = None
    m_fn = re.search(r"\bin\s+`([a-zA-Z_][a-zA-Z0-9_]*)`", desc) or re.search(
        r"\bin\s+`([a-zA-Z_][a-zA-Z0-9_]*)`", title
    )
    if m_fn:
        cand_fn = m_fn.group(1).strip()
        # Ignore file paths captured inside backticks
        if "/" not in cand_fn and "." not in cand_fn:
            func_name = cand_fn

    return file_path, category, func_name


def revalidate_static_task_issue(
    task: TaskRecord,
    github: RepoHostPort,
    language: str = "id",
) -> tuple[bool, Optional[str]]:
    """
    Re-scan the target file's FULL current content to verify the reported static
    issue still exists.

    Returns `(is_still_valid, stale_reason)`.
    - `(True, None)` when the task is not a single-file static task, when the
      file cannot be read (fail-open so network hiccups do not falsely close tasks),
      or when at least one matching `StaticSignal` is still detected.
    - `(False, reason)` when the full file parses/scans cleanly for that category.
    """
    file_path, category, func_name = extract_static_task_target(task)
    if not file_path or not category:
        return True, None
    if category in _CROSS_FILE_CATEGORIES:
        return True, None
    if category not in _SINGLE_FILE_CATEGORIES:
        return True, None
    if not StaticPreFilter.is_scannable_path(file_path):
        return True, None

    try:
        full_reader = getattr(github, "read_full_file", None)
        res = full_reader(file_path) if callable(full_reader) else github.read_file(file_path)
    except Exception as err:
        logger.debug("TaskRevalidator: Skipping revalidation for %s (read error: %s)", file_path, err)
        return True, None

    if not isinstance(res, dict) or res.get("error") or not isinstance(res.get("content"), str):
        return True, None

    # Do not revalidate against stubbed offline mock files unless the file actually exists in mock_files
    content = res["content"]
    if not content.strip():
        return True, None

    signals = StaticPreFilter.scan_files({file_path: content}, include_cross_file=False)
    matching = [
        sig
        for sig in signals
        if sig.category == category and (not func_name or f"`{func_name}`" in sig.message)
    ]
    if matching:
        return True, None

    is_id = (language or "id").lower().startswith("id")
    target_label = f"`{func_name}` di `{file_path}`" if (func_name and is_id) else (
        f"`{func_name}` in `{file_path}`" if func_name else f"`{file_path}`"
    )
    if is_id:
        reason = (
            f"Validasi ulang otomatis ($0 token): isu `{category}` pada {target_label} "
            "sudah tidak terdeteksi saat berkas dibaca secara utuh. Tugas ditutup otomatis "
            "agar AI tidak memodifikasi kode yang sudah valid."
        )
    else:
        reason = (
            f"Automatic pre-run revalidation ($0 token): issue `{category}` on {target_label} "
            "is no longer detected on the full file content. Task closed automatically to "
            "prevent modifying already-valid code."
        )
    return False, reason


def mark_task_stale_and_log(
    db: TaskRepositoryPort,
    task: TaskRecord,
    reason: str,
) -> TaskRecord:
    """Transition a stale/false-positive task to REJECTED with a clear summary & audit log."""
    try:
        db.append_log(
            TaskLogEntry(
                task_id=task.id,
                step_number=1,
                tool_name="issue_revalidation",
                tool_input={"status": "stale_or_resolved", "repo": task.repo_full_name},
                tool_output=reason,
                created_at=datetime.now(timezone.utc),
            )
        )
    except Exception as err:
        logger.debug("TaskRevalidator: Failed to append revalidation log: %s", err)

    updated = db.update_task_status(
        task.id,
        TaskStatus.REJECTED,
        summary=reason,
    )
    return updated or task.model_copy(update={"status": TaskStatus.REJECTED, "summary": reason})
