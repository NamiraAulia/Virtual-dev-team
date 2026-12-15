"""
Domain layer — Pydantic schemas for the Autonomous AI Dev Engine.

Re-exports all domain models for convenient importing:
    from app.domain import TaskCreate, TaskRecord, PatchAction, PatchSet, TaskLogEntry
"""

from app.domain.patch import PatchAction, PatchProposal, PatchRecord, PatchSet
from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
from app.domain.project import AgentStateRecord, ProjectCreate, ProjectRecord, ProjectUpdate
from app.domain.task import TaskCreate, TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry

__all__ = [
    "ProjectCreate",
    "ProjectUpdate",
    "ProjectRecord",
    "AgentStateRecord",
    "TaskCreate",
    "TaskRecord",
    "TaskStatus",
    "PatchAction",
    "PatchProposal",
    "PatchSet",
    "PatchRecord",
    "TaskLogEntry",
    "PlanOption",
    "ImpactAssessment",
    "StandardPlan",
]

