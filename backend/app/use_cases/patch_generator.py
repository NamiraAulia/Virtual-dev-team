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
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from app.domain.patch import PatchAction, PatchSet
from app.domain.plan import StandardPlan
from app.domain.project import ProjectAutonomyLevel, ProjectRecord
from app.domain.task import ExecutionMode, TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.engine_common import verify_patch_set_locally
from app.infrastructure.ai.gemini_engine import GeminiEngine
from app.infrastructure.ai.openrouter_engine import OpenRouterEngine
from app.infrastructure.ai.sandbox_runner import SandboxTestResult
from app.infrastructure.events.event_bus import task_event_bus
from app.infrastructure.github.adapter import GitHubAdapter
from app.infrastructure.notifications.notifier import notifier
from app.use_cases.patch_context import (
    build_ci_feedback_context,
    build_plan_specification,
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


class ExplorationExecutionError(RuntimeError):
    """Raised when autonomous AI exploration fails."""


def _resolve_targeted_test_command(
    patch_set: PatchSet,
    workspace_dir: str | None,
    configured_cmd: str | None,
) -> list[str] | None:
    """Select relevant unittest files for patched modules to avoid 30s full-suite timeouts."""
    if configured_cmd:
        return configured_cmd.split()
    if not workspace_dir:
        return None
    root = Path(workspace_dir)
    tests_dir = root / "backend" / "tests" if (root / "backend" / "tests").is_dir() else (root / "tests")
    if not tests_dir.is_dir():
        return None

    matched: list[str] = []
    for action in patch_set.actions:
        p = Path(action.file_path)
        stem = p.stem
        if p.name.startswith("test_") and (tests_dir / p.name).is_file():
            rel = f"tests/{p.name}" if tests_dir.parent.name == "backend" else str(tests_dir / p.name)
            if rel not in matched:
                matched.append(rel)
            continue
        for candidate in sorted(tests_dir.glob("test_*.py")):
            if stem and (stem in candidate.stem or candidate.stem.removeprefix("test_") in stem):
                rel = f"tests/{candidate.name}" if tests_dir.parent.name == "backend" else candidate.name
                if rel not in matched:
                    matched.append(rel)

    if not matched:
        # Content-level fallback: find test files that import or reference the patched module stem
        stems = [Path(a.file_path).stem for a in patch_set.actions if Path(a.file_path).stem]
        for candidate in sorted(tests_dir.glob("test_*.py")):
            try:
                text = candidate.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if any(s in text for s in stems):
                rel = f"tests/{candidate.name}" if tests_dir.parent.name == "backend" else candidate.name
                if rel not in matched:
                    matched.append(rel)

    if not matched:
        has_py = any(Path(a.file_path).suffix == ".py" for a in patch_set.actions)
        if not has_py:
            has_frontend = any(
                a.file_path.replace("\\", "/").startswith("frontend/")
                and Path(a.file_path).suffix in {".ts", ".tsx", ".js", ".jsx", ".css"}
                for a in patch_set.actions
            )
            if (
                has_frontend
                and (root / "frontend" / "node_modules").is_dir()
                and shutil.which("npm")
            ):
                return ["npm", "--prefix", "frontend", "run", "build"]
            return [sys.executable, "-c", "print('No Python files modified; skipping Python unittest suite.')"]
        return None
    return [sys.executable, "-m", "unittest", *matched[:5]]


class PatchGeneratorUseCase:
    """Orchestrator for the autonomous code exploration & patch generation flow."""

    def __init__(
        self,
        engine_factory: Callable[..., Any] = GeminiEngine,
        github_factory: Callable[..., Any] = GitHubAdapter,
        sandbox_runner: Callable[..., SandboxTestResult] | None = None,
        max_sandbox_repairs: int = 1,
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
            raw_workspace_dir = getattr(settings, "sandbox_workspace_dir", None)
            workspace_dir = raw_workspace_dir if isinstance(raw_workspace_dir, str) else None
            gh_kwargs: dict[str, Any] = {
                "token": settings.github_personal_access_token,
                "repo_full_name": task.repo_full_name,
            }
            if workspace_dir and self._github_factory is GitHubAdapter:
                gh_kwargs["local_workspace_dir"] = workspace_dir
            github_adapter = self._github_factory(**gh_kwargs)

            # $0-token pre-run revalidation before generating a patch on stale/false-positive tasks
            from app.use_cases.task_revalidator import mark_task_stale_and_log, revalidate_static_task_issue

            is_valid_issue, stale_reason = await asyncio.to_thread(
                revalidate_static_task_issue, task, github_adapter, language
            )
            if not is_valid_issue and stale_reason:
                logger.info("Use Case: Closing stale/false-positive task id=%s before patch: %s", task.id, stale_reason)
                closed_task = mark_task_stale_and_log(db, task, stale_reason)
                completed = True
                await event_bus.publish(
                    task_id,
                    "status_changed",
                    {"status": TaskStatus.REJECTED.value, "summary": stale_reason},
                )
                raise InvalidTaskStatusError(stale_reason)
            plan_context, plan_affected_files, last_good_contents = self._prepare_syntax_error_context(
                task=task,
                github_adapter=github_adapter,
                workspace_dir=workspace_dir,
                plan_context=plan_context,
                plan_affected_files=plan_affected_files,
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
                    timeout=120.0,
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
                        timeout=90.0,
                    )
                    engine = fallback_engine
                    run_kwargs = fallback_kwargs
                else:
                    raise

            raw_test_command = getattr(settings, "sandbox_test_command", None)
            configured_cmd = raw_test_command if isinstance(raw_test_command, str) else None
            sandbox_enabled = self._sandbox_runner is not None or bool(workspace_dir)
            max_gate_repairs = min(2, max(0, self._max_sandbox_repairs))
            repair_kwargs = dict(run_kwargs)
            qa_report = None

            for attempt in range(max_gate_repairs + 1):
                sandbox_passed = True
                sandbox_timed_out = False
                sandbox_feedback = ""
                if sandbox_enabled:
                    test_command = _resolve_targeted_test_command(patch_set, workspace_dir, configured_cmd)
                    patch_set = await run_sandbox_gate_with_repair(
                        db=db,
                        task=task,
                        engine=engine,
                        run_kwargs=repair_kwargs,
                        patch_set=patch_set,
                        workspace_dir=workspace_dir or ".",
                        test_command=test_command,
                        sandbox_runner=self._sandbox_runner,
                        max_sandbox_repairs=0,
                    )
                    details = dict(patch_set.verification_details) if patch_set.verification_details else {}
                    details["sandbox_repair_attempts"] = attempt
                    patch_set.verification_details = details
                    sb_info = details.get("sandbox_test") or {}
                    sandbox_passed = bool(sb_info.get("passed", True))
                    sandbox_timed_out = sb_info.get("stage") == "timeout" or sb_info.get("status") == "timeout"
                    if not sandbox_passed and not sandbox_timed_out:
                        sandbox_feedback = (
                            f"=== SANDBOX TEST FAILURE (Attempt {attempt + 1}) ===\n"
                            f"Stage: {sb_info.get('stage')} | Exit Code: {sb_info.get('exit_code')}\n"
                            f"Error Output:\n{sb_info.get('error_summary') or 'Sandbox test failed.'}"
                        )

                qa_report = apply_qa_gatekeeper(
                    db,
                    task,
                    patch_set,
                    plan,
                    language,
                    is_fallback=False,
                    workspace_dir=workspace_dir,
                    last_good_contents=last_good_contents,
                )

                if sandbox_passed and qa_report.passed:
                    break

                if (sandbox_timed_out and qa_report.passed) or attempt >= max_gate_repairs:
                    if not sandbox_passed:
                        current_conf = patch_set.confidence_score if patch_set.confidence_score is not None else 35.0
                        patch_set.confidence_score = min(current_conf, 35.0)
                    details = dict(patch_set.verification_details) if patch_set.verification_details else {}
                    details["final_gate_status"] = "needs_review"
                    patch_set.verification_details = details
                    break

                qa_feedback = ""
                if not qa_report.passed:
                    findings_txt = "\n".join(f"- {f}" for f in qa_report.findings)
                    qa_feedback = (
                        f"=== QA GATEKEEPER REJECTION (Attempt {attempt + 1}) ===\n"
                        f"Verdict: {qa_report.verdict} (Score: {qa_report.qa_score})\n"
                        f"Findings:\n{findings_txt}"
                    )

                combined_feedback = "\n\n".join(part for part in (sandbox_feedback, qa_feedback) if part)
                existing_ctx = repair_kwargs.get("plan_context") or ""
                repair_kwargs["plan_context"] = (
                    f"{existing_ctx}\n\n{combined_feedback}\nFix ALL issues above before returning the final PatchSet."
                ).strip()
                if isinstance(engine, (GeminiEngine, OpenRouterEngine)):
                    repair_kwargs["max_tool_rounds"] = 1
                logger.info(
                    "Use Case: Task id=%s triggering unified gate self-repair (%d/%d)...",
                    task.id,
                    attempt + 1,
                    max_gate_repairs,
                )
                patch_set = await asyncio.wait_for(
                    engine.run_exploration(task, **repair_kwargs),
                    timeout=90.0,
                )

            updated_task, safety = await self._finalize_and_publish_patch(
                db=db,
                task=task,
                patch_set=patch_set,
                plan=plan,
                settings=settings,
                language=language,
                is_fallback=False,
                qa_report=qa_report,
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
            # No synthetic "fallback" patch: a fake patch looks like success and misleads
            # the owner. Surface the real error and keep the task retryable instead.
            logger.error("Use Case: Exploration failed for task id=%s: %s", task_id, err)
            self._log_exploration_failure(db, task.id, err)
            revert_status = TaskStatus.APPROVED if previous_status == TaskStatus.APPROVED else TaskStatus.PENDING
            db.update_task_status(task_id, revert_status)
            completed = True
            await event_bus.publish(
                task_id,
                "exploration_failed",
                {"status": revert_status.value, "error": str(err)},
            )
            raise ExplorationExecutionError(
                f"AI gagal membuat patch (tidak ada patch yang disimpan): {type(err).__name__}: {err}"
            ) from err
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

    async def reverify_existing_patches(
        self,
        task_id: str,
        db: TaskRepositoryPort,
        settings: Settings,
        language: str = "en",
    ) -> tuple[TaskRecord, PatchSet]:
        """Re-run AST, targeted sandbox tests, and QA gates on stored patches with 0 LLM tokens."""
        task = db.get_task(task_id)
        if not task:
            raise TaskNotFoundError(f"Task '{task_id}' not found")

        active_patches = [p for p in db.get_patches_by_task(task_id) if p.status != "rejected"]
        if not active_patches:
            raise InvalidTaskStatusError("No active patches found to verify. Please generate a patch first.")

        if (task.summary or "").lstrip().startswith("[Fallback Mode"):
            raise InvalidTaskStatusError(
                "Cannot verify a fallback placeholder patch. Please regenerate the patch."
            )

        plan = self._load_plan(db, task_id)
        _, plan_affected_files = build_plan_specification(plan)
        patch_set = PatchSet(
            task_id=task_id,
            summary=task.summary or f"Verified patch for {task.title}",
            actions=[
                PatchAction(
                    file_path=p.file_path,
                    search_block=p.search_block,
                    replace_block=p.replace_block,
                    explanation=p.explanation,
                )
                for p in active_patches
            ],
        )

        github_adapter = self._github_factory(
            token=settings.github_personal_access_token,
            repo_full_name=task.repo_full_name,
        )
        ast_ok, ast_err = verify_patch_set_locally(
            patch_set=patch_set,
            github=github_adapter,
            repair_attempts_used=0,
            plan_affected_files=plan_affected_files,
        )
        if not ast_ok:
            patch_set.confidence_score = 0.0
            patch_set.verification_details = {
                "ast_error": ast_err or "AST verification failed",
                "final_gate_status": "needs_review",
            }

        raw_workspace_dir = getattr(settings, "sandbox_workspace_dir", None)
        workspace_dir = raw_workspace_dir if isinstance(raw_workspace_dir, str) else None
        raw_test_command = getattr(settings, "sandbox_test_command", None)
        configured_cmd = raw_test_command if isinstance(raw_test_command, str) else None
        sandbox_enabled = self._sandbox_runner is not None or bool(workspace_dir)

        if ast_ok and sandbox_enabled:
            test_command = _resolve_targeted_test_command(patch_set, workspace_dir, configured_cmd)
            patch_set = await run_sandbox_gate_with_repair(
                db=db,
                task=task,
                engine=None,
                run_kwargs={},
                patch_set=patch_set,
                workspace_dir=workspace_dir or ".",
                test_command=test_command,
                sandbox_runner=self._sandbox_runner,
                max_sandbox_repairs=0,
            )
            details = dict(patch_set.verification_details) if patch_set.verification_details else {}
            sb_info = details.get("sandbox_test") or {}
            if not bool(sb_info.get("passed", True)):
                current_conf = patch_set.confidence_score if patch_set.confidence_score is not None else 35.0
                patch_set.confidence_score = min(current_conf, 35.0)
                details["final_gate_status"] = "needs_review"
                patch_set.verification_details = details

        qa_report = apply_qa_gatekeeper(
            db,
            task,
            patch_set,
            plan,
            language,
            is_fallback=False,
            workspace_dir=workspace_dir,
        )
        if not ast_ok or not qa_report.passed:
            details = dict(patch_set.verification_details) if patch_set.verification_details else {}
            details["final_gate_status"] = "needs_review"
            patch_set.verification_details = details

        updated_task, _ = await self._finalize_and_publish_patch(
            db=db,
            task=task,
            patch_set=patch_set,
            plan=plan,
            settings=settings,
            language=language,
            is_fallback=False,
            qa_report=qa_report,
        )
        return (updated_task or task, patch_set)

    @staticmethod
    def _prepare_syntax_error_context(
        task: TaskRecord,
        github_adapter: RepoHostPort,
        workspace_dir: str | None,
        plan_context: str | None,
        plan_affected_files: list[str] | None,
    ) -> tuple[str | None, list[str] | None, dict[str, str]]:
        """For syntax_error tasks, ensure full target files and last valid Git versions are provided."""
        import ast
        import re
        import subprocess
        from pathlib import Path

        is_syntax = (
            "syntax_error" in (task.fingerprint or "").lower()
            or "syntaxerror" in task.title.lower()
            or "syntax_error" in task.description.lower()
        )
        if not is_syntax:
            return plan_context, plan_affected_files, {}

        py_paths = list(
            dict.fromkeys(
                re.findall(r"(?:[\w\-.]+/)*[\w\-.]+\.py\b", f"{task.fingerprint or ''}\n{task.description}")
            )
        )
        merged_files = list(plan_affected_files or [])
        for p in py_paths:
            if p not in merged_files:
                merged_files.append(p)

        last_good_contents: dict[str, str] = {}
        extra_blocks: list[str] = []
        for rel_path in py_paths:
            valid_src: str | None = None
            getter = getattr(github_adapter, "get_last_valid_python_version", None)
            if callable(getter):
                try:
                    valid_src = getter(rel_path)
                except Exception as exc:  # history lookup is best-effort context only
                    logger.warning("Last-valid-version lookup failed for %s: %s", rel_path, exc)
                    valid_src = None
            if valid_src is None and workspace_dir:
                try:
                    log_proc = subprocess.run(
                        ["git", "log", "-n", "10", "--format=%H", "--", rel_path],
                        cwd=workspace_dir,
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    for sha in log_proc.stdout.splitlines():
                        sha = sha.strip()
                        if not sha:
                            continue
                        show_proc = subprocess.run(
                            ["git", "show", f"{sha}:{rel_path}"],
                            cwd=workspace_dir,
                            capture_output=True,
                            text=True,
                            timeout=5,
                        )
                        if show_proc.returncode == 0 and show_proc.stdout:
                            try:
                                ast.parse(show_proc.stdout, filename=rel_path)
                                valid_src = show_proc.stdout
                                break
                            except SyntaxError:
                                continue
                except Exception:
                    pass
            if valid_src:
                last_good_contents[rel_path] = valid_src
                extra_blocks.append(
                    f"--- [Last Known Valid Version from Git: {rel_path}] ---\n"
                    f"If the current file is truncated or missing functions/classes, restore them from here.\n"
                    f"{valid_src}\n"
                    f"--- [End of Last Valid Version: {rel_path}] ---"
                )

        if extra_blocks:
            joined = "\n\n".join(extra_blocks)
            plan_context = f"{plan_context}\n\n{joined}".strip() if plan_context else joined

        return plan_context, (merged_files or None), last_good_contents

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
        qa_report: Any = None,
    ) -> tuple[TaskRecord | None, Any]:
        label = "fallback patches" if is_fallback else "patches"
        logger.info("Use Case: Persisting %d %s for task id=%s", len(patch_set.actions), label, task.id)
        db.save_patches(patch_set.actions, task.id)
        record_verification_log(db, task.id, patch_set)
        if qa_report is None:
            qa_report = apply_qa_gatekeeper(db, task, patch_set, plan, language, is_fallback=is_fallback)
        policy = apply_risk_policy_gate(db, task, patch_set)
        safety = apply_safety_guard(db, task, patch_set, policy, settings)

        details = dict(patch_set.verification_details) if patch_set.verification_details else {}
        if patch_set.confidence_score is None:
            sb_info = details.get("sandbox_test") or {}
            sb_bonus = 20.0 if sb_info.get("passed", True) else 0.0
            computed = round(min(100.0, (qa_report.qa_score * 0.8) + sb_bonus), 1)
            patch_set.confidence_score = computed

        gate_failed = details.get("final_gate_status") == "needs_review" or (
            not is_fallback and not qa_report.passed
        )
        target_status = TaskStatus.NEEDS_REVIEW if gate_failed else TaskStatus.PATCH_READY

        status_kwargs: dict[str, Any] = {"confidence_score": patch_set.confidence_score}
        if patch_set.summary:
            status_kwargs["summary"] = patch_set.summary
        if patch_set.verification_details is not None:
            status_kwargs["verification_breakdown"] = patch_set.verification_details

        updated_task = db.update_task_status(task.id, target_status, **status_kwargs)
        suffix = " (via fallback, QA verdict=%s)" if is_fallback else " (QA verdict=%s)"
        logger.info("Use Case: Task id=%s is now '%s'" + suffix, task.id, target_status.value, qa_report.verdict)

        event_payload: dict[str, Any] = {
            "status": target_status.value,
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
    def _log_exploration_failure(db: TaskRepositoryPort, task_id: str, err: Exception) -> None:
        try:
            db.append_log(
                TaskLogEntry(
                    task_id=task_id,
                    step_number=98,
                    tool_name="patch_generation_failed",
                    tool_input={"error_type": type(err).__name__},
                    tool_output=f"AI patch generation failed; no patch saved: {str(err)[:300]}",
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

