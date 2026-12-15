from __future__ import annotations

"""
Episodic Memory Domain Models (Phase 5).

Stores owner revision preferences, PR review lessons, and recurring architectural
constraints so the Virtual Dev Team avoids repeating past mistakes.
"""

from datetime import datetime, timezone
from typing import Optional
from pydantic import BaseModel, Field


class EpisodicMemoryCreate(BaseModel):
    """Input schema for creating an episodic memory entry."""

    repo_full_name: str = Field(default="*", description="Target repo ('owner/name') or '*' for global")
    project_id: Optional[str] = Field(default=None, description="Owning project ID for strict tenant isolation")
    source: str = Field(
        default="owner_revision",
        description="Origin: owner_revision | pr_review | ci_failure | auto_rollback | prod_verified | manual",
    )
    task_id: Optional[str] = Field(default=None, description="Related task ID if applicable")
    lesson: str = Field(..., min_length=3, max_length=1000, description="Sanitized lesson or owner preference")
    tags: list[str] = Field(default_factory=list, description="Optional category tags")


class EpisodicMemoryRecord(EpisodicMemoryCreate):
    """Persisted episodic memory record."""

    id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
