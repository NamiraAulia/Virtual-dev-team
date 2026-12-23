"""
Application Ports (Interfaces) for Use Cases.

Defines structural Protocols so use cases depend on abstractions rather than
concrete infrastructure implementations (Clean Architecture Dependency Rule).
Existing infrastructure classes and test mocks satisfy these Protocols
without requiring explicit inheritance.
"""

from __future__ import annotations

from typing import Any, Callable, Protocol, runtime_checkable

from app.domain.patch import PatchRecord, PatchSet
from app.domain.plan import StandardPlan
from app.domain.task import TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry


@runtime_checkable
class TaskRepositoryPort(Protocol):
    """Persistence port for tasks, plans, patches, logs, and budget tracking."""

    def get_task(self, task_id: str) -> TaskRecord | None: ...

    def update_task_status(
        self,
        task_id: str,
        status: TaskStatus,
        summary: str | None = None,
        pr_url: str | None = None,
        verification_breakdown: dict[str, Any] | None = None,
    ) -> TaskRecord: ...

    def get_plan(self, task_id: str) -> StandardPlan | None: ...

    def save_patches(self, task_id: str, patch_set: PatchSet) -> list[PatchRecord]: ...

    def append_task_log(self, task_id: str, entry: TaskLogEntry) -> Any: ...

    def get_task_logs(self, task_id: str, limit: int = 50) -> list[TaskLogEntry]: ...

    def get_daily_token_cost_usd(self) -> float: ...


@runtime_checkable
class RepoHostPort(Protocol):
    """Source-code hosting & repository access port (e.g. GitHub)."""

    def read_file(self, path: str, ref: str | None = None) -> str: ...

    def read_full_file(self, file_path: str) -> dict: ...

    def list_files(self, path: str = "", ref: str | None = None) -> list[str]: ...

    def create_branch_and_pr(
        self,
        branch_name: str,
        title: str,
        body: str,
        patches: list[Any],
        draft: bool = False,
    ) -> str: ...


@runtime_checkable
class EventPublisherPort(Protocol):
    """Real-time task event bus port (e.g. SSE publisher)."""

    async def publish(self, task_id: str, event_type: str, data: dict[str, Any]) -> None: ...


@runtime_checkable
class NotifierPort(Protocol):
    """Outbound notification port (e.g. Discord webhook)."""

    async def notify_patch_ready(
        self,
        task: TaskRecord,
        patch_set: PatchSet,
        language: str = "en",
    ) -> Any: ...


@runtime_checkable
class AIEnginePort(Protocol):
    """AI exploration & patch generation engine port."""

    def explore_and_generate_patch(
        self,
        task: TaskRecord,
        github_adapter: Any,
        log_callback: Callable[[TaskLogEntry], None] | None = None,
        language: str = "en",
        plan_context: str | None = None,
        plan_affected_files: list[str] | None = None,
        ci_feedback: str | None = None,
        on_turn_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> PatchSet: ...
