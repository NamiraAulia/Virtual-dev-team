from __future__ import annotations

"""
QA Reviewer Gatekeeper (Level 4 Guarded Autonomy — Step 2).

Performs automated QA auditing on a generated PatchSet before a task
transitions to `patch_ready`:
1. Plan Scope Alignment: verifies modified files match the approved StandardPlan option.
2. Security & Secret Scan: blocks hardcoded credentials, dangerous eval/exec, or XSS sinks.
3. Diff Hygiene: flags leftover debug statements (console.log, print, TODO/FIXME) introduced by the patch.
4. Test Co-Generation: synthesizes concrete unit test cases tailored to the modified files and plan.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from app.domain.patch import PatchSet
from app.domain.plan import StandardPlan
from app.domain.task import TaskRecord


_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI/Stripe-style secret key", re.compile(r"\bsk-[A-Za-z0-9]{16,}\b")),
    ("FreePI API key", re.compile(r"\bak_[A-Za-z0-9]{20,}\b")),
    ("GitHub personal access token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b")),
    ("AWS access key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Hardcoded password/secret assignment", re.compile(r"""(?i)\b(password|secret|api_key|token)\s*=\s*['"][^'"]{8,}['"]""")),
]

_DANGEROUS_CODE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Dynamic code execution (eval/exec)", re.compile(r"\b(eval|exec)\s*\(")),
    ("Unsafe React HTML injection", re.compile(r"\bdangerouslySetInnerHTML\b")),
]

_DEBUG_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("console.log", re.compile(r"\bconsole\.log\s*\(")),
    ("debugger", re.compile(r"\bdebugger\b")),
    ("TODO/FIXME", re.compile(r"\b(TODO|FIXME)\b")),
]


@dataclass
class QAReviewReport:
    """Structured result from the QA Reviewer Gatekeeper."""

    passed: bool
    verdict: str  # "approved" | "approved_with_warnings" | "changes_requested"
    qa_score: float
    plan_alignment_passed: bool
    security_passed: bool
    hygiene_passed: bool
    findings: list[str] = field(default_factory=list)
    suggested_tests: list[str] = field(default_factory=list)
    health_delta: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "verdict": self.verdict,
            "qa_score": round(self.qa_score, 1),
            "plan_alignment_passed": self.plan_alignment_passed,
            "security_passed": self.security_passed,
            "hygiene_passed": self.hygiene_passed,
            "findings": self.findings,
            "suggested_tests": self.suggested_tests,
            "health_delta": self.health_delta,
        }


def _resolve_selected_option(plan: StandardPlan | None):
    if not plan or not plan.options:
        return None
    from app.infrastructure.ai.policy_gate import resolve_plan_option

    return resolve_plan_option(plan)


def _generate_test_suggestions(
    patch_set: PatchSet,
    plan: StandardPlan | None,
    task: TaskRecord | None,
    language: str = "en",
) -> list[str]:
    """Co-generate concrete unit test & verification suggestions for the patched files."""
    suggestions: list[str] = []
    seen: set[str] = set()
    is_id = language.lower().startswith("id")

    # 1. Include up to 2 QA suggestions from the approved StandardPlan
    if plan and plan.test_suggestions:
        for item in plan.test_suggestions[:2]:
            clean = item.strip()
            if clean and clean not in seen:
                seen.add(clean)
                suggestions.append(clean)

    # 2. File-type specific unit test co-generation
    patched_files = list(dict.fromkeys(action.file_path for action in patch_set.actions))
    for fpath in patched_files:
        lower = fpath.lower()
        if lower.endswith(".py"):
            msg = (
                f"Tambahkan unit test di `tests/` untuk memverifikasi perubahan pada `{fpath}` (kasus normal & edge-case error)."
                if is_id
                else f"Add unit test in `tests/` covering happy-path & edge-case behavior for `{fpath}`."
            )
        elif lower.endswith((".tsx", ".jsx")):
            msg = (
                f"Uji render komponen `{fpath}` (Vitest / React Testing Library) dan pastikan tidak ada regresi aksesibilitas/kontras."
                if is_id
                else f"Test component rendering for `{fpath}` (Vitest / React Testing Library) and verify accessibility/layout."
            )
        elif lower.endswith((".ts", ".js")):
            msg = (
                f"Tambahkan unit test tipe & logika untuk modul `{fpath}` serta jalankan `npm run build`."
                if is_id
                else f"Add unit tests for `{fpath}` logic/types and verify `npm run build` passes."
            )
        elif lower.endswith(".css"):
            msg = (
                f"Verifikasi visual & responsivitas style pada `{fpath}` di viewport desktop dan mobile."
                if is_id
                else f"Verify visual styling & responsive layout for `{fpath}` across desktop and mobile viewports."
            )
        else:
            msg = (
                f"Verifikasi integritas dan skema perubahan pada `{fpath}`."
                if is_id
                else f"Verify integrity and schema validity for changes in `{fpath}`."
            )
        if msg not in seen:
            seen.add(msg)
            suggestions.append(msg)

    # 3. Task-specific regression guard
    if task and len(suggestions) < 4:
        extra = (
            f"Pastikan alur utama terkait '{task.title}' tetap berjalan tanpa regresi."
            if is_id
            else f"Verify core flow for '{task.title}' passes without regressions."
        )
        if extra not in seen:
            suggestions.append(extra)

    return suggestions[:5]


def _is_placeholder_fallback_patch(patch_set: PatchSet, is_fallback: bool = False) -> bool:
    """Detect deterministic fallback placeholder patches (e.g. '# Applied ...' comment stubs)."""
    if is_fallback:
        return True
    if patch_set.summary and patch_set.summary.startswith("[Fallback Mode"):
        return True
    for action in patch_set.actions:
        for line in action.replace_block.splitlines():
            stripped = line.strip()
            if (stripped.startswith("# Applied ") or stripped.startswith("// Applied ")) and " for: " in stripped:
                return True
    return False


def _extract_target_issue_info(task: TaskRecord | None) -> tuple[str | None, str | None]:
    """Extract (category, function_name) from a [HEALTH] or scanner task."""
    if not task:
        return None, None
    title = task.title or ""
    desc = task.description or ""
    category: str | None = None
    m_cat = re.search(r"\*\*Category:\*\*\s*([a-zA-Z0-9_]+)", desc)
    if m_cat:
        category = m_cat.group(1).strip()
    elif "[HEALTH]" in title:
        m_title = re.search(r"Refactor\s+([a-zA-Z0-9_]+)\s+in", title)
        if m_title:
            category = m_title.group(1).strip()

    func_name: str | None = None
    m_fn = re.search(r"in\s+`([a-zA-Z_][a-zA-Z0-9_]*)`", desc) or re.search(r"in\s+`([a-zA-Z_][a-zA-Z0-9_]*)`", title)
    if m_fn:
        func_name = m_fn.group(1).strip()
    return category, func_name


def _read_workspace_file(workspace_dir: str | None, rel_path: str) -> str | None:
    """Read a workspace file, handling both repo-root and backend-subdir CWDs."""
    if not workspace_dir:
        return None
    from pathlib import Path

    ws_root = Path(workspace_dir)
    candidates = [ws_root / rel_path]
    if ws_root.name == "backend" and rel_path.startswith("backend/"):
        candidates.append(ws_root.parent / rel_path)
    for candidate in candidates:
        if candidate.is_file():
            try:
                return candidate.read_text(encoding="utf-8", errors="replace")
            except Exception:
                return None
    return None


def _rescan_patched_files(
    patch_set: PatchSet,
    task: TaskRecord | None,
    workspace_dir: str | None = None,
    pre_patch_files: dict[str, str] | None = None,
) -> tuple[bool, list[str], dict[str, Any] | None]:
    """Re-run StaticPreFilter on patched files and compute before-vs-after issue delta."""
    category, func_name = _extract_target_issue_info(task)
    if not category:
        return True, [], None

    from app.infrastructure.ai.repo_scanner import StaticPreFilter

    pre_contents: dict[str, str] = {}
    patched_contents: dict[str, str] = {}
    for action in patch_set.actions:
        rel_path = action.file_path.strip().lstrip("./")
        base_content: str | None = None
        if pre_patch_files and rel_path in pre_patch_files:
            base_content = pre_patch_files[rel_path]
        elif workspace_dir:
            base_content = _read_workspace_file(workspace_dir, rel_path)
        if base_content is None:
            continue
        pre_contents[rel_path] = base_content
        if action.search_block:
            match_count = base_content.count(action.search_block)
            if match_count == 0:
                return False, [f"{rel_path}: search_block tidak ditemukan (0 kecocokan)."], None
            if match_count > 1:
                return False, [
                    f"{rel_path}: search_block cocok {match_count} kali, harus tepat 1 kali."
                ], None
            patched_contents[rel_path] = base_content.replace(
                action.search_block, action.replace_block or "", 1
            )
        else:
            patched_contents[rel_path] = action.replace_block or ""

    if not patched_contents:
        return True, [], None

    def _matching_signals(files_map: dict[str, str]) -> list[str]:
        sigs = StaticPreFilter.scan_files(files_map, include_cross_file=False)
        hits: list[str] = []
        for sig in sigs:
            if sig.category != category:
                continue
            if func_name and func_name not in sig.message:
                continue
            hits.append(f"{sig.file_path}: {sig.message}")
        return hits

    before_hits = _matching_signals(pre_contents)
    remaining = _matching_signals(patched_contents)
    health_delta = {
        "category": category,
        "before_count": len(before_hits),
        "after_count": len(remaining),
        "resolved": len(remaining) == 0,
        "files_checked": sorted(patched_contents.keys()),
    }

    return len(remaining) == 0, remaining, health_delta


def review_patch_against_plan(
    patch_set: PatchSet,
    plan: StandardPlan | None = None,
    task: TaskRecord | None = None,
    language: str = "en",
    is_fallback: bool = False,
    required_files: set[str] | None = None,
    workspace_dir: str | None = None,
    pre_patch_files: dict[str, str] | None = None,
    last_good_contents: dict[str, str] | None = None,
) -> QAReviewReport:
    """
    Audit a PatchSet against the approved StandardPlan, security rules, and diff hygiene.
    Returns a QAReviewReport with verdict, score, findings, and co-generated test suggestions.
    """
    is_id = language.lower().startswith("id")
    findings: list[str] = []

    if _is_placeholder_fallback_patch(patch_set, is_fallback=is_fallback):
        findings.append(
            "Patch ini adalah fallback placeholder karena AI gagal menghasilkan patch kode yang valid. "
            "Jangan buat PR — klik 'Minta Revisi' atau coba jalankan ulang dengan model AI lain."
            if is_id
            else "This patch is a fallback placeholder because live AI failed to produce a valid code patch. "
            "Do not open a PR — request a revision or retry with another AI model."
        )
        return QAReviewReport(
            passed=False,
            verdict="changes_requested",
            qa_score=0.0,
            plan_alignment_passed=False,
            security_passed=True,
            hygiene_passed=False,
            findings=findings,
            suggested_tests=_generate_test_suggestions(patch_set, plan, task, language=language),
        )

    # 1. Plan Scope Alignment (40 pts)
    plan_alignment_passed = True
    missing_required = False
    chosen_opt = _resolve_selected_option(plan)
    if chosen_opt and chosen_opt.affected_files:
        allowed_files = {f.strip().lstrip("./") for f in chosen_opt.affected_files if f.strip()}
        if required_files is not None:
            req_files = {f.strip().lstrip("./") for f in required_files if f.strip()}
        elif len(allowed_files) > 1:
            req_files = set(allowed_files)
            if workspace_dir:
                from pathlib import Path

                ws_root = Path(workspace_dir)
                if ws_root.is_dir():
                    def _exists_in_ws(rel_path: str) -> bool:
                        if (ws_root / rel_path).is_file():
                            return True
                        if ws_root.name == "backend" and rel_path.startswith("backend/"):
                            return (ws_root.parent / rel_path).is_file()
                        return False

                    req_files = {
                        rf
                        for rf in req_files
                        if _exists_in_ws(rf)
                        or (pre_patch_files is not None and rf in pre_patch_files)
                    }
            elif pre_patch_files is not None:
                req_files = {rf for rf in req_files if rf in pre_patch_files}
        else:
            req_files = set()
        patched_files = {a.file_path.strip().lstrip("./") for a in patch_set.actions}
        out_of_scope = sorted(
            pf for pf in patched_files
            if pf not in allowed_files and not any(pf.endswith(af) or af.endswith(pf) for af in allowed_files)
        )
        missing = sorted(
            rf for rf in req_files
            if rf not in patched_files and not any(pf.endswith(rf) or rf.endswith(pf) for pf in patched_files)
        )
        if out_of_scope:
            plan_alignment_passed = False
            files_str = ", ".join(out_of_scope)
            findings.append(
                f"Peringatan cakupan rencana (Opsi {chosen_opt.id}): file di luar target rencana dimodifikasi ({files_str})."
                if is_id
                else f"Plan scope drift (Option {chosen_opt.id}): modified file(s) outside planned target ({files_str})."
            )
        if missing:
            plan_alignment_passed = False
            missing_required = True
            missing_str = ", ".join(missing)
            findings.append(
                f"Rencana tidak lengkap (Opsi {chosen_opt.id}): file wajib belum dimodifikasi ({missing_str})."
                if is_id
                else f"Incomplete plan implementation (Option {chosen_opt.id}): required file(s) missing ({missing_str})."
            )

    # 2. Security & Secret Scan (40 pts)
    security_passed = True
    for action in patch_set.actions:
        # Only flag patterns newly introduced in replace_block (not already in search_block)
        for label, pattern in _SECRET_PATTERNS + _DANGEROUS_CODE_PATTERNS:
            if pattern.search(action.replace_block) and not pattern.search(action.search_block):
                security_passed = False
                findings.append(
                    f"Blokir keamanan di `{action.file_path}`: terdeteksi pola berisiko ({label})."
                    if is_id
                    else f"Security block in `{action.file_path}`: detected risky pattern ({label})."
                )

    # 3. Diff Hygiene (20 pts)
    hygiene_passed = True
    for action in patch_set.actions:
        for label, pattern in _DEBUG_PATTERNS:
            if pattern.search(action.replace_block) and not pattern.search(action.search_block):
                hygiene_passed = False
                findings.append(
                    f"Kebersihan diff di `{action.file_path}`: ditemukan `{label}` baru pada replace_block."
                    if is_id
                    else f"Diff hygiene in `{action.file_path}`: newly introduced `{label}` in replace_block."
                )

    # 4. Post-patch Static Rescan (verify targeted issue is resolved)
    rescan_passed, rescan_hits, health_delta = _rescan_patched_files(
        patch_set=patch_set,
        task=task,
        workspace_dir=workspace_dir,
        pre_patch_files=pre_patch_files,
    )
    if not rescan_passed:
        findings.append(
            f"Isu target masih terdeteksi setelah patch: {'; '.join(rescan_hits)}"
            if is_id
            else f"Targeted static issue still present after patch: {'; '.join(rescan_hits)}"
        )

    syntax_gate_passed = True
    if not is_fallback:
        from pathlib import Path
        from app.infrastructure.ai.ast_verifier import DEF_RE, verify_syntax_patch

        plan_text_parts: list[str] = []
        if plan:
            chosen = _resolve_selected_option(plan)
            if chosen:
                plan_text_parts.append(chosen.title)
                plan_text_parts.extend(chosen.steps)
            plan_text_parts.append(plan.problem_summary or "")
        plan_text = "\n".join(plan_text_parts)

        for action in patch_set.actions:
            rel_path = action.file_path.strip().lstrip("./")
            if not rel_path.endswith(".py"):
                continue
            base_content: str | None = None
            if pre_patch_files and rel_path in pre_patch_files:
                base_content = pre_patch_files[rel_path]
            elif workspace_dir:
                base_content = _read_workspace_file(workspace_dir, rel_path)
            if base_content is None:
                continue
            if action.search_block:
                cnt = base_content.count(action.search_block)
                if cnt != 1:
                    syntax_gate_passed = False
                    findings.append(
                        f"{rel_path}: search_block cocok {cnt} kali (harus tepat 1)."
                        if is_id
                        else f"{rel_path}: search_block matched {cnt} times (must match exactly once)."
                    )
                    continue
                patched_code = base_content.replace(action.search_block, action.replace_block or "", 1)
            else:
                patched_code = action.replace_block or ""

            last_good = last_good_contents.get(rel_path) if last_good_contents else None
            expected_syms = set(DEF_RE.findall(base_content))
            if last_good:
                expected_syms |= set(DEF_RE.findall(last_good))
            allowed_removals = {
                sym
                for sym in expected_syms
                if re.search(rf"\b{re.escape(sym)}\b", plan_text)
                and any(kw in plan_text.lower() for kw in ("hapus", "remove", "delete", "rename", "ganti nama", "drop"))
            }
            syn_errors = verify_syntax_patch(
                base_content,
                patched_code,
                last_good,
                allowed_removals=allowed_removals,
            )
            if syn_errors:
                syntax_gate_passed = False
                findings.extend(f"{rel_path}: {err}" for err in syn_errors)

    # Compute deterministic QA score
    qa_score = (
        (40.0 if plan_alignment_passed else 15.0)
        + (40.0 if security_passed else 0.0)
        + (20.0 if hygiene_passed else 10.0)
    )
    if not rescan_passed or not syntax_gate_passed:
        qa_score = min(qa_score, 40.0)

    if not security_passed or missing_required or not rescan_passed or not syntax_gate_passed:
        passed = False
        verdict = "changes_requested"
    elif not plan_alignment_passed or not hygiene_passed:
        passed = True
        verdict = "approved_with_warnings"
    else:
        passed = True
        verdict = "approved"
        findings.append(
            "Audit QA lolos: perubahan sesuai rencana, aman dari kebocoran secret, dan diff bersih."
            if is_id
            else "QA audit passed: changes align with plan, no security issues, and clean diff."
        )

    suggested_tests = _generate_test_suggestions(patch_set, plan, task, language=language)

    return QAReviewReport(
        passed=passed,
        verdict=verdict,
        qa_score=qa_score,
        plan_alignment_passed=plan_alignment_passed,
        security_passed=security_passed,
        hygiene_passed=hygiene_passed,
        findings=findings,
        suggested_tests=suggested_tests,
        health_delta=health_delta,
    )
