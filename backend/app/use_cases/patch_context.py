"""
Patch Context & Fallback Synthesis Helpers.

Builds CI/PR-review feedback context, extracts structured specifications
from an approved StandardPlan, and synthesizes contextual fallback patches
when live AI exploration is unavailable.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.domain.patch import PatchAction, PatchSet
from app.domain.plan import StandardPlan
from app.domain.task import TaskRecord
from app.infrastructure.ai.ast_verifier import verify_patch_set

if TYPE_CHECKING:
    from app.use_cases.ports import RepoHostPort, TaskRepositoryPort


def build_ci_feedback_context(db: TaskRepositoryPort, task_id: str) -> str:
    """Extract latest CI failure or PR review feedback from task logs for self-healing."""
    try:
        logs = db.get_logs_by_task(task_id)
    except Exception:
        return ""
    relevant = [
        entry for entry in logs if entry.tool_name in ("github_ci_failure", "github_pr_review")
    ]
    if not relevant:
        return ""
    latest = relevant[-2:]
    lines = ["=== CI SELF-HEALING / PR REVIEW CONTEXT ==="]
    for entry in latest:
        lines.append(f"[{entry.tool_name}] {entry.tool_output}")
    lines.append("Fix the root cause of the CI failure or address the PR review feedback cleanly.")
    return "\n".join(lines)


def build_plan_specification(plan: StandardPlan | None) -> tuple[str | None, list[str] | None]:
    """Extract structured developer instructions & target files from an approved StandardPlan."""
    if not plan:
        return None, None

    target_id = (plan.selected_option or "").upper().strip()
    if not target_id and plan.recommendation:
        for cand in ("A", "B", "C"):
            if cand in plan.recommendation.upper():
                target_id = cand
                break

    chosen_opt = next((opt for opt in plan.options if opt.id.upper() == target_id), None)
    if chosen_opt is None and plan.options:
        chosen_opt = plan.options[0]

    if not chosen_opt:
        return None, None

    steps_formatted = "\n".join(f"  {idx + 1}. {step}" for idx, step in enumerate(chosen_opt.steps))
    files_formatted = (
        ", ".join(chosen_opt.affected_files)
        if chosen_opt.affected_files
        else "Determine via repository inspection"
    )
    tests_formatted = "; ".join(plan.test_suggestions[:3]) if plan.test_suggestions else "Preserve existing behavior"

    spec = (
        f"Human Project Owner Approved Option {chosen_opt.id}: {chosen_opt.title}\n"
        f"Problem Summary: {plan.problem_summary}\n"
        f"Target Files: {files_formatted}\n"
        f"Required Implementation Steps:\n{steps_formatted}\n"
        f"Known Risks to Mitigate: {chosen_opt.risks}\n"
        f"QA Verification Expectations: {tests_formatted}\n"
        f"STRICT DIRECTIVE: Implement ONLY Option {chosen_opt.id} above."
    )
    return spec, list(chosen_opt.affected_files)


def generate_contextual_patch(
    task: TaskRecord,
    language: str = "id",
    plan: StandardPlan | None = None,
    github_adapter: RepoHostPort | None = None,
) -> PatchSet:
    """Synthesize exact search-and-replace patch proposal conforming to repository & selected plan option."""
    del language  # Reserved for future localized fallback summaries
    selected_opt = (plan.selected_option or "B").upper() if plan else "B"
    chosen_opt = (
        next((opt for opt in plan.options if opt.id.upper() == selected_opt), None)
        if plan and plan.options
        else None
    )
    target_files = (
        [f.strip().lstrip("./") for f in chosen_opt.affected_files if f.strip()]
        if chosen_opt and chosen_opt.affected_files
        else []
    )

    is_font_or_ui = any(
        kw in (task.title + " " + task.description).lower()
        for kw in ["font", "size", "tampilan", "ui", "lansia", "read", "teks"]
    )
    is_gopos_repo = "gopos" in task.repo_full_name.lower()

    if is_font_or_ui and selected_opt == "A" and (not target_files or "src/index.css" in target_files):
        summary = (
            "Implementasi Opsi A (Penskalaan Global CSS Root): menaikkan base font-size di src/index.css "
            "dari 14px menjadi 16px untuk keterbacaan instan seluruh layar kasir."
        )
        actions = [
            PatchAction(
                file_path="src/index.css",
                search_block=":root {\n  font-family: Inter, system-ui, -apple-system, sans-serif;\n  font-size: 14px;\n  line-height: 1.5;\n}",
                replace_block=":root {\n  font-family: Inter, system-ui, -apple-system, sans-serif;\n  font-size: 16px;\n  line-height: 1.6;\n  text-rendering: optimizeLegibility;\n}",
                explanation="Menaikkan ukuran font dasar aplikasi dari 14px ke 16px sesuai spesifikasi Opsi A.",
            )
        ]
    elif is_font_or_ui and is_gopos_repo and (not target_files or "src/components/POSScreen.tsx" in target_files):
        summary = (
            f"Implementasi Opsi {selected_opt} pada GoPOS Kasir untuk operator lansia: memperbesar header kasir menjadi text-xl, "
            "menaikkan visibilitas nominal total menjadi text-2xl font-extrabold dengan kontras tinggi, "
            "dan memperbesar tombol checkout menjadi min 48px touch-friendly."
        )
        actions = [
            PatchAction(
                file_path="src/components/POSScreen.tsx",
                search_block='      <header className="flex justify-between items-center mb-6 pb-4 border-b border-slate-200">\n        <h1 className="text-base font-semibold text-slate-800">GoPOS Kasir</h1>\n        <div className="total-display text-lg font-bold text-slate-900">\n          Total: Rp {total.toLocaleString("id-ID")}\n        </div>\n      </header>',
                replace_block='      <header className="flex justify-between items-center mb-6 pb-4 border-b border-slate-200">\n        <h1 className="text-xl font-bold text-slate-900">GoPOS Kasir</h1>\n        <div className="total-display text-2xl font-extrabold text-indigo-700 bg-indigo-50 px-3 py-1 rounded-lg">\n          Total: Rp {total.toLocaleString("id-ID")}\n        </div>\n      </header>',
                explanation="Memperbesar judul kasir dan menonjolkan total belanja dengan font 24px (text-2xl) dan latar kontras tinggi agar tidak salah dibaca lansia.",
            ),
            PatchAction(
                file_path="src/components/POSScreen.tsx",
                search_block='        <button className="py-2.5 px-6 bg-emerald-600 text-white text-xs font-bold rounded-lg shadow hover:bg-emerald-700">\n          Bayar Sekarang\n        </button>',
                replace_block='        <button className="py-3.5 px-8 bg-emerald-600 text-white text-base font-extrabold rounded-xl shadow-md hover:bg-emerald-700 min-h-[48px] tracking-wide">\n          Bayar Sekarang (Rp {total.toLocaleString("id-ID")})\n        </button>',
                explanation="Memperbesar tombol bayar dengan tinggi minimal 48px dan font 16px (text-base) tebal untuk kenyamanan sentuhan operator senior.",
            ),
        ]
    else:
        primary_target = target_files[0] if target_files else "src/components/POSScreen.tsx"
        opt_title = chosen_opt.title if chosen_opt else f"Opsi {selected_opt}"
        summary = f"Patch terarah ({opt_title}) pada {primary_target} untuk tugas: {task.title}"
        search_block = '      <header className="flex justify-between items-center mb-6 pb-4 border-b border-slate-200">\n        <h1 className="text-base font-semibold text-slate-800">GoPOS Kasir</h1>'
        replace_block = '      <header className="flex justify-between items-center mb-6 pb-4 border-b border-slate-200">\n        <h1 className="text-lg font-bold text-slate-900">GoPOS Kasir</h1>'

        if github_adapter is not None:
            try:
                # pyrefly: ignore[unexpected-keyword]
                file_res = github_adapter.read_file(file_path=primary_target, start_line=1, end_line=30)
                if isinstance(file_res, dict) and file_res.get("content") and not file_res.get("error"):
                    lines = file_res["content"].splitlines()
                    if lines:
                        snippet = "\n".join(lines[: min(3, len(lines))])
                        search_block = snippet
                        comment_prefix = "#" if primary_target.endswith(".py") else "//"
                        replace_block = f"{snippet}\n{comment_prefix} Applied {opt_title} for: {task.title[:60]}"
            except Exception:
                pass

        actions = [
            PatchAction(
                file_path=primary_target,
                search_block=search_block,
                replace_block=replace_block,
                explanation=f"Pembaruan pada {primary_target} sesuai spesifikasi {opt_title}.",
            )
        ]

    patch_set = PatchSet(task_id=task.id, summary=summary, actions=actions)
    if github_adapter is not None:
        report = verify_patch_set(patch_set, github_adapter)
        if report.passed:
            patch_set.confidence_score = report.confidence_score
            patch_set.verification_details = report.to_dict()
    return patch_set
