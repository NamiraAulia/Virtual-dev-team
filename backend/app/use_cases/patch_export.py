from __future__ import annotations

"""
Patch Export Use Case (Mode Intip / Read-Only).

Generates a standard unified diff (.patch) from persisted PatchRecords
so engineers can download and apply it locally via `git apply`.
"""

import difflib
import logging
from typing import Sequence

from app.domain.patch import PatchRecord
from app.infrastructure.github.adapter import GitHubAdapter

logger = logging.getLogger(__name__)


def _apply_unique_replace(source: str, search_block: str, replace_block: str) -> str | None:
    """Apply search/replace only when search_block matches exactly once."""
    norm_source = source.replace("\r\n", "\n")
    norm_search = search_block.replace("\r\n", "\n")
    norm_replace = replace_block.replace("\r\n", "\n")

    if norm_source.count(norm_search) == 1:
        return norm_source.replace(norm_search, norm_replace, 1)

    stripped_search = norm_search.strip()
    if stripped_search and norm_source.count(stripped_search) == 1:
        return norm_source.replace(stripped_search, norm_replace.strip(), 1)

    return None


def _build_hunk_fallback(file_path: str, search_block: str, replace_block: str) -> str:
    """Build a standalone unified diff when the full original file is unavailable."""
    old_lines = search_block.replace("\r\n", "\n").splitlines(keepends=True)
    new_lines = replace_block.replace("\r\n", "\n").splitlines(keepends=True)
    if old_lines and not old_lines[-1].endswith("\n"):
        old_lines[-1] += "\n"
    if new_lines and not new_lines[-1].endswith("\n"):
        new_lines[-1] += "\n"

    diff_lines = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{file_path}",
            tofile=f"b/{file_path}",
            n=3,
        )
    )
    if not diff_lines:
        return ""
    return f"diff --git a/{file_path} b/{file_path}\n" + "".join(diff_lines)


def generate_unified_patch(
    patches: Sequence[PatchRecord],
    github: GitHubAdapter | None = None,
) -> str:
    """
    Build a combined unified diff (.patch) for all patches in a task.

    When `github` is provided, reads the original file content to produce
    full-context line numbers suitable for `git apply`. Falls back to
    block-level unified diff if the file cannot be read.
    """
    if not patches:
        return ""

    file_originals: dict[str, str] = {}
    file_buffers: dict[str, str] = {}
    fallback_chunks: list[str] = []

    for patch in patches:
        f_path = patch.file_path.strip().lstrip("/")
        if f_path not in file_buffers and github is not None:
            try:
                full_reader = getattr(github, "read_full_file", None)
                res = full_reader(f_path) if callable(full_reader) else github.read_file(f_path)
                if "content" in res and not res.get("error"):
                    norm = res["content"].replace("\r\n", "\n")
                    file_originals[f_path] = norm
                    file_buffers[f_path] = norm
            except Exception as e:
                logger.warning("patch_export: Could not read '%s' for context: %s", f_path, e)

        if f_path in file_buffers:
            updated = _apply_unique_replace(
                file_buffers[f_path],
                patch.search_block,
                patch.replace_block,
            )
            if updated is not None:
                file_buffers[f_path] = updated
                continue

        chunk = _build_hunk_fallback(f_path, patch.search_block, patch.replace_block)
        if chunk:
            fallback_chunks.append(chunk)

    diff_sections: list[str] = []
    for f_path, original in file_originals.items():
        modified = file_buffers[f_path]
        if modified == original:
            continue
        old_lines = original.splitlines(keepends=True)
        new_lines = modified.splitlines(keepends=True)
        if old_lines and not old_lines[-1].endswith("\n"):
            old_lines[-1] += "\n"
        if new_lines and not new_lines[-1].endswith("\n"):
            new_lines[-1] += "\n"

        udiff = list(
            difflib.unified_diff(
                old_lines,
                new_lines,
                fromfile=f"a/{f_path}",
                tofile=f"b/{f_path}",
                n=3,
            )
        )
        if udiff:
            diff_sections.append(f"diff --git a/{f_path} b/{f_path}\n" + "".join(udiff))

    diff_sections.extend(fallback_chunks)
    return "\n".join(diff_sections)
