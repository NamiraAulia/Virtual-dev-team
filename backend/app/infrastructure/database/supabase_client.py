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
import uuid
from datetime import datetime, timezone
from typing import Any, Optional, cast

# pyrefly: ignore [missing-import]
from supabase import Client, create_client

from app.domain.episodic_memory import EpisodicMemoryCreate, EpisodicMemoryRecord
from app.domain.patch import PatchAction, PatchRecord
from app.domain.plan import StandardPlan
from app.domain.task import TaskCreate, TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry

logger = logging.getLogger(__name__)

# Persistent local fallback storage file (use /tmp on read-only Vercel serverless FS)
if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
    _DB_FILE_PATH = "/tmp/local_db.json"
else:
    _DB_FILE_PATH = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "local_db.json")
    )


class SupabaseClient:
    """Wrapper for Supabase database operations with resilient file-backed local storage fallback."""

    # Shared storage across client instances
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

                for k, v in data.get("tasks", {}).items():
                    cls._mem_tasks[k] = TaskRecord(**v)

                for k, patch_list in data.get("patches", {}).items():
                    cls._mem_patches[k] = [PatchRecord(**p) for p in patch_list]

                for k, log_list in data.get("logs", {}).items():
                    cls._mem_logs[k] = [TaskLogEntry(**l) for l in log_list]

                for k, plan_data in data.get("plans", {}).items():
                    cls._plans_cache[k] = StandardPlan(**plan_data)

                cls._mem_memories = [
                    EpisodicMemoryRecord(**m) for m in data.get("episodic_memories", [])
                ]

                logger.info("SupabaseClient: Successfully loaded %d tasks from local_db.json", len(cls._mem_tasks))
                return
            except Exception as e:
                logger.warning("Failed to read local_db.json (%s), creating fresh seed.", e)

        # If no tasks exist, seed with initial Accessibility Task for gopos-app
        default_id = "0610a823-c604-4e7f-bfaa-635a84fd32a8"
        seed_task = TaskRecord(
            id=default_id,
            title="Peningkatan Aksesibilitas: Perbesar ukuran font UI untuk pengguna lanjut usia",
            description="Pengguna lansia kesulitan membaca teks label, nama barang, dan nominal harga di gopos-app. Perbesar ukuran font utama serta beri penekanan pada nominal total transaksi agar mudah terbaca tanpa merusak kerapian tata letak.",
            repo_full_name="NamiraAulia/gopos-app",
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

    def create_task(self, task: TaskCreate) -> TaskRecord:
        """Insert a new task and return the created record."""
        now = datetime.now(timezone.utc).isoformat()
        if self._client and not SupabaseClient._offline_mode:
            try:
                data = {
                    "title": task.title,
                    "description": task.description,
                    "repo_full_name": task.repo_full_name,
                    "status": TaskStatus.PENDING.value,
                    "created_at": now,
                    "updated_at": now,
                }
                result = self._client.table("tasks").insert(data).execute()
                if result.data and len(result.data) > 0:
                    row = cast(dict[str, Any], result.data[0])
                    record = TaskRecord(**row)
                    self._mem_tasks[record.id] = record
                    return record
            except Exception as e:
                logger.warning("Supabase create_task failed, falling back to in-memory: %s", e)
                SupabaseClient._offline_mode = True

        # In-memory creation
        task_id = str(uuid.uuid4())
        record = TaskRecord(
            id=task_id,
            title=task.title,
            description=task.description,
            repo_full_name=task.repo_full_name,
            status=TaskStatus.PENDING,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        self._mem_tasks[task_id] = record
        SupabaseClient._persist_to_file()
        logger.info("Created in-memory task id=%s title='%s'", task_id, task.title)
        return record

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
                    return TaskRecord(**cast(dict[str, Any], result.data[0]))
            except Exception as e:
                logger.warning("Supabase get_task failed, falling back to memory: %s", e)
                SupabaseClient._offline_mode = True

        return self._mem_tasks.get(task_id)

    def list_tasks(self) -> list[TaskRecord]:
        """Fetch all tasks ordered by creation date (newest first)."""
        if self._client and not SupabaseClient._offline_mode:
            try:
                result = (
                    self._client.table("tasks")
                    .select("*")
                    .order("created_at", desc=True)
                    .execute()
                )
                records = [TaskRecord(**cast(dict[str, Any], row)) for row in (result.data or [])]
                for r in records:
                    self._mem_tasks[r.id] = r
                return records
            except Exception as e:
                logger.warning("Supabase list_tasks failed, falling back to memory: %s", e)
                SupabaseClient._offline_mode = True

        # Sort in-memory tasks newest first
        tasks = list(self._mem_tasks.values())
        tasks.sort(key=lambda t: t.created_at, reverse=True)
        return tasks

    def update_task_status(
        self,
        task_id: str,
        status: TaskStatus,
        pr_number: Optional[int] = None,
        pr_url: Optional[str] = None,
        summary: Optional[str] = None,
        confidence_score: Optional[float] = None,
        verification_breakdown: Optional[dict[str, Any]] = None,
    ) -> TaskRecord | None:
        """Update a task's status and optional PR/verification details, returning the updated record."""
        now = datetime.now(timezone.utc).isoformat()
        update_dict: dict[str, Any] = {"status": status.value, "updated_at": now}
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
                    return record
            except Exception as e:
                logger.warning("Supabase update_task_status failed, falling back to memory: %s", e)
                SupabaseClient._offline_mode = True

        task = self._mem_tasks.get(task_id)
        if task:
            mem_update: dict[str, Any] = {"status": status, "updated_at": datetime.now(timezone.utc)}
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
        record = EpisodicMemoryRecord(
            id=str(uuid.uuid4()),
            repo_full_name=memory.repo_full_name,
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

        # Deduplicate identical lesson for same repo
        for existing in SupabaseClient._mem_memories:
            if (
                existing.repo_full_name == record.repo_full_name
                and existing.lesson.strip().lower() == record.lesson.strip().lower()
            ):
                return existing

        SupabaseClient._mem_memories.insert(0, record)
        SupabaseClient._persist_to_file()
        return record

    def list_episodic_memories(
        self,
        repo_full_name: Optional[str] = None,
        limit: int = 20,
    ) -> list[EpisodicMemoryRecord]:
        """List episodic memories, optionally filtered by repo (includes '*' global)."""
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

        if repo_full_name:
            records = [
                r for r in records if r.repo_full_name in (repo_full_name, "*")
            ]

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

