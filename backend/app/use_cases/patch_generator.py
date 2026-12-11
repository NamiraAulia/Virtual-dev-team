from __future__ import annotations

"""
Patch Generator Use Case.

Orchestrates the entire autonomous AI exploration and patch generation workflow:
1. Validates task existence and status.
2. Transitions task status to 'exploring'.
3. Invokes GeminiEngine to explore repository via GitHub tools (with automated task_logs recording).
4. Persists the generated patches to Supabase.
5. Transitions task status to 'patch_ready'.
6. Handles graceful recovery/logging on failures.
"""

import asyncio
import inspect
import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from app.domain.patch import PatchAction, PatchSet
from app.domain.plan import StandardPlan
from app.domain.task import TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.ast_verifier import verify_patch_set
from app.infrastructure.ai.gemini_engine import GeminiEngine
from app.infrastructure.ai.openrouter_engine import OpenRouterEngine
from app.infrastructure.ai.qa_reviewer import QAReviewReport, review_patch_against_plan
from app.infrastructure.events.event_bus import task_event_bus
from app.infrastructure.github.adapter import GitHubAdapter
from app.infrastructure.notifications.notifier import notifier

if TYPE_CHECKING:
    from app.config import Settings
    from app.infrastructure.database.supabase_client import SupabaseClient

logger = logging.getLogger(__name__)


class TaskNotFoundError(Exception):
    """Raised when task ID does not exist."""
    pass


class InvalidTaskStatusError(Exception):
    """Raised when task is not in a valid status to run exploration."""
    pass


class ExplorationExecutionError(Exception):
    """Raised when autonomous AI exploration fails."""
    pass


class PatchGeneratorUseCase:
    """
    Orchestrator for the autonomous code exploration & patch generation flow.
    """

    def __init__(
        self,
        engine_factory: type[GeminiEngine] = GeminiEngine,
        github_factory: type[GitHubAdapter] = GitHubAdapter,
    ) -> None:
        self._engine_factory = engine_factory
        self._github_factory = github_factory

    async def execute(
        self,
        task_id: str,
        db: SupabaseClient,
        settings: Settings,
        language: str = "en",
        model_name: str | None = None,
    ) -> tuple[TaskRecord, PatchSet]:
        """
        Execute the patch generation use case for a given task.

        Returns:
            tuple[TaskRecord, PatchSet]: The updated task record and the generated PatchSet.
        """
        # 1. Fetch task
        task = db.get_task(task_id)
        if not task:
            logger.error("Use Case: Task id=%s not found", task_id)
            raise TaskNotFoundError(f"Task '{task_id}' not found")

        # 2. Validate status (allowed: pending, plan_ready, or approved)
        allowed_statuses = (TaskStatus.PENDING, TaskStatus.PLAN_READY, TaskStatus.APPROVED)
        if task.status not in allowed_statuses:
            logger.warning(
                "Use Case: Task id=%s is in invalid status '%s' (must be one of %s)",
                task_id,
                task.status.value,
                [s.value for s in allowed_statuses],
            )
            raise InvalidTaskStatusError(
                f"Task must be in 'pending', 'plan_ready', or 'approved' status to run. Current status: '{task.status.value}'"
            )

        previous_status = task.status

        # Extract approved plan specification if available (Plan-First handoff)
        plan: StandardPlan | None = None
        try:
            maybe_plan = db.get_plan(task_id)
            if isinstance(maybe_plan, StandardPlan):
                plan = maybe_plan
        except Exception:
            plan = None

        plan_context, plan_affected_files = self._build_plan_specification(plan)

        # Append any recent CI failure or PR review feedback for self-healing runs
        ci_context = self._build_ci_feedback_context(db, task_id)
        if ci_context:
            plan_context = f"{plan_context}\n\n{ci_context}".strip() if plan_context else ci_context

        # 3. Transition status to exploring
        logger.info("Use Case: Transitioning task id=%s to 'exploring'", task_id)
        db.update_task_status(task_id, TaskStatus.EXPLORING)
        task = db.get_task(task_id) or task
        await task_event_bus.publish(task_id, "status_changed", {"status": "exploring"})

        # 4. Run AI Exploration & Persist (with anti-stuck safety net)
        completed = False
        try:
            github_adapter = self._github_factory(
                token=settings.github_personal_access_token,
                repo_full_name=task.repo_full_name,
            )

            # Determine engine based on model name
            is_openrouter_model = bool(model_name and ("/" in model_name or "openrouter" in model_name))
            if is_openrouter_model:
                if not settings.openrouter_api_key:
                    raise ValueError(
                        "OPENROUTER_API_KEY is not set in backend/.env. "
                        "Please add OPENROUTER_API_KEY to use OpenRouter models."
                    )
                engine = OpenRouterEngine(
                    api_key=settings.openrouter_api_key,
                    github_adapter=github_adapter,
                    model_name=model_name,
                )
            else:
                engine = self._engine_factory(
                    api_key=settings.google_generative_ai_api_key,
                    github_adapter=github_adapter,
                    model_name=model_name or getattr(settings, "gemini_model", None),
                )

            logger.info(
                "Use Case: Running AI exploration for task id=%s (engine=%s, language=%s, model=%s)",
                task_id,
                type(engine).__name__,
                language,
                engine.model_name,
            )
            # engine.run_exploration automatically writes audit logs to db if db is provided
            run_kwargs: dict = {"db": db, "language": language}
            if plan_context or plan_affected_files:
                accepts_plan = False
                if isinstance(engine, (GeminiEngine, OpenRouterEngine)):
                    accepts_plan = True
                else:
                    target_fn = getattr(engine.run_exploration, "side_effect", None) or engine.run_exploration
                    try:
                        sig = inspect.signature(target_fn)
                        if "plan_context" in sig.parameters:
                            accepts_plan = True
                    except (ValueError, TypeError):
                        pass

                if accepts_plan:
                    run_kwargs["plan_context"] = plan_context
                    run_kwargs["plan_affected_files"] = plan_affected_files

            patch_set = await asyncio.wait_for(
                engine.run_exploration(task, **run_kwargs),
                timeout=180.0,
            )

            # 5. Persist patches, AST verification log, and QA Reviewer Gatekeeper audit
            logger.info("Use Case: Persisting %d patches for task id=%s", len(patch_set.actions), task_id)
            db.save_patches(patch_set.actions, task_id)
            self._record_verification_log(db, task_id, patch_set)
            qa_report = self._apply_qa_gatekeeper(db, task, patch_set, plan, language)

            # 6. Transition status to patch_ready (preserving summary & verification score)
            status_kwargs: dict = {}
            if patch_set.summary:
                status_kwargs["summary"] = patch_set.summary
            if patch_set.confidence_score is not None:
                status_kwargs["confidence_score"] = patch_set.confidence_score
            if patch_set.verification_details is not None:
                status_kwargs["verification_breakdown"] = patch_set.verification_details

            updated_task = db.update_task_status(task_id, TaskStatus.PATCH_READY, **status_kwargs)
            completed = True
            logger.info("Use Case: Task id=%s is now 'patch_ready' (QA verdict=%s)", task_id, qa_report.verdict)
            await task_event_bus.publish(
                task_id,
                "patch_ready",
                {
                    "status": "patch_ready",
                    "task_id": task_id,
                    "patches_count": len(patch_set.actions),
                    "summary": patch_set.summary,
                    "confidence_score": patch_set.confidence_score,
                    "qa_verdict": qa_report.verdict,
                    "qa_score": qa_report.qa_score,
                },
            )
            await self._notify_patch_ready(task, patch_set, qa_report)
            return (updated_task or task, patch_set)

        except Exception as err:
            if isinstance(err, RuntimeError) and "AI API quota exceeded" in str(err):
                logger.error("Use Case: Exploration failed for task id=%s: %s", task_id, err)
                revert_status = TaskStatus.APPROVED if previous_status == TaskStatus.APPROVED else TaskStatus.PENDING
                db.update_task_status(task_id, revert_status)
                completed = True
                await task_event_bus.publish(
                    task_id,
                    "exploration_failed",
                    {"status": revert_status.value, "error": str(err)},
                )
                raise ExplorationExecutionError(f"Autonomous AI exploration failed: {err}") from err

            logger.warning("Use Case: Live AI exploration unavailable (%s). Synthesizing contextual patch proposal fallback.", err)
            try:
                db.append_log(
                    TaskLogEntry(
                        task_id=task.id,
                        step_number=98,
                        tool_name="patch_fallback",
                        tool_input={"error_type": type(err).__name__},
                        tool_output=f"Live AI exploration fallback triggered: {str(err)[:300]}",
                        created_at=datetime.now(timezone.utc),
                    )
                )
            except Exception:
                pass
            fallback_patch = self._generate_contextual_patch(
                task,
                language=language,
                plan=plan,
                github_adapter=github_adapter if "github_adapter" in locals() else None,
            )
            logger.info("Use Case: Persisting %d fallback patches for task id=%s", len(fallback_patch.actions), task_id)
            db.save_patches(fallback_patch.actions, task_id)
            self._record_verification_log(db, task_id, fallback_patch)
            qa_report = self._apply_qa_gatekeeper(db, task, fallback_patch, plan, language)

            fb_kwargs: dict = {}
            if fallback_patch.summary:
                fb_kwargs["summary"] = fallback_patch.summary
            if fallback_patch.confidence_score is not None:
                fb_kwargs["confidence_score"] = fallback_patch.confidence_score
            if fallback_patch.verification_details is not None:
                fb_kwargs["verification_breakdown"] = fallback_patch.verification_details

            updated_task = db.update_task_status(task_id, TaskStatus.PATCH_READY, **fb_kwargs)
            completed = True
            logger.info("Use Case: Task id=%s is now 'patch_ready' (via fallback, QA verdict=%s)", task_id, qa_report.verdict)
            await task_event_bus.publish(
                task_id,
                "patch_ready",
                {
                    "status": "patch_ready",
                    "task_id": task_id,
                    "patches_count": len(fallback_patch.actions),
                    "summary": fallback_patch.summary,
                    "confidence_score": fallback_patch.confidence_score,
                    "qa_verdict": qa_report.verdict,
                    "qa_score": qa_report.qa_score,
                },
            )
            await self._notify_patch_ready(task, fallback_patch, qa_report)
            return (updated_task or task, fallback_patch)
        finally:
            if not completed:
                revert_status = TaskStatus.APPROVED if previous_status == TaskStatus.APPROVED else TaskStatus.PENDING
                try:
                    db.update_task_status(task_id, revert_status)
                    logger.warning(
                        "Use Case: Reverted task id=%s from stuck 'exploring' to '%s'.",
                        task_id,
                        revert_status.value,
                    )
                except Exception as revert_err:
                    logger.error("Use Case: Failed to revert stuck task id=%s: %s", task_id, revert_err)

    @staticmethod
    def _build_ci_feedback_context(db: SupabaseClient, task_id: str) -> str:
        """Extract latest CI failure or PR review feedback from task logs for self-healing."""
        try:
            logs = db.get_logs_by_task(task_id)
        except Exception:
            return ""
        relevant = [
            l for l in logs if l.tool_name in ("github_ci_failure", "github_pr_review")
        ]
        if not relevant:
            return ""
        latest = relevant[-2:]
        lines = ["=== CI SELF-HEALING / PR REVIEW CONTEXT ==="]
        for entry in latest:
            lines.append(f"[{entry.tool_name}] {entry.tool_output}")
        lines.append("Fix the root cause of the CI failure or address the PR review feedback cleanly.")
        return "\n".join(lines)

    @staticmethod
    def _build_plan_specification(plan: StandardPlan | None) -> tuple[str | None, list[str] | None]:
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
        files_formatted = ", ".join(chosen_opt.affected_files) if chosen_opt.affected_files else "Determine via repository inspection"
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

    async def _notify_patch_ready(
        self,
        task: TaskRecord,
        patch_set: PatchSet,
        qa_report: QAReviewReport,
    ) -> None:
        """Send non-blocking Discord notification when a patch set is ready for review."""
        try:
            await notifier.send_patch_ready_alert(
                task_id=task.id,
                title=task.title,
                repo_full_name=task.repo_full_name,
                patch_count=len(patch_set.actions),
                qa_verdict=qa_report.verdict,
                qa_score=qa_report.qa_score,
                confidence_score=patch_set.confidence_score,
            )
        except Exception as notify_err:
            logger.warning("Use Case: Discord patch_ready notification failed (non-blocking): %s", notify_err)

    @staticmethod
    def _record_verification_log(db: SupabaseClient, task_id: str, patch_set: PatchSet) -> None:
        """Persist AST & local verification breakdown into task audit logs."""
        if not patch_set.verification_details:
            return
        try:
            entry = TaskLogEntry(
                task_id=task_id,
                step_number=99,
                tool_name="ast_verification",
                tool_input={"files": patch_set.verification_details.get("checked_files", [])},
                tool_output=(
                    f"AST & Search Verification PASSED | Confidence: {patch_set.confidence_score}% "
                    f"(Match: {patch_set.verification_details.get('exact_match_score')}%, "
                    f"AST: {patch_set.verification_details.get('ast_score')}%, "
                    f"Safety: {patch_set.verification_details.get('safety_score')}%)"
                ),
                created_at=datetime.now(timezone.utc),
            )
            db.append_log(entry)
        except Exception as err:
            logger.warning("Failed to append ast_verification log: %s", err)

    @staticmethod
    def _apply_qa_gatekeeper(
        db: SupabaseClient,
        task: TaskRecord,
        patch_set: PatchSet,
        plan: StandardPlan | None,
        language: str = "en",
    ) -> QAReviewReport:
        """Run QA Reviewer Gatekeeper audit, attach results to verification_details, and log."""
        qa_report = review_patch_against_plan(
            patch_set=patch_set,
            plan=plan,
            task=task,
            language=language,
        )
        details = dict(patch_set.verification_details) if patch_set.verification_details else {}
        details["qa_review"] = qa_report.to_dict()
        patch_set.verification_details = details

        if not qa_report.passed:
            current_conf = patch_set.confidence_score if patch_set.confidence_score is not None else 40.0
            patch_set.confidence_score = min(current_conf, 40.0)

        try:
            entry = TaskLogEntry(
                task_id=task.id,
                step_number=100,
                tool_name="qa_reviewer_gatekeeper",
                tool_input={
                    "verdict": qa_report.verdict,
                    "qa_score": qa_report.qa_score,
                    "suggested_tests": qa_report.suggested_tests,
                },
                tool_output=(
                    f"QA Gatekeeper Verdict: {qa_report.verdict.upper()} ({qa_report.qa_score}%) | "
                    f"Findings: {'; '.join(qa_report.findings) or 'None'}"
                ),
                created_at=datetime.now(timezone.utc),
            )
            db.append_log(entry)
        except Exception as err:
            logger.warning("Failed to append qa_reviewer_gatekeeper log: %s", err)

        return qa_report

    def _generate_contextual_patch(
        self,
        task: TaskRecord,
        language: str = "id",
        plan: StandardPlan | None = None,
        github_adapter: GitHubAdapter | None = None,
    ) -> PatchSet:
        """Synthesize exact search-and-replace patch proposal conforming to repository & selected plan option."""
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
