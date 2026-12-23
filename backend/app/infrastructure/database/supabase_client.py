from __future__ import annotations

"""
Supabase Client with Resilient In-Memory Fallback.

Thin CRUD wrapper over the Supabase Python SDK for the core tables:
  - tasks
  - patches
  - task_logs
  - task_plans

If Supabase is unreachable or credentials are offline/paused, it seamlessly
falls back to in-memory storage so development, simulation, and local testing
run without 500 errors.
"""

import json
import logging
import os
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from typing import Any, Optional, cast

# pyrefly: ignore [missing-import]
from supabase import Client, create_client

from app.domain.episodic_memory import EpisodicMemoryCreate, EpisodicMemoryRecord
from app.domain.patch import PatchAction, PatchRecord
from app.domain.plan import StandardPlan
from app.domain.project import AgentStateRecord, ProjectCreate, ProjectRecord, ProjectUpdate
from app.domain.task import TaskCreate, TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry

logger = logging.getLogger(__name__)


class DatabasePersistenceError(RuntimeError):
    """Raised when a write operation fails against an active Supabase database."""

# Persistent local fallback storage file (isolated during unit tests, /tmp on read-only Vercel FS)
if "unittest" in sys.modules or "pytest" in sys.modules or os.environ.get("TESTING") == "1":
    _DB_FILE_PATH = os.path.join(tempfile.gettempdir(), "virtual_dev_team_test_db.json")
elif os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
    _DB_FILE_PATH = "/tmp/local_db.json"
else:
    _DB_FILE_PATH = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "local_db.json")
    )


class SupabaseClient:
    """Wrapper for Supabase database operations with resilient file-backed local storage fallback."""

    # Shared storage across client instances
    _mem_projects: dict[str, ProjectRecord] = {}
    _mem_agent_states: dict[str, dict[str, AgentStateRecord]] = {}
    _mem_tasks: dict[str, TaskRecord] = {}
    _mem_patches: dict[str, list[PatchRecord]] = {}
    _mem_logs: dict[str, list[TaskLogEntry]] = {}
    _plans_cache: dict[str, StandardPlan] = {}
    _mem_memories: list[EpisodicMemoryRecord] = []
    _offline_mode: bool = False
    _initialized: bool = False

    def __init__(self, url: str, key: str) -> None:
        if not SupabaseClient._initialized:
            SupabaseClient._load_from_file()
            SupabaseClient._initialized = True

        try:
            self._client: Client | None = create_client(url, key)
        except Exception as e:
            logger.warning("Supabase initialization failed, switching to memory mode: %s", e)
            self._client = None
            SupabaseClient._offline_mode = True

    @classmethod
    def _persist_to_file(cls) -> None:
        """Save in-memory state to local JSON file for persistence across server restarts and page refreshes."""
        try:
            payload = {
                "projects": {k: v.model_dump(mode="json") for k, v in cls._mem_projects.items()},
                "agent_states": {
                    pid: {role: state.model_dump(mode="json") for role, state in roles.items()}
                    for pid, roles in cls._mem_agent_states.items()
                },
                "tasks": {k: v.model_dump(mode="json") for k, v in cls._mem_tasks.items()},
                "patches": {
                    k: [p.model_dump(mode="json") for p in v] for k, v in cls._mem_patches.items()
                },
                "logs": {
                    k: [l.model_dump(mode="json") for l in v] for k, v in cls._mem_logs.items()
                },
                "plans": {k: v.model_dump(mode="json") for k, v in cls._plans_cache.items()},
                "episodic_memories": [m.model_dump(mode="json") for m in cls._mem_memories],
            }
            with open(_DB_FILE_PATH, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, default=str)
        except Exception as e:
            logger.debug("Failed to write to local_db.json: %s", e)

    @classmethod
    def _load_from_file(cls) -> None:
        """Load state from local JSON file if exists, or seed with initial task."""
        if os.path.exists(_DB_FILE_PATH):
            try:
                with open(_DB_FILE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)

                for k, v in data.get("projects", {}).items():
                    try:
                        cls._mem_projects[k] = ProjectRecord(**v)
                    except Exception as item_err:
                        logger.debug("Skipping malformed project %s in local_db.json: %s", k, item_err)

                for pid, roles in data.get("agent_states", {}).items():
                    parsed_roles: dict[str, AgentStateRecord] = {}
                    for role, state in roles.items():
                        try:
                            parsed_roles[role] = AgentStateRecord(**state)
                        except Exception:
                            pass
                    if parsed_roles:
                        cls._mem_agent_states[pid] = parsed_roles

                for k, v in data.get("tasks", {}).items():
                    try:
                        cls._mem_tasks[k] = TaskRecord(**v)
                    except Exception as item_err:
                        logger.debug("Skipping malformed task %s in local_db.json: %s", k, item_err)

                for k, patch_list in data.get("patches", {}).items():
                    parsed_patches: list[PatchRecord] = []
                    for p in patch_list:
                        try:
                            parsed_patches.append(PatchRecord(**p))
                        except Exception:
                            pass
                    cls._mem_patches[k] = parsed_patches

                for k, log_list in data.get("logs", {}).items():
                    parsed_logs: list[TaskLogEntry] = []
                    for l in log_list:
                        try:
                            parsed_logs.append(TaskLogEntry(**l))
                        except Exception:
                            pass
                    cls._mem_logs[k] = parsed_logs

                for k, plan_data in data.get("plans", {}).items():
                    try:
                        cls._plans_cache[k] = StandardPlan(**plan_data)
                    except Exception as item_err:
                        logger.debug("Skipping malformed plan %s in local_db.json: %s", k, item_err)

                parsed_memories: list[EpisodicMemoryRecord] = []
                for m in data.get("episodic_memories", []):
                    try:
                        parsed_memories.append(EpisodicMemoryRecord(**m))
                    except Exception:
                        pass
                cls._mem_memories = parsed_memories

                logger.info("SupabaseClient: Successfully loaded %d tasks from local_db.json", len(cls._mem_tasks))
                return
            except Exception as e:
                logger.warning("Failed to read local_db.json (%s), creating fresh seed.", e)

        # If no tasks exist, seed with initial Accessibility Task & default project for gopos-app
        default_project_id = "proj-gopos-app"
        if default_project_id not in cls._mem_projects:
            cls._mem_projects[default_project_id] = ProjectRecord(
                id=default_project_id,
                name="gopos-app",
                repo_full_name="NamiraAulia/gopos-app",
                default_branch="main",
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )
        default_id = "0610a823-c604-4e7f-bfaa-635a84fd32a8"
        seed_task = TaskRecord(
            id=default_id,
            title="Peningkatan Aksesibilitas: Perbesar ukuran font UI untuk pengguna lanjut usia",
            description="Pengguna lansia kesulitan membaca teks label, nama barang, dan nominal harga di gopos-app. Perbesar ukuran font utama serta beri penekanan pada nominal total transaksi agar mudah terbaca tanpa merusak kerapian tata letak.",
            repo_full_name="NamiraAulia/gopos-app",
            project_id=default_project_id,
            source="manual",
            status=TaskStatus.PLAN_READY,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        cls._mem_tasks[default_id] = seed_task
        cls._persist_to_file()

    def save_plan(self, plan: StandardPlan) -> StandardPlan:
        """Save a StandardPlan for a task with fallback to audit log and memory cache."""
        self._plans_cache[plan.task_id] = plan
        SupabaseClient._persist_to_file()
        if self._client and not SupabaseClient._offline_mode:
            try:
                data = {
                    "task_id": plan.task_id,
                    "plan_data": plan.model_dump(mode="json"),
                    "created_at": plan.created_at.isoformat(),
                }
                self._client.table("task_plans").upsert(data).execute()
                return plan
            except Exception as e:
                logger.info("Table 'task_plans' not available, saving plan to task_logs / memory: %s", e)
        
        # Memory fallback
        try:
            log_entry = TaskLogEntry(
                task_id=plan.task_id,
                step_number=999,
                tool_name="standard_plan",
                tool_input={"task_id": plan.task_id},
                tool_output=plan.model_dump_json(),
                created_at=datetime.now(timezone.utc),
            )
            self.append_log(log_entry)
        except Exception as log_err:
            logger.warning("Failed to save plan to task_logs: %s", log_err)
        return plan

    def get_plan(self, task_id: str) -> StandardPlan | None:
        """Fetch the StandardPlan for a task."""
        if task_id in self._plans_cache:
            return self._plans_cache[task_id]

        if self._client and not SupabaseClient._offline_mode:
            try:
                result = self._client.table("task_plans").select("*").eq("task_id", task_id).execute()
                if result.data and len(result.data) > 0:
                    first_row = cast(dict[str, Any], result.data[0])
                    raw_plan = cast(dict[str, Any], first_row.get("plan_data") or {})
                    plan = StandardPlan(**raw_plan)
                    self._plans_cache[task_id] = plan
                    return plan
            except Exception:
                pass

        # Fallback: check task_logs
        try:
            logs = self.get_logs_by_task(task_id)
            for log in reversed(logs):
                if log.tool_name == "standard_plan" and log.tool_output:
                    import json
                    data = json.loads(log.tool_output)
                    plan = StandardPlan(**data)
                    self._plans_cache[task_id] = plan
                    return plan
        except Exception:
            pass

        return None

    # ── Projects & Agent States (Multi-Project Isolation) ─────────────────────

    def create_project(self, project: ProjectCreate) -> ProjectRecord:
        """Register a new isolated project workspace."""
        now = datetime.now(timezone.utc)
        project_id = str(uuid.uuid4())
        record = ProjectRecord(
            id=project_id,
            name=project.name,
            repo_full_name=project.repo_full_name,
            default_branch=project.default_branch,
            last_scanned_commit_sha=project.last_scanned_commit_sha,
            daily_token_limit=project.daily_token_limit,
            tokens_used_today=0,
            max_proposed_tasks=project.max_proposed_tasks,
            discord_webhook_url=project.discord_webhook_url,
            autonomy_level=project.autonomy_level,
            is_active=project.is_active,
            created_at=now,
            updated_at=now,
        )
        if self._client and not SupabaseClient._offline_mode:
            payload = record.model_dump(mode="json")
            try:
                res = self._client.table("projects").insert(payload).execute()
                if res.data and len(res.data) > 0:
                    record = ProjectRecord(**cast(dict[str, Any], res.data[0]))
            except Exception as e:
                # Retry without newer optional column (autonomy_level) if remote DB schema isn't migrated yet
                legacy_payload = {k: v for k, v in payload.items() if k != "autonomy_level"}
                try:
                    logger.warning(
                        "Supabase create_project failed with autonomy_level (%s); retrying without autonomy_level.",
                        e,
                    )
                    res = self._client.table("projects").insert(legacy_payload).execute()
                    if res.data and len(res.data) > 0:
                        merged = dict(cast(dict[str, Any], res.data[0]))
                        merged.setdefault("autonomy_level", project.autonomy_level.value)
                        record = ProjectRecord(**merged)
                except Exception as retry_err:
                    logger.error("Supabase create_project failed permanently: %s", retry_err)
                    raise DatabasePersistenceError(
                        f"Failed to persist project '{project.repo_full_name}' to Supabase: {retry_err}"
                    ) from retry_err

        self._mem_projects[record.id] = record
        SupabaseClient._persist_to_file()
        return record

    def get_project(self, project_id: str) -> ProjectRecord | None:
        """Fetch a project by ID."""
        if self._client and not SupabaseClient._offline_mode:
            try:
                res = self._client.table("projects").select("*").eq("id", project_id).execute()
                if res.data and len(res.data) > 0:
                    rec = ProjectRecord(**cast(dict[str, Any], res.data[0]))
                    self._mem_projects[rec.id] = rec
                    return rec
            except Exception as e:
                logger.warning("Supabase get_project failed, using local memory: %s", e)
        return self._mem_projects.get(project_id)

    def get_project_by_repo(self, repo_full_name: str) -> ProjectRecord | None:
        """Find an active project matching repo_full_name."""
        for proj in self.list_projects():
            if proj.repo_full_name.lower() == repo_full_name.lower():
                return proj
        return None

    def list_projects(self) -> list[ProjectRecord]:
        """List all registered projects ordered by creation date, merging unsynced local records."""
        if self._client and not SupabaseClient._offline_mode:
            try:
                res = self._client.table("projects").select("*").order("created_at", desc=False).execute()
                records = [ProjectRecord(**cast(dict[str, Any], row)) for row in (res.data or [])]
                remote_ids = {r.id for r in records}
                for r in records:
                    self._mem_projects[r.id] = r
                # Keep locally-saved fallback projects visible alongside Supabase records
                local_only = [p for pid, p in self._mem_projects.items() if pid not in remote_ids]
                return sorted(records + local_only, key=lambda p: p.created_at)
            except Exception as e:
                logger.warning("Supabase list_projects failed, using local memory: %s", e)
        return sorted(self._mem_projects.values(), key=lambda p: p.created_at)

    def update_project(self, project_id: str, patch: ProjectUpdate) -> ProjectRecord | None:
        """Update project settings, checkpoint SHA, or token usage."""
        existing = self.get_project(project_id)
        if not existing:
            return None

        updates = patch.model_dump(exclude_unset=True)
        updates["updated_at"] = datetime.now(timezone.utc)
        updated = existing.model_copy(update=updates)

        if self._client and not SupabaseClient._offline_mode:
            db_updates = updated.model_dump(mode="json")
            try:
                self._client.table("projects").update(db_updates).eq("id", project_id).execute()
            except Exception as e:
                optional_cols = {"autonomy_level", "last_health_report", "last_business_logic"}
                if any(col in db_updates for col in optional_cols):
                    legacy_updates = {k: v for k, v in db_updates.items() if k not in optional_cols}
                    try:
                        logger.warning(
                            "Supabase update_project failed with optional columns (%s); retrying without them.",
                            e,
                        )
                        self._client.table("projects").update(legacy_updates).eq("id", project_id).execute()
                    except Exception as retry_err:
                        logger.error("Supabase update_project failed permanently: %s", retry_err)
                        raise DatabasePersistenceError(
                            f"Failed to update project '{project_id}' in Supabase: {retry_err}"
                        ) from retry_err
                else:
                    logger.error("Supabase update_project failed permanently: %s", e)
                    raise DatabasePersistenceError(
                        f"Failed to update project '{project_id}' in Supabase: {e}"
                    ) from e

        self._mem_projects[project_id] = updated
        SupabaseClient._persist_to_file()
        return updated

    def upsert_agent_state(
        self,
        project_id: str,
        role: str,
        status: str,
        current_task_id: Optional[str] = None,
        message: Optional[str] = None,
    ) -> AgentStateRecord:
        """Persist realtime desk state for an agent role inside a project."""
        record = AgentStateRecord(
            project_id=project_id,
            role=role,
            status=status,
            current_task_id=current_task_id,
            message=message,
            updated_at=datetime.now(timezone.utc),
        )
        if self._client and not SupabaseClient._offline_mode:
            try:
                self._client.table("agent_states").upsert(record.model_dump(mode="json")).execute()
            except Exception as e:
                logger.debug("Supabase upsert_agent_state fallback to memory: %s", e)

        if project_id not in self._mem_agent_states:
            self._mem_agent_states[project_id] = {}
        self._mem_agent_states[project_id][role] = record
        SupabaseClient._persist_to_file()
        return record

    def get_agent_states(self, project_id: str) -> list[AgentStateRecord]:
        """Retrieve current desk states for all roles in a project."""
        if self._client and not SupabaseClient._offline_mode:
            try:
                res = (
                    self._client.table("agent_states")
                    .select("*")
                    .eq("project_id", project_id)
                    .execute()
                )
                if res.data is not None:
                    return [AgentStateRecord(**cast(dict[str, Any], row)) for row in res.data]
            except Exception as e:
                logger.debug("Supabase get_agent_states fallback to memory: %s", e)

        return list(self._mem_agent_states.get(project_id, {}).values())

    def create_task(self, task: TaskCreate) -> TaskRecord:
        """Insert a new task and return the created record."""
        now = datetime.now(timezone.utc).isoformat()
        resolved_project_id = task.project_id
        if not resolved_project_id:
            matched_project = self.get_project_by_repo(task.repo_full_name)
            if matched_project:
                resolved_project_id = matched_project.id
        initial_status = task.initial_status or TaskStatus.PENDING

        if self._client and not SupabaseClient._offline_mode:
            core_data = {
                "title": task.title,
                "description": task.description,
                "repo_full_name": task.repo_full_name,
                "project_id": resolved_project_id,
                "source": task.source,
                "fingerprint": task.fingerprint,
                "status": initial_status.value,
                "created_at": now,
                "updated_at": now,
            }
            full_data = {
                **core_data,
                "execution_mode": task.execution_mode.value,
                "analysis_type": task.analysis_type.value,
                "business_context": task.business_context,
            }
            try:
                result = self._client.table("tasks").insert(full_data).execute()
                if result.data and len(result.data) > 0:
                    row = cast(dict[str, Any], result.data[0])
                    record = TaskRecord(**row)
                    self._mem_tasks[record.id] = record
                    SupabaseClient._persist_to_file()
                    return record
            except Exception as e:
                # Retry with core legacy columns if remote Supabase table lacks new Mode 1 columns yet
                try:
                    result = self._client.table("tasks").insert(core_data).execute()
                    if result.data and len(result.data) > 0:
                        row = dict(cast(dict[str, Any], result.data[0]))
                        row.setdefault("execution_mode", task.execution_mode.value)
                        row.setdefault("analysis_type", task.analysis_type.value)
                        row.setdefault("business_context", task.business_context)
                        record = TaskRecord(**row)
                        self._mem_tasks[record.id] = record
                        SupabaseClient._persist_to_file()
                        return record
                except Exception:
                    logger.warning("Supabase create_task failed, falling back to local storage for this task: %s", e)

        # In-memory creation
        task_id = str(uuid.uuid4())
        record = TaskRecord(
            id=task_id,
            title=task.title,
            description=task.description,
            repo_full_name=task.repo_full_name,
            project_id=resolved_project_id,
            source=task.source,
            fingerprint=task.fingerprint,
            execution_mode=task.execution_mode,
            analysis_type=task.analysis_type,
            business_context=task.business_context,
            status=initial_status,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        self._mem_tasks[task_id] = record
        SupabaseClient._persist_to_file()
        logger.info("Created in-memory task id=%s title='%s'", task_id, task.title)
        return record

    def _merge_local_task_metadata(self, row: dict[str, Any]) -> TaskRecord:
        """Preserve local Mode 1 metadata if remote Supabase schema hasn't added those columns yet."""
        merged = dict(row)
        cached = self._mem_tasks.get(str(merged.get("id", "")))
        if cached:
            if "execution_mode" not in merged or merged.get("execution_mode") is None:
                merged["execution_mode"] = cached.execution_mode.value
            if "analysis_type" not in merged or merged.get("analysis_type") is None:
                merged["analysis_type"] = cached.analysis_type.value
            if "business_context" not in merged or merged.get("business_context") is None:
                merged["business_context"] = cached.business_context
        return TaskRecord(**merged)

    def get_task(self, task_id: str) -> TaskRecord | None:
        """Fetch a single task by ID. Returns None if not found."""
        if self._client and not SupabaseClient._offline_mode:
            try:
                result = (
                    self._client.table("tasks")
                    .select("*")
                    .eq("id", task_id)
                    .execute()
                )
                if result.data and len(result.data) > 0:
                    return self._merge_local_task_metadata(cast(dict[str, Any], result.data[0]))
            except Exception as e:
                logger.warning("Supabase get_task failed, falling back to memory: %s", e)
                SupabaseClient._offline_mode = True

        return self._mem_tasks.get(task_id)

    def list_tasks(
        self,
        project_id: Optional[str] = None,
        status: Optional[TaskStatus] = None,
    ) -> list[TaskRecord]:
        """Fetch tasks ordered by creation date (newest first), merging unsynced local records."""
        records: list[TaskRecord]
        if self._client and not SupabaseClient._offline_mode:
            try:
                query = self._client.table("tasks").select("*")
                if project_id:
                    query = query.eq("project_id", project_id)
                if status:
                    query = query.eq("status", status.value)
                result = query.order("created_at", desc=True).execute()
                records = [
                    self._merge_local_task_metadata(cast(dict[str, Any], row))
                    for row in (result.data or [])
                ]
                remote_ids = {r.id for r in records}
                for r in records:
                    self._mem_tasks[r.id] = r

                # Merge any locally-persisted fallback tasks that haven't synced to Supabase yet
                local_only = [
                    t
                    for tid, t in self._mem_tasks.items()
                    if tid not in remote_ids
                    and (not project_id or t.project_id == project_id)
                    and (not status or t.status == status)
                ]
                combined = records + local_only
                combined.sort(key=lambda t: t.created_at, reverse=True)
                return combined
            except Exception as e:
                logger.warning("Supabase list_tasks failed, falling back to memory: %s", e)

        # Sort in-memory tasks newest first
        tasks = list(self._mem_tasks.values())
        if project_id:
            tasks = [t for t in tasks if t.project_id == project_id]
        if status:
            tasks = [t for t in tasks if t.status == status]
        tasks.sort(key=lambda t: t.created_at, reverse=True)
        return tasks

    def find_active_task_by_fingerprint(
        self,
        project_id: str,
        fingerprint: str,
    ) -> TaskRecord | None:
        """Check if an active (non-rejected, non-PR-created) task with this fingerprint exists in the project."""
        for task in self.list_tasks(project_id=project_id):
            if (
                task.fingerprint == fingerprint
                and task.status
                not in (
                    TaskStatus.REJECTED,
                    TaskStatus.ANALYSIS_COMPLETED,
                    TaskStatus.PR_CREATED,
                    TaskStatus.MERGED_DEPLOYING,
                    TaskStatus.HEALED_VERIFIED,
                    TaskStatus.AUTO_ROLLED_BACK,
                )
            ):
                return task
        return None

    def count_proposed_tasks(self, project_id: str) -> int:
        """Count currently proposed tasks in a project (for anti-queue-bloat cap)."""
        return len(self.list_tasks(project_id=project_id, status=TaskStatus.PROPOSED))

    def update_task_status(
        self,
        task_id: str,
        status: TaskStatus,
        pr_number: Optional[int] = None,
        pr_url: Optional[str] = None,
        summary: Optional[str] = None,
        confidence_score: Optional[float] = None,
        verification_breakdown: Optional[dict[str, Any]] = None,
        clear_patch_fields: bool = False,
    ) -> TaskRecord | None:
        """Update a task's status and optional PR/verification details, returning the updated record."""
        now = datetime.now(timezone.utc).isoformat()
        update_dict: dict[str, Any] = {"status": status.value, "updated_at": now}
        if clear_patch_fields:
            update_dict.update({
                "pr_number": None,
                "pr_url": None,
                "summary": None,
                "confidence_score": None,
                "verification_breakdown": None,
            })
        if pr_number is not None:
            update_dict["pr_number"] = pr_number
        if pr_url is not None:
            update_dict["pr_url"] = pr_url
        if summary is not None:
            update_dict["summary"] = summary

        if self._client and not SupabaseClient._offline_mode:
            try:
                result = (
                    self._client.table("tasks")
                    .update(update_dict)
                    .eq("id", task_id)
                    .execute()
                )
                if result.data and len(result.data) > 0:
                    row_data = dict(cast(dict[str, Any], result.data[0]))
                    if summary is not None:
                        row_data["summary"] = summary
                    if confidence_score is not None:
                        row_data["confidence_score"] = confidence_score
                    if verification_breakdown is not None:
                        row_data["verification_breakdown"] = verification_breakdown
                    record = TaskRecord(**row_data)
                    self._mem_tasks[task_id] = record
                    SupabaseClient._persist_to_file()
                    return record
            except Exception as e:
                # Legacy Supabase DBs without the tasks_status_check migration reject 'needs_review'/'failed'.
                # Retry with a legacy-compatible terminal status so the UI never stays stuck on 'exploring'.
                legacy_fallback = {
                    TaskStatus.NEEDS_REVIEW: TaskStatus.PATCH_READY,
                    TaskStatus.FAILED: TaskStatus.REJECTED,
                }.get(status)
                if legacy_fallback is not None:
                    try:
                        fallback_dict = dict(update_dict)
                        fallback_dict["status"] = legacy_fallback.value
                        result = (
                            self._client.table("tasks")
                            .update(fallback_dict)
                            .eq("id", task_id)
                            .execute()
                        )
                        if result.data and len(result.data) > 0:
                            logger.warning(
                                "Supabase rejected status '%s' (%s); persisted legacy status '%s' instead. "
                                "Run backend/supabase_schema.sql migration to enable '%s'.",
                                status.value,
                                e,
                                legacy_fallback.value,
                                status.value,
                            )
                            row_data = dict(cast(dict[str, Any], result.data[0]))
                            row_data["status"] = status.value
                            if summary is not None:
                                row_data["summary"] = summary
                            if confidence_score is not None:
                                row_data["confidence_score"] = confidence_score
                            if verification_breakdown is not None:
                                row_data["verification_breakdown"] = verification_breakdown
                            record = TaskRecord(**row_data)
                            self._mem_tasks[task_id] = record
                            SupabaseClient._persist_to_file()
                            return record
                    except Exception as retry_err:
                        logger.warning("Supabase legacy status retry also failed: %s", retry_err)
                logger.warning("Supabase update_task_status failed, falling back to memory: %s", e)

        task = self._mem_tasks.get(task_id)
        if task:
            mem_update: dict[str, Any] = {"status": status, "updated_at": datetime.now(timezone.utc)}
            if clear_patch_fields:
                mem_update.update({
                    "pr_number": None,
                    "pr_url": None,
                    "summary": None,
                    "confidence_score": None,
                    "verification_breakdown": None,
                })
            if pr_number is not None:
                mem_update["pr_number"] = pr_number
            if pr_url is not None:
                mem_update["pr_url"] = pr_url
            if summary is not None:
                mem_update["summary"] = summary
            if confidence_score is not None:
                mem_update["confidence_score"] = confidence_score
            if verification_breakdown is not None:
                mem_update["verification_breakdown"] = verification_breakdown
            updated_task = task.model_copy(update=mem_update)
            self._mem_tasks[task_id] = updated_task
            SupabaseClient._persist_to_file()
            return updated_task
        return None

    def delete_task(self, task_id: str) -> bool:
        """Delete a task and its associated patches/logs/plans."""
        deleted = False
        if self._client and not SupabaseClient._offline_mode:
            try:
                self._client.table("tasks").delete().eq("id", task_id).execute()
                deleted = True
            except Exception as e:
                logger.warning("Supabase delete_task failed, falling back to memory: %s", e)
                SupabaseClient._offline_mode = True

        if task_id in self._mem_tasks:
            self._mem_tasks.pop(task_id, None)
            deleted = True
        self._mem_patches.pop(task_id, None)
        self._mem_logs.pop(task_id, None)
        self._plans_cache.pop(task_id, None)
        if deleted:
            SupabaseClient._persist_to_file()
        return deleted

    def save_patches(self, patches: list[PatchAction], task_id: str) -> list[PatchRecord]:
        """Insert a batch of patch actions for a task."""
        now = datetime.now(timezone.utc)
        if self._client and not SupabaseClient._offline_mode:
            try:
                rows = [
                    {
                        "task_id": task_id,
                        "file_path": p.file_path,
                        "search_block": p.search_block,
                        "replace_block": p.replace_block,
                        "explanation": p.explanation,
                        "status": "pending",
                        "created_at": now.isoformat(),
                    }
                    for p in patches
                ]
                result = self._client.table("patches").insert(rows).execute()
                records = [PatchRecord(**cast(dict[str, Any], row)) for row in (result.data or [])]
                self._mem_patches[task_id] = records
                return records
            except Exception as e:
                logger.warning("Supabase save_patches failed, falling back to memory: %s", e)
                SupabaseClient._offline_mode = True

        records = [
            PatchRecord(
                id=str(uuid.uuid4()),
                task_id=task_id,
                file_path=p.file_path,
                search_block=p.search_block,
                replace_block=p.replace_block,
                explanation=p.explanation,
                status="pending",
                created_at=now,
            )
            for p in patches
        ]
        self._mem_patches[task_id] = records
        SupabaseClient._persist_to_file()
        return records

    def get_patches_by_task(self, task_id: str) -> list[PatchRecord]:
        """Fetch all patches for a given task."""
        if self._client and not SupabaseClient._offline_mode:
            try:
                result = (
                    self._client.table("patches")
                    .select("*")
                    .eq("task_id", task_id)
                    .order("created_at")
                    .execute()
                )
                return [PatchRecord(**cast(dict[str, Any], row)) for row in (result.data or [])]
            except Exception as e:
                logger.warning("Supabase get_patches_by_task failed, falling back to memory: %s", e)
                SupabaseClient._offline_mode = True

        return self._mem_patches.get(task_id, [])

    def update_patch_status(self, patch_id: str, status: str) -> PatchRecord | None:
        """Update a single patch's status (pending → approved | rejected)."""
        if self._client and not SupabaseClient._offline_mode:
            try:
                result = (
                    self._client.table("patches")
                    .update({"status": status})
                    .eq("id", patch_id)
                    .execute()
                )
                if result.data:
                    return PatchRecord(**cast(dict[str, Any], result.data[0]))
            except Exception as e:
                logger.warning("Supabase update_patch_status failed: %s", e)
                SupabaseClient._offline_mode = True

        for task_patches in self._mem_patches.values():
            for idx, p in enumerate(task_patches):
                if p.id == patch_id:
                    updated = p.model_copy(update={"status": status})
                    task_patches[idx] = updated
                    SupabaseClient._persist_to_file()
                    return updated
        return None

    def append_log(self, entry: TaskLogEntry) -> None:
        """Insert a single audit log entry."""
        if self._client and not SupabaseClient._offline_mode:
            try:
                data = {
                    "task_id": entry.task_id,
                    "step_number": entry.step_number,
                    "tool_name": entry.tool_name,
                    "tool_input": entry.tool_input,
                    "tool_output": entry.tool_output,
                    "created_at": entry.created_at.isoformat(),
                }
                self._client.table("task_logs").insert(data).execute()
                return
            except Exception as e:
                logger.warning("Supabase append_log failed, falling back to memory: %s", e)
                SupabaseClient._offline_mode = True

        if entry.task_id not in self._mem_logs:
            self._mem_logs[entry.task_id] = []
        self._mem_logs[entry.task_id].append(entry)
        SupabaseClient._persist_to_file()

    def get_logs_by_task(self, task_id: str) -> list[TaskLogEntry]:
        """Fetch all log entries for a task, ordered by step number."""
        if self._client and not SupabaseClient._offline_mode:
            try:
                result = (
                    self._client.table("task_logs")
                    .select("*")
                    .eq("task_id", task_id)
                    .order("step_number")
                    .execute()
                )
                return [TaskLogEntry(**cast(dict[str, Any], row)) for row in (result.data or [])]
            except Exception as e:
                logger.warning("Supabase get_logs_by_task failed, falling back to memory: %s", e)
                SupabaseClient._offline_mode = True

        return sorted(self._mem_logs.get(task_id, []), key=lambda l: l.step_number)

    # ── Episodic Memory (Phase 5) ─────────────────────────────────────────────

    def save_episodic_memory(self, memory: EpisodicMemoryCreate) -> EpisodicMemoryRecord:
        """Persist a new episodic memory lesson/preference."""
        resolved_project_id = memory.project_id
        if not resolved_project_id and memory.repo_full_name != "*":
            matched = self.get_project_by_repo(memory.repo_full_name)
            if matched:
                resolved_project_id = matched.id

        record = EpisodicMemoryRecord(
            id=str(uuid.uuid4()),
            repo_full_name=memory.repo_full_name,
            project_id=resolved_project_id,
            source=memory.source,
            task_id=memory.task_id,
            lesson=memory.lesson,
            tags=memory.tags,
            created_at=datetime.now(timezone.utc),
        )
        if self._client and not SupabaseClient._offline_mode:
            try:
                self._client.table("episodic_memories").insert(
                    record.model_dump(mode="json")
                ).execute()
                self._mem_memories.insert(0, record)
                SupabaseClient._persist_to_file()
                return record
            except Exception as e:
                logger.warning("Supabase save_episodic_memory failed, using local memory: %s", e)

        # Deduplicate identical lesson for same project/repo
        for existing in SupabaseClient._mem_memories:
            same_scope = (
                existing.project_id == record.project_id
                if record.project_id
                else existing.repo_full_name == record.repo_full_name
            )
            if same_scope and existing.lesson.strip().lower() == record.lesson.strip().lower():
                return existing

        SupabaseClient._mem_memories.insert(0, record)
        SupabaseClient._persist_to_file()
        return record

    def list_episodic_memories(
        self,
        repo_full_name: Optional[str] = None,
        limit: int = 20,
        project_id: Optional[str] = None,
        include_global: bool = True,
    ) -> list[EpisodicMemoryRecord]:
        """List episodic memories, filtered by project_id (strict) or repo_full_name."""
        records: list[EpisodicMemoryRecord] = []
        if self._client and not SupabaseClient._offline_mode:
            try:
                res = (
                    self._client.table("episodic_memories")
                    .select("*")
                    .order("created_at", desc=True)
                    .limit(limit * 2)
                    .execute()
                )
                records = [EpisodicMemoryRecord(**cast(dict[str, Any], r)) for r in (res.data or [])]
            except Exception as e:
                logger.warning("Supabase list_episodic_memories failed, using local memory: %s", e)
                records = list(self._mem_memories)
        else:
            records = list(self._mem_memories)

        if project_id:
            records = [r for r in records if r.project_id == project_id]
        elif repo_full_name:
            allowed = (repo_full_name, "*") if include_global else (repo_full_name,)
            records = [r for r in records if r.repo_full_name in allowed]

        records.sort(key=lambda r: r.created_at, reverse=True)
        return records[:limit]

    def delete_episodic_memory(self, memory_id: str) -> bool:
        """Delete an episodic memory entry by ID."""
        if self._client and not SupabaseClient._offline_mode:
            try:
                self._client.table("episodic_memories").delete().eq("id", memory_id).execute()
            except Exception as e:
                logger.warning("Supabase delete_episodic_memory failed: %s", e)

        before = len(SupabaseClient._mem_memories)
        SupabaseClient._mem_memories[:] = [
            m for m in SupabaseClient._mem_memories if m.id != memory_id
        ]
        if len(SupabaseClient._mem_memories) < before:
            SupabaseClient._persist_to_file()
            return True
        return False

