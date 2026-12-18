from __future__ import annotations

"""
Patch Generator Use Case.

Orchestrates the autonomous AI exploration and patch generation workflow:
1. Validates task existence and status.
2. Transitions task status to 'exploring'.
3. Invokes the selected AI engine to explore the repository and generate a PatchSet.
4. Runs deterministic gates (Sandbox Test + Self-Repair, AST log, QA Gatekeeper,
   Risk Policy Gate, and Safety Guard) via `patch_gates`.
5. Persists patches, transitions task status to 'patch_ready', publishes SSE events,
   and optionally opens an autonomous Draft PR via `patch_pr_runner`.
"""

import asyncio
import inspect
import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable

from app.domain.patch import PatchSet
from app.domain.plan import StandardPlan
from app.domain.project import ProjectAutonomyLevel, ProjectRecord
from app.domain.task import ExecutionMode, TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.gemini_engine import GeminiEngine
from app.infrastructure.ai.openrouter_engine import OpenRouterEngine
from app.infrastructure.ai.sandbox_runner import SandboxTestResult
from app.infrastructure.events.event_bus import task_event_bus
from app.infrastructure.github.adapter import GitHubAdapter
from app.infrastructure.notifications.notifier import notifier
from app.use_cases.patch_context import (
    build_ci_feedback_context,
    build_plan_specification,
    generate_contextual_patch,
)
from app.use_cases.patch_gates import (
    apply_qa_gatekeeper,
    apply_risk_policy_gate,
    apply_safety_guard,
    record_verification_log,
    run_sandbox_gate_with_repair,
)
from app.use_cases.patch_pr_runner import execute_autonomous_pr, notify_patch_ready

if TYPE_CHECKING:
    from app.config import Settings
    from app.use_cases.ports import EventPublisherPort, NotifierPort, RepoHostPort, TaskRepositoryPort

logger = logging.getLogger(__name__)


class TaskNotFoundError(Exception):
    """Raised when task ID does not exist."""


class InvalidTaskStatusError(Exception):
    """Raised when task is not in a valid status to run exploration."""


class ExplorationExecutionError(Exception):
    """Raised when autonomous AI exploration fails."""


class PatchGeneratorUseCase:
    """Orchestrator for the autonomous code exploration & patch generation flow."""

    def __init__(
        self,
        engine_factory: Callable[..., Any] = GeminiEngine,
        github_factory: Callable[..., Any] = GitHubAdapter,
        sandbox_runner: Callable[..., SandboxTestResult] | None = None,
        max_sandbox_repairs: int = 2,
        event_bus: EventPublisherPort | None = None,
        notifier_svc: NotifierPort | None = None,
    ) -> None:
        self._engine_factory = engine_factory
        self._github_factory = github_factory
        self._sandbox_runner = sandbox_runner
        self._max_sandbox_repairs = max(0, max_sandbox_repairs)
        self._event_bus = event_bus
        self._notifier_svc = notifier_svc

    async def execute(
        self,
        task_id: str,
        db: TaskRepositoryPort,
        settings: Settings,
        language: str = "en",
        model_name: str | None = None,
    ) -> tuple[TaskRecord, PatchSet]:
        """Execute the patch generation use case for a given task."""
        task = db.get_task(task_id)
        if not task:
            logger.error("Use Case: Task id=%s not found", task_id)
            raise TaskNotFoundError(f"Task '{task_id}' not found")

        project = None
        if getattr(task, "project_id", None) and hasattr(db, "get_project"):
            project = db.get_project(task.project_id)
        if not isinstance(project, ProjectRecord) and getattr(task, "repo_full_name", None) and hasattr(db, "get_project_by_repo"):
            project = db.get_project_by_repo(task.repo_full_name)

        if (
            getattr(task, "execution_mode", ExecutionMode.PLAN_THEN_PATCH) == ExecutionMode.ANALYSIS_ONLY
            or (isinstance(project, ProjectRecord) and project.autonomy_level == ProjectAutonomyLevel.ANALYSIS_ONLY)
        ):
            logger.warning(
                "Use Case: Task id=%s is blocked by analysis_only policy; skipping patch generation.",
                task_id,
            )
            raise InvalidTaskStatusError(
                f"Task '{task_id}' is restricted to 'analysis_only' mode and cannot generate code patches or PRs."
            )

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
        plan = self._load_plan(db, task_id)
        plan_context, plan_affected_files = build_plan_specification(plan)

        ci_context = build_ci_feedback_context(db, task_id)
        if ci_context:
            plan_context = f"{plan_context}\n\n{ci_context}".strip() if plan_context else ci_context

        logger.info("Use Case: Transitioning task id=%s to 'exploring'", task_id)
        db.update_task_status(task_id, TaskStatus.EXPLORING)
        task = db.get_task(task_id) or task
        event_bus = self._event_bus or task_event_bus
        await event_bus.publish(task_id, "status_changed", {"status": "exploring"})

        completed = False
        github_adapter: RepoHostPort | None = None
        try:
            github_adapter = self._github_factory(
                token=settings.github_personal_access_token,
                repo_full_name=task.repo_full_name,
            )
            engine = self._resolve_engine(settings, github_adapter, model_name)

            logger.info(
                "Use Case: Running AI exploration for task id=%s (engine=%s, language=%s, model=%s)",
                task_id,
                type(engine).__name__,
                language,
                engine.model_name,
            )
            run_kwargs = self._build_run_kwargs(db, engine, language, plan_context, plan_affected_files)
            try:
                patch_set = await asyncio.wait_for(
                    engine.run_exploration(task, **run_kwargs),
                    timeout=270.0,
                )
            except Exception as primary_err:
                if isinstance(primary_err, RuntimeError) and "AI API quota exceeded" in str(primary_err):
                    raise
                # Secondary AI fallback: if OpenRouter/FreePI failed and Gemini key is configured, try GeminiEngine
                gemini_key = getattr(settings, "google_generative_ai_api_key", None)
                if isinstance(engine, OpenRouterEngine) and gemini_key and not gemini_key.startswith("test-"):
                    logger.warning(
                        "Use Case: Primary OpenRouterEngine (%s) failed for task id=%s (%s). Trying GeminiEngine fallback.",
                        engine.model_name,
                        task_id,
                        primary_err,
                    )
                    fallback_engine = self._engine_factory(
                        api_key=gemini_key,
                        github_adapter=github_adapter,
                        model_name=getattr(settings, "gemini_model", None),
                    )
                    fallback_kwargs = self._build_run_kwargs(
                        db, fallback_engine, language, plan_context, plan_affected_files
                    )
                    patch_set = await asyncio.wait_for(
                        fallback_engine.run_exploration(task, **fallback_kwargs),
                        timeout=180.0,
                    )
                else:
                    raise

            workspace_dir = getattr(settings, "sandbox_workspace_dir", None)
            test_command = getattr(settings, "sandbox_test_command", None)
            if self._sandbox_runner is not None or workspace_dir:
                patch_set = await run_sandbox_gate_with_repair(
                    db=db,
                    task=task,
                    engine=engine,
                    run_kwargs=run_kwargs,
                    patch_set=patch_set,
                    workspace_dir=workspace_dir or ".",
                    test_command=test_command,
                    sandbox_runner=self._sandbox_runner,
                    max_sandbox_repairs=self._max_sandbox_repairs,
                )

            updated_task, safety = await self._finalize_and_publish_patch(
                db=db,
                task=task,
                patch_set=patch_set,
                plan=plan,
                settings=settings,
                language=language,
                is_fallback=False,
            )
            completed = True

            if safety.allowed:
                auto_task = await execute_autonomous_pr(
                    db=db,
                    task=updated_task or task,
                    patch_set=patch_set,
                    github_adapter=github_adapter,
                    safety=safety,
                    event_bus=event_bus,
                )
                if auto_task is not None:
                    updated_task = auto_task

            return (updated_task or task, patch_set)

        except Exception as err:
            if isinstance(err, RuntimeError) and "AI API quota exceeded" in str(err):
                logger.error("Use Case: Exploration failed for task id=%s: %s", task_id, err)
                revert_status = TaskStatus.APPROVED if previous_status == TaskStatus.APPROVED else TaskStatus.PENDING
                db.update_task_status(task_id, revert_status)
                completed = True
                await event_bus.publish(
                    task_id,
                    "exploration_failed",
                    {"status": revert_status.value, "error": str(err)},
                )
                raise ExplorationExecutionError(f"Autonomous AI exploration failed: {err}") from err

            logger.warning(
                "Use Case: Live AI exploration unavailable (%s). Synthesizing contextual patch proposal fallback.",
                err,
            )
            self._log_fallback_trigger(db, task.id, err)
            fallback_patch = self._generate_contextual_patch(
                task,
                language=language,
                plan=plan,
                github_adapter=github_adapter,
            )
            err_preview = str(err).strip().replace("\n", " ")[:180]
            fallback_patch.summary = f"[Fallback Mode — AI Patch Gagal: {err_preview}] {fallback_patch.summary}"
            updated_task, _ = await self._finalize_and_publish_patch(
                db=db,
                task=task,
                patch_set=fallback_patch,
                plan=plan,
                settings=settings,
                language=language,
                is_fallback=True,
            )
            completed = True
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
    def _load_plan(db: TaskRepositoryPort, task_id: str) -> StandardPlan | None:
        try:
            maybe_plan = db.get_plan(task_id)
            return maybe_plan if isinstance(maybe_plan, StandardPlan) else None
        except Exception:
            return None

    def _resolve_engine(
        self,
        settings: Settings,
        github_adapter: RepoHostPort,
        model_name: str | None,
    ) -> Any:
        clean_model = (model_name or "").strip() or None
        compat_default = getattr(settings, "openai_compatible_model", "deepseek-v4.1-flash")
        is_openai_compat = bool(
            clean_model
            and (
                clean_model.startswith("deepseek-")
                or clean_model.startswith("freepi/")
                or clean_model == compat_default
            )
        )
        is_openrouter = bool(
            clean_model
            and not is_openai_compat
            and ("/" in clean_model or "openrouter" in clean_model)
        )
        if is_openai_compat:
            compat_key = getattr(settings, "openai_compatible_api_key", None)
            if not compat_key:
                raise ValueError(
                    "FREEPI_API_KEY / OPENAI_COMPATIBLE_API_KEY is not set in backend/.env. "
                    "Please add FREEPI_API_KEY to use DeepSeek / FreePI models."
                )
            resolved_model = (
                clean_model.split("/", 1)[1]
                if clean_model and clean_model.startswith("freepi/")
                else clean_model
            )
            return OpenRouterEngine(
                api_key=compat_key,
                github_adapter=github_adapter,
                model_name=resolved_model,
                base_url=getattr(settings, "openai_compatible_base_url", "https://inference.freepi.ai/v1"),
            )
        if is_openrouter:
            if not settings.openrouter_api_key:
                raise ValueError(
                    "OPENROUTER_API_KEY is not set in backend/.env. "
                    "Please add OPENROUTER_API_KEY to use OpenRouter models."
                )
            return OpenRouterEngine(
                api_key=settings.openrouter_api_key,
                github_adapter=github_adapter,
                model_name=clean_model,
            )
        return self._engine_factory(
            api_key=settings.google_generative_ai_api_key,
            github_adapter=github_adapter,
            model_name=clean_model or getattr(settings, "gemini_model", None),
        )

    @staticmethod
    def _build_run_kwargs(
        db: TaskRepositoryPort,
        engine: Any,
        language: str,
        plan_context: str | None,
        plan_affected_files: list[str] | None,
    ) -> dict[str, Any]:
        run_kwargs: dict[str, Any] = {"db": db, "language": language}
        if not (plan_context or plan_affected_files):
            return run_kwargs

        accepts_plan = isinstance(engine, (GeminiEngine, OpenRouterEngine))
        if not accepts_plan:
            target_fn = getattr(engine.run_exploration, "side_effect", None) or engine.run_exploration
            try:
                sig = inspect.signature(target_fn)
                accepts_plan = "plan_context" in sig.parameters
            except (ValueError, TypeError):
                accepts_plan = False

        if accepts_plan:
            run_kwargs["plan_context"] = plan_context
            run_kwargs["plan_affected_files"] = plan_affected_files
        return run_kwargs

    async def _finalize_and_publish_patch(
        self,
        db: TaskRepositoryPort,
        task: TaskRecord,
        patch_set: PatchSet,
        plan: StandardPlan | None,
        settings: Settings,
        language: str,
        is_fallback: bool,
    ) -> tuple[TaskRecord | None, Any]:
        label = "fallback patches" if is_fallback else "patches"
        logger.info("Use Case: Persisting %d %s for task id=%s", len(patch_set.actions), label, task.id)
        db.save_patches(patch_set.actions, task.id)
        record_verification_log(db, task.id, patch_set)
        qa_report = apply_qa_gatekeeper(db, task, patch_set, plan, language, is_fallback=is_fallback)
        policy = apply_risk_policy_gate(db, task, patch_set)
        safety = apply_safety_guard(db, task, patch_set, policy, settings)

        status_kwargs: dict[str, Any] = {}
        if patch_set.summary:
            status_kwargs["summary"] = patch_set.summary
        if patch_set.confidence_score is not None:
            status_kwargs["confidence_score"] = patch_set.confidence_score
        if patch_set.verification_details is not None:
            status_kwargs["verification_breakdown"] = patch_set.verification_details

        updated_task = db.update_task_status(task.id, TaskStatus.PATCH_READY, **status_kwargs)
        suffix = " (via fallback, QA verdict=%s)" if is_fallback else " (QA verdict=%s)"
        logger.info("Use Case: Task id=%s is now 'patch_ready'" + suffix, task.id, qa_report.verdict)

        event_payload: dict[str, Any] = {
            "status": "patch_ready",
            "task_id": task.id,
            "patches_count": len(patch_set.actions),
            "summary": patch_set.summary,
            "confidence_score": patch_set.confidence_score,
            "qa_verdict": qa_report.verdict,
            "qa_score": qa_report.qa_score,
        }
        if not is_fallback:
            event_payload.update(
                {
                    "policy_decision": policy.decision,
                    "risk_level": policy.risk_level,
                    "safety_allowed": safety.allowed,
                    "safety_halted_by": safety.halted_by,
                }
            )

        event_bus = self._event_bus or task_event_bus
        await event_bus.publish(task.id, "patch_ready", event_payload)
        await notify_patch_ready(task, patch_set, qa_report, self._notifier_svc or notifier)
        return updated_task, safety

    @staticmethod
    def _log_fallback_trigger(db: TaskRepositoryPort, task_id: str, err: Exception) -> None:
        try:
            db.append_log(
                TaskLogEntry(
                    task_id=task_id,
                    step_number=98,
                    tool_name="patch_fallback",
                    tool_input={"error_type": type(err).__name__},
                    tool_output=f"Live AI exploration fallback triggered: {str(err)[:300]}",
                    created_at=datetime.now(timezone.utc),
                )
            )
        except Exception:
            pass

    @staticmethod
    def _apply_risk_policy_gate(
        db: TaskRepositoryPort,
        task: TaskRecord,
        patch_set: PatchSet,
    ) -> Any:
        return apply_risk_policy_gate(db, task, patch_set)

    @staticmethod
    def _generate_contextual_patch(
        task: TaskRecord,
        language: str = "id",
        plan: StandardPlan | None = None,
        github_adapter: RepoHostPort | None = None,
    ) -> PatchSet:
        return generate_contextual_patch(
            task=task,
            language=language,
            plan=plan,
            github_adapter=github_adapter,
        )
