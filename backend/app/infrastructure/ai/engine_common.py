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


def extract_patch_set_from_text(response_text: str, task_id: str) -> PatchSet:
    """Extract and parse a structured PatchSet from LLM output text."""
    text = response_text.strip()
    data: dict[str, Any] | None = None

    # 1. Search for fenced ```json ... ``` code blocks containing "actions"
    for json_match in re.finditer(r"```(?:json)?\s*([\s\S]*?)\s*```", text):
        candidate = json_match.group(1).strip()
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict) and "actions" in parsed:
                data = parsed
                break
        except Exception:
            continue

    # 2. Fallback: look for outermost { ... } JSON object
    if data is None:
        brace_match = re.search(r"(\{[\s\S]*\})", text)
        raw_json = brace_match.group(1).strip() if brace_match else text
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                data = parsed
        except json.JSONDecodeError as err:
            logger.error("Failed to parse PatchSet JSON from model output: %s\nOutput:\n%s", err, text)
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
