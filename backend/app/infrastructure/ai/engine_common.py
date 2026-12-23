from __future__ import annotations

"""
Shared AI Engine Helpers.

Consolidates tool dispatch, PatchSet JSON extraction, and local AST/search_block
verification used by both GeminiEngine and OpenRouterEngine.
"""

import json
import logging
import re
from typing import Any

from app.domain.patch import PatchProposal, PatchSet
from app.infrastructure.ai.ast_verifier import verify_patch_set
from app.infrastructure.github.adapter import GitHubAdapter

logger = logging.getLogger(__name__)


def execute_github_tool(github: GitHubAdapter, name: str, args: dict[str, Any]) -> Any:
    """Execute a normalized GitHubAdapter tool call (list_directory, read_file, search_code)."""
    try:
        normalized = name.lower().replace("_", "")
        if normalized == "listdirectory":
            path = args.get("path", "")
            return github.list_directory(path=path)
        if normalized == "readfile":
            file_path = args.get("file_path", "") or args.get("filePath", "")
            start_line = args.get("start_line") or args.get("startLine")
            end_line = args.get("end_line") or args.get("endLine")
            return github.read_file(file_path=file_path, start_line=start_line, end_line=end_line)
        if normalized == "searchcode":
            query = args.get("query", "")
            return github.search_code(query=query)

        logger.warning("Unrecognized tool name called: %s", name)
        return {"error": f"Unknown tool: '{name}'"}
    except Exception as tool_err:
        logger.error("Execution error in tool '%s' (args=%s): %s", name, args, tool_err)
        return {"error": f"Tool '{name}' failed: {str(tool_err)}"}


def _repair_json_text(raw: str) -> str:
    """Apply lightweight, safe repairs for common LLM JSON formatting glitches."""
    # Remove trailing commas before closing } or ]
    repaired = re.sub(r",(\s*[}\]])", r"\1", raw)
    # Escape invalid backslash escapes inside JSON strings (e.g. \s, \d, \w, \', \.)
    # while preserving valid JSON escapes (\", \\, \/, \b, \f, \n, \r, \t, \u)
    repaired = re.sub(
        r'\\(["\\/bfnrtu])|\\(.)',
        lambda m: m.group(0) if m.group(1) is not None else r"\\" + m.group(2),
        repaired,
    )
    return repaired


def _try_parse_json_dict(candidate: str) -> dict[str, Any] | None:
    """Attempt to parse a JSON object with strict=False and lightweight repair fallback."""
    for text in (candidate, _repair_json_text(candidate)):
        try:
            parsed = json.loads(text, strict=False)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            continue
    return None


def _extract_balanced_json_candidates(text: str) -> list[str]:
    """Extract top-level balanced `{ ... }` JSON object substrings, respecting string literals."""
    candidates: list[str] = []
    in_string = False
    escape = False
    depth = 0
    start_idx = -1

    for idx, ch in enumerate(text):
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start_idx = idx
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start_idx != -1:
                    candidates.append(text[start_idx : idx + 1])
                    start_idx = -1

    return candidates


def extract_patch_set_from_text(response_text: str, task_id: str) -> PatchSet:
    """Extract and parse a structured PatchSet from LLM output text."""
    text = response_text.strip()
    data: dict[str, Any] | None = None

    # 1. Try fenced ```json ... ``` blocks (and handle outer fence if inner code contains ```)
    for json_match in re.finditer(r"```(?:json)?\s*([\s\S]*?)\s*```", text):
        parsed = _try_parse_json_dict(json_match.group(1).strip())
        if parsed and "actions" in parsed:
            data = parsed
            break

    # 2. Balanced-brace scan across entire response (handles nested ``` inside replace_block or prose around JSON)
    if data is None:
        for candidate in _extract_balanced_json_candidates(text):
            parsed = _try_parse_json_dict(candidate)
            if parsed and "actions" in parsed:
                data = parsed
                break

    # 3. Fallback: outermost { ... } JSON object
    if data is None:
        brace_match = re.search(r"(\{[\s\S]*\})", text)
        raw_json = brace_match.group(1).strip() if brace_match else text
        parsed = _try_parse_json_dict(raw_json)
        if parsed is not None:
            data = parsed
        else:
            try:
                json.loads(_repair_json_text(raw_json), strict=False)
            except json.JSONDecodeError as err:
                logger.error("Failed to parse PatchSet JSON from model output: %s\nOutput:\n%s", err, text[:2000])
                raise ValueError(f"AI response is not valid JSON: {err}") from err

    if not isinstance(data, dict):
        raise ValueError("AI response JSON must be an object.")

    summary = data.get("summary", "Automated AI patch")
    actions_raw = data.get("actions", [])
    if not isinstance(actions_raw, list) or len(actions_raw) == 0:
        raise ValueError("AI response does not contain any patch actions.")

    actions = [
        PatchProposal(
            file_path=a.get("file_path", ""),
            search_block=a.get("search_block", ""),
            replace_block=a.get("replace_block", ""),
            explanation=a.get("explanation", ""),
        )
        for a in actions_raw
    ]

    return PatchSet(task_id=task_id, summary=summary, actions=actions)


def verify_patch_set_locally(
    patch_set: PatchSet,
    github: GitHubAdapter,
    repair_attempts_used: int = 0,
    plan_affected_files: list[str] | None = None,
) -> tuple[bool, str | None]:
    """Run local search_block + AST verification and populate confidence fields on patch_set."""
    report = verify_patch_set(
        patch_set=patch_set,
        github=github,
        repair_attempts_used=repair_attempts_used,
        plan_affected_files=plan_affected_files,
    )
    if not report.passed:
        return False, report.error_message

    patch_set.confidence_score = report.confidence_score
    patch_set.verification_details = report.to_dict()
    return True, None


def format_missing_planned_files_notice(missing_planned: list[str]) -> str:
    """Build a prompt notice for planned files that do not exist in the repository yet."""
    return (
        "--- [Non-Existent Planned Files Notice] ---\n"
        "The following file(s) from the approved plan do NOT exist in the repository yet: "
        f"{', '.join(missing_planned)}.\n"
        "Do NOT attempt to edit or create them with empty search_block (search_block must match existing code). "
        "Focus your PatchActions on the existing target file(s) in the repository.\n"
        "--- [End of Notice] ---"
    )
