from __future__ import annotations

"""
Project & Agent State domain models.

Provides multi-project workspace isolation, token budget guardrails,
incremental scan checkpoints, and per-project Office 2D agent states.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

# pyrefly: ignore [missing-import]
from pydantic import BaseModel, Field, field_validator


class ProjectAutonomyLevel(str, Enum):
    """Per-project autonomy ceiling (prevents accidental auto-merge or patching)."""

    ANALYSIS_ONLY = "analysis_only"  # Real work project: read-only advisory, never patch/PR
    PR_ONLY = "pr_only"  # Personal project: proactive scan + self-heal up to Draft PR, NEVER auto-merge
    AUTO_MERGE = "auto_merge"  # Explicit opt-in for full L5 auto-merge + watchdog


class ProjectCreate(BaseModel):
    """Schema for registering a new isolated project/repository."""

    name: str = Field(..., min_length=1, max_length=120, description="Display name for the project")
    repo_full_name: str = Field(
        ...,
        pattern=r"^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+$",
        description="GitHub repository in 'owner/name' format",
    )

    @field_validator("repo_full_name", mode="before")
    @classmethod
    def normalize_repo_full_name(cls, value: object) -> object:
        """Accept full GitHub URLs or trailing slashes and normalize to 'owner/repo'."""
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        for prefix in ("https://github.com/", "http://github.com/", "github.com/"):
            if cleaned.lower().startswith(prefix):
                cleaned = cleaned[len(prefix):]
                break
        cleaned = cleaned.strip("/")
        if cleaned.endswith(".git"):
            cleaned = cleaned[:-4]
        parts = [p for p in cleaned.split("/") if p]
        if len(parts) >= 2:
            return f"{parts[0]}/{parts[1]}"
        return cleaned
    default_branch: str = Field(default="main", min_length=1, max_length=100)
    last_scanned_commit_sha: Optional[str] = Field(
        default=None,
        description="Baseline commit SHA to avoid cold-start full-repo scans",
    )
    daily_token_limit: int = Field(default=50000, ge=1000, le=5000000)
    max_proposed_tasks: int = Field(default=10, ge=1, le=100)
    discord_webhook_url: Optional[str] = Field(default=None)
    autonomy_level: ProjectAutonomyLevel = Field(
        default=ProjectAutonomyLevel.PR_ONLY,
        description="Per-project ceiling: analysis_only | pr_only (default) | auto_merge",
    )
    is_active: bool = Field(default=True)


class ProjectUpdate(BaseModel):
    """Schema for updating project configuration."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    default_branch: Optional[str] = Field(default=None, min_length=1, max_length=100)
    last_scanned_commit_sha: Optional[str] = None
    daily_token_limit: Optional[int] = Field(default=None, ge=1000, le=5000000)
    tokens_used_today: Optional[int] = Field(default=None, ge=0)
    max_proposed_tasks: Optional[int] = Field(default=None, ge=1, le=100)
    discord_webhook_url: Optional[str] = None
    autonomy_level: Optional[ProjectAutonomyLevel] = None
    last_health_report: Optional[dict[str, Any]] = None
    last_business_logic: Optional[dict[str, Any]] = None
    is_active: Optional[bool] = None


class ProjectRecord(ProjectCreate):
    """Persisted project workspace record."""

    id: str
    tokens_used_today: int = Field(default=0, ge=0)
    last_health_report: Optional[dict[str, Any]] = None
    last_business_logic: Optional[dict[str, Any]] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AgentStateRecord(BaseModel):
    """Realtime desk state for an agent role inside a specific project."""

    project_id: str
    role: str = Field(..., description="PM | Developer | QA")
    status: str = Field(default="idle", description="idle | scanning | discussing | coding | reviewing")
    current_task_id: Optional[str] = None
    message: Optional[str] = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
