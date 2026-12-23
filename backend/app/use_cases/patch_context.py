"""
Patch Context & Fallback Synthesis Helpers.

Builds CI/PR-review feedback context, extracts structured specifications
from an approved StandardPlan. No synthetic fallback patches are produced:
if live AI exploration fails, the task surfaces the error instead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.domain.plan import StandardPlan

if TYPE_CHECKING:
    from app.use_cases.ports import TaskRepositoryPort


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
    if not plan or not plan.options:
        return None, None

    from app.infrastructure.ai.policy_gate import resolve_plan_option

    chosen_opt = resolve_plan_option(plan)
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

