"""
Task domain models.

Defines the data shapes for task creation (input), task records (DB row),
and the task lifecycle status enum.
"""

from datetime import datetime
from enum import Enum
from typing import Optional

# pyrefly: ignore [missing-import]
from pydantic import BaseModel, Field


class ExecutionMode(str, Enum):
    """Execution boundary for a task."""

    ANALYSIS_ONLY = "analysis_only"
    PLAN_THEN_PATCH = "plan_then_patch"
    AUTONOMOUS = "autonomous"


class AnalysisType(str, Enum):
    """Analytical lens used when formulating the StandardPlan."""

    BUG_RCA = "bug_rca"
    FEATURE_ANALYSIS = "feature_analysis"
    GAP_ANALYSIS = "gap_analysis"
    CODEBASE_ONBOARDING = "codebase_onboarding"


class TaskStatus(str, Enum):
    """Lifecycle states of a maintenance task."""

    PROPOSED = "proposed"
    PENDING = "pending"
    EXPLORING = "exploring"
    PLAN_READY = "plan_ready"
    ANALYSIS_COMPLETED = "analysis_completed"
    PATCH_READY = "patch_ready"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    PR_CREATED = "pr_created"
    MERGED_DEPLOYING = "merged_deploying"
    HEALED_VERIFIED = "healed_verified"
    AUTO_ROLLED_BACK = "auto_rolled_back"
    REJECTED = "rejected"


class TaskCreate(BaseModel):
    """Schema for creating a new task via the API."""

    title: str = Field(..., min_length=1, max_length=200, description="Short title for the task")
    description: str = Field(..., min_length=1, description="Detailed bug report or task instruction")
    repo_full_name: str = Field(
        ...,
        pattern=r"^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+$",
        description="GitHub repo in 'owner/name' format",
    )
    project_id: Optional[str] = Field(default=None, description="Owning project ID for workspace isolation")
    source: str = Field(default="manual", description="Origin: manual | webhook | scanner")
    fingerprint: Optional[str] = Field(default=None, description="Deduplication key for scanner findings")
    execution_mode: ExecutionMode = Field(
        default=ExecutionMode.PLAN_THEN_PATCH,
        description="Execution boundary: analysis_only | plan_then_patch | autonomous",
    )
    analysis_type: AnalysisType = Field(
        default=AnalysisType.BUG_RCA,
        description="Analytical template: bug_rca | feature_analysis | gap_analysis | codebase_onboarding",
    )
    business_context: Optional[str] = Field(
        default=None,
        description="Optional business requirement, PRD excerpt, or stakeholder request context",
    )
    initial_status: Optional[TaskStatus] = Field(
        default=None,
        description="Optional initial status (defaults to 'pending'; scanner uses 'proposed')",
    )


class TaskRecord(BaseModel):
    """Schema representing a task row stored in Supabase."""

    id: str
    title: str
    description: str
    repo_full_name: str
    project_id: Optional[str] = None
    source: str = "manual"
    fingerprint: Optional[str] = None
    execution_mode: ExecutionMode = ExecutionMode.PLAN_THEN_PATCH
    analysis_type: AnalysisType = AnalysisType.BUG_RCA
    business_context: Optional[str] = None
    status: TaskStatus
    pr_number: Optional[int] = None
    pr_url: Optional[str] = None
    summary: Optional[str] = None
    confidence_score: Optional[float] = None
    verification_breakdown: Optional[dict] = None
    created_at: datetime
    updated_at: datetime
