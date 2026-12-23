from __future__ import annotations

"""
AST & Structural Patch Verifier (Level 4 Guarded Autonomy).

Validates that applying a proposed PatchSet produces syntactically sound code:
- Python (.py): Full AST parsing via `ast.parse`.
- JSON (.json): Full JSON parsing via `json.loads`.
- TypeScript / JavaScript / CSS (.ts, .tsx, .js, .jsx, .css): Lexical balanced-delimiter
  and unclosed-string verification (respecting comments, strings, and template literals).

Computes a deterministic confidence score and invariant breakdown for telemetry & UI.
"""

import ast
import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.domain.patch import PatchSet

DEF_RE = re.compile(r"^\s*(?:async\s+def|def|class)\s+(\w+)", re.M)


def verify_syntax_patch(
    original: str,
    patched: str,
    last_good: str | None = None,
    allowed_removals: set[str] | None = None,
) -> list[str]:
    """Verify patched Python code parses cleanly and does not drop functions/classes."""
    try:
        ast.parse(patched)
    except SyntaxError as e:
        return [f"Masih syntax error di baris {e.lineno}: {e.msg}"]

    expected = set(DEF_RE.findall(original))
    if last_good:
        expected |= set(DEF_RE.findall(last_good))
    if allowed_removals:
        expected -= allowed_removals
    missing = expected - set(DEF_RE.findall(patched))
    return [f"Fungsi/class hilang: {sorted(missing)}"] if missing else []
from app.infrastructure.github.adapter import GitHubAdapter


@dataclass
class VerificationReport:
    """Result of local search-block + AST/structural verification."""

    passed: bool
    confidence_score: float = 0.0
    exact_match_score: float = 0.0
    ast_score: float = 0.0
    safety_score: float = 0.0
    checked_files: list[str] = field(default_factory=list)
    checks_passed: int = 0
    checks_total: int = 0
    error_message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "confidence_score": round(self.confidence_score, 1),
            "exact_match_score": round(self.exact_match_score, 1),
            "ast_score": round(self.ast_score, 1),
            "safety_score": round(self.safety_score, 1),
            "checked_files": self.checked_files,
            "checks_passed": self.checks_passed,
            "checks_total": self.checks_total,
            "error_message": self.error_message,
        }


def _handle_comments(
    ch: str, nxt: str, i: int, line_num: int, in_line_comment: bool, in_block_comment: bool
) -> tuple[int, int, bool, bool, bool]:
    if ch == "\n":
        return i + 1, line_num + 1, False, False, True
    if in_line_comment:
        return i + 1, line_num, True, in_block_comment, True
    if in_block_comment:
        if ch == "*" and nxt == "/":
            return i + 2, line_num, False, False, True
        return i + 1, line_num, False, True, True
    if ch == "/" and nxt == "/":
        return i + 2, line_num, True, False, True
    if ch == "/" and nxt == "*":
        return i + 2, line_num, False, True, True
    return i, line_num, in_line_comment, in_block_comment, False


def _handle_strings(
    ch: str, i: int, in_single: bool, in_double: bool, in_template: bool, file_path: str
) -> tuple[int, bool, bool, bool, bool]:
    if in_single:
        if ch == "\\":
            return i + 2, True, in_double, in_template, True
        if ch == "'":
            return i + 1, False, in_double, in_template, True
        return i + 1, True, in_double, in_template, True
    if in_double:
        if ch == "\\":
            return i + 2, in_single, True, in_template, True
        if ch == '"':
            return i + 1, in_single, False, in_template, True
        return i + 1, in_single, True, in_template, True
    if in_template:
        if ch == "\\":
            return i + 2, in_single, in_double, True, True
        if ch == "`":
            return i + 1, in_single, in_double, False, True
        return i + 1, in_single, in_double, True, True

    is_jsx_like = file_path.endswith((".tsx", ".jsx"))
    if not is_jsx_like and ch == "'":
        return i + 1, True, in_double, in_template, True
    if ch == '"':
        return i + 1, in_single, True, in_template, True
    if ch == "`":
        return i + 1, in_single, in_double, True, True
    return i, in_single, in_double, in_template, False


def _check_balanced_delimiters(code: str, file_path: str) -> tuple[bool, str | None]:
    """
    Lexical scanner for JS/TS/JSX/TSX/CSS files that verifies balanced (), [], {}
    while ignoring delimiters inside line comments, block comments, and string literals.
    """
    stack: list[tuple[str, int]] = []
    matching = {")": "(", "]": "[", "}": "{"}
    opening = set(matching.values())

    i = 0
    n = len(code)
    line_num = 1

    in_single = False
    in_double = False
    in_template = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        i, line_num, in_line_comment, in_block_comment, handled = _handle_comments(
            ch, nxt, i, line_num, in_line_comment, in_block_comment
        )
        if handled:
            continue

        i, in_single, in_double, in_template, handled = _handle_strings(
            ch, i, in_single, in_double, in_template, file_path
        )
        if handled:
            continue

        if ch in opening:
            stack.append((ch, line_num))
        elif ch in matching:
            if not stack:
                return False, f"Unmatched closing '{ch}' at line {line_num} in '{file_path}'."
            top_ch, top_line = stack.pop()
            if top_ch != matching[ch]:
                return (
                    False,
                    f"Mismatched delimiter in '{file_path}': opened '{top_ch}' at line {top_line}, "
                    f"but closed with '{ch}' at line {line_num}.",
                )

        i += 1

    if in_block_comment:
        return False, f"Unclosed block comment '/*' in '{file_path}'."
    if in_double:
        return False, f"Unclosed double-quoted string literal in '{file_path}'."
    if in_template:
        return False, f"Unclosed template literal backtick in '{file_path}'."
    if stack:
        top_ch, top_line = stack[-1]
        return False, f"Unclosed '{top_ch}' opened at line {top_line} in '{file_path}'."

    return True, None


def validate_patched_syntax(file_path: str, patched_content: str) -> tuple[bool, str | None]:
    """Validate syntax of the post-patch file content according to file extension."""
    lower_path = file_path.lower()

    if lower_path.endswith(".py"):
        try:
            ast.parse(patched_content, filename=file_path)
            return True, None
        except SyntaxError as err:
            return (
                False,
                f"Python AST SyntaxError in '{file_path}' at line {err.lineno}: {err.msg}",
            )

    if lower_path.endswith(".json"):
        try:
            json.loads(patched_content)
            return True, None
        except json.JSONDecodeError as err:
            return (
                False,
                f"JSON syntax error in '{file_path}' at line {err.lineno}: {err.msg}",
            )

    if lower_path.endswith((".ts", ".tsx", ".js", ".jsx", ".css")):
        return _check_balanced_delimiters(patched_content, file_path)

    return True, None


def verify_patch_set(
    patch_set: PatchSet,
    github: GitHubAdapter,
    repair_attempts_used: int = 0,
    plan_affected_files: list[str] | None = None,
) -> VerificationReport:
    """
    Verify all actions in a PatchSet sequentially on an in-memory file buffer:
    1. Target file exists and is readable.
    2. `search_block` matches target content (exact or whitespace-trimmed).
    3. Applying all actions to a file preserves valid AST / structural syntax.
    4. Computes real confidence breakdown (Exact Match 50 + AST 30 + Safety/Scope 20 = 100 max).
    """
    file_buffers: dict[str, str] = {}
    checked_files: list[str] = []
    exact_matches = 0
    total_actions = len(patch_set.actions)
    checks_passed = 0
    checks_total = total_actions * 2  # (1) search match + (2) syntax/AST per action

    for action in patch_set.actions:
        if not action.file_path or not action.file_path.strip():
            return VerificationReport(
                passed=False,
                checks_passed=checks_passed,
                checks_total=checks_total,
                error_message="Patch action is missing 'file_path'.",
            )

        if not action.search_block or not action.search_block.strip():
            return VerificationReport(
                passed=False,
                checks_passed=checks_passed,
                checks_total=checks_total,
                error_message=f"search_block in '{action.file_path}' is empty.",
            )

        if action.file_path not in file_buffers:
            try:
                full_reader = getattr(github, "read_full_file", None)
                file_data = (
                    full_reader(action.file_path)
                    if callable(full_reader)
                    else github.read_file(file_path=action.file_path)
                )
            except Exception as e:
                return VerificationReport(
                    passed=False,
                    checks_passed=checks_passed,
                    checks_total=checks_total,
                    error_message=f"File '{action.file_path}' could not be read or does not exist: {e}",
                )

            if "error" in file_data or not file_data.get("content"):
                err_detail = file_data.get("error", "File is empty or could not be retrieved.")
                return VerificationReport(
                    passed=False,
                    checks_passed=checks_passed,
                    checks_total=checks_total,
                    error_message=f"File '{action.file_path}' error: {err_detail}",
                )

            file_buffers[action.file_path] = file_data["content"].replace("\r\n", "\n")
            checked_files.append(action.file_path)

        norm_content = file_buffers[action.file_path]
        norm_search = action.search_block.replace("\r\n", "\n")
        norm_replace = action.replace_block.replace("\r\n", "\n")

        exact_count = norm_content.count(norm_search)
        stripped_search = norm_search.strip()
        stripped_count = norm_content.count(stripped_search) if stripped_search else 0

        if exact_count == 1:
            exact_matches += 1
            checks_passed += 1
            file_buffers[action.file_path] = norm_content.replace(norm_search, norm_replace, 1)
        elif exact_count > 1:
            return VerificationReport(
                passed=False,
                checked_files=checked_files,
                checks_passed=checks_passed,
                checks_total=checks_total,
                error_message=(
                    f"search_block in '{action.file_path}' matched {exact_count} times, "
                    f"but must match exactly once. Include more surrounding lines for uniqueness."
                ),
            )
        elif stripped_count == 1:
            checks_passed += 1
            file_buffers[action.file_path] = norm_content.replace(stripped_search, norm_replace.strip(), 1)
        elif stripped_count > 1:
            return VerificationReport(
                passed=False,
                checked_files=checked_files,
                checks_passed=checks_passed,
                checks_total=checks_total,
                error_message=(
                    f"search_block in '{action.file_path}' matched {stripped_count} times, "
                    f"but must match exactly once. Include more surrounding lines for uniqueness."
                ),
            )
        else:
            snippet = norm_content[:2500]
            return VerificationReport(
                passed=False,
                checked_files=checked_files,
                checks_passed=checks_passed,
                checks_total=checks_total,
                error_message=(
                    f"search_block was not found in file '{action.file_path}'. "
                    f"Here is the actual file content to copy from:\n```\n{snippet}\n```\n"
                    f"Ensure exact indentation and line breaks matching the original file."
                ),
            )

    # Validate AST / syntax on every modified file buffer
    for f_path, patched_code in file_buffers.items():
        ast_ok, ast_err = validate_patched_syntax(f_path, patched_code)
        if not ast_ok:
            return VerificationReport(
                passed=False,
                checked_files=checked_files,
                checks_passed=checks_passed,
                checks_total=checks_total,
                error_message=(
                    f"Patch produced invalid syntax in '{f_path}': {ast_err}\n"
                    f"Please fix the replace_block so the resulting file is syntactically valid."
                ),
            )

    checks_passed = checks_total

    # Deterministic score calculation (max 100.0):
    # - Search Match Precision: up to 50.0 (50 for exact match, 44 for trimmed match)
    exact_ratio = exact_matches / max(1, total_actions)
    exact_match_score = 44.0 + (6.0 * exact_ratio)

    # - AST & Structural Invariants: 30.0 when all patched files pass AST/delimiter verification
    ast_score = 30.0

    # - Scope & Self-Repair Safety: up to 20.0
    #   Starts at 19.5; deducts 2.5 per self-repair retry used, and 2.0 if touching unplanned files
    safety_score = 19.5 - (2.5 * min(repair_attempts_used, 2))
    if plan_affected_files:
        planned_norm = {p.strip().lstrip("./") for p in plan_affected_files if p.strip()}
        if planned_norm:
            def _matches_planned(fpath: str) -> bool:
                norm_f = fpath.strip().lstrip("./")
                return norm_f in planned_norm or any(
                    norm_f.endswith(pf) or pf.endswith(norm_f) for pf in planned_norm
                )

            matched = [f for f in checked_files if _matches_planned(f)]
            if not matched:
                return VerificationReport(
                    passed=False,
                    checked_files=checked_files,
                    checks_passed=checks_passed,
                    checks_total=checks_total,
                    error_message=(
                        f"Patch files {checked_files} do not match any of the approved plan's affected_files "
                        f"{sorted(planned_norm)}. You MUST modify the approved option's target file(s)."
                    ),
                )

            unplanned = [f for f in checked_files if not _matches_planned(f)]
            if unplanned:
                safety_score = max(12.0, safety_score - 2.0)

    total_confidence = min(99.5, round(exact_match_score + ast_score + safety_score, 1))

    return VerificationReport(
        passed=True,
        confidence_score=total_confidence,
        exact_match_score=round(exact_match_score, 1),
        ast_score=round(ast_score, 1),
        safety_score=round(safety_score, 1),
        checked_files=checked_files,
        checks_passed=checks_passed,
        checks_total=checks_total,
        error_message=None,
    )
