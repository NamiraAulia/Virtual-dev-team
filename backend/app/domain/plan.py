from __future__ import annotations

"""
Standard Plan Domain Models conforming to Section 7 of the specification:
1. Problem Summary
2. Knowns and Unknowns
3. Options A, B, and C
4. Impact Matrix (Functionality, Data, Performance, Security)
5. Recommendation & Reason
6. Test Suggestions (from QA)
7. Questions for Owner
"""

from datetime import datetime, timezone
from typing import List, Optional
from pydantic import BaseModel, Field


class PlanOption(BaseModel):
    """A solution option (e.g. Option A, B, or C)."""
    id: str = Field(..., description="Option identifier: 'A', 'B', or 'C'")
    title: str = Field(..., description="Short name of the solution approach")
    steps: List[str] = Field(default_factory=list, description="Step-by-step implementation plan")
    affected_files: List[str] = Field(default_factory=list, description="List of files to be changed")
    estimated_effort: str = Field(..., description="Estimated effort, e.g. 'Low (15 mins)', 'Medium', 'High'")
    risks: str = Field(..., description="Potential risks or regressions with this option")


class ImpactAssessment(BaseModel):
    """Impact analysis across core dimensions."""
    functionality: str = Field(..., description="Impact on user flows and other features")
    data_integrity: str = Field(..., description="Impact on database schema, storage, or cache")
    performance: str = Field(..., description="Resource consumption, latency, and memory impact")
    security: str = Field(..., description="Impact on sanitization, auth, and permissions")


class StandardPlan(BaseModel):
    """The 7-element Standard Plan required before any code patch is generated."""
    task_id: str
    problem_summary: str
    knowns: List[str] = Field(default_factory=list, description="What the virtual team knows for certain")
    unknowns: List[str] = Field(default_factory=list, description="What the team is unsure about and needs to verify")
    options: List[PlanOption] = Field(..., min_length=1, description="Comparative solution options (A, B, and C)")
    impact: ImpactAssessment
    recommendation: str = Field(..., description="Recommended option (e.g. 'Option B')")
    recommendation_reason: str = Field(..., description="Rationale for the recommendation")
    test_suggestions: List[str] = Field(default_factory=list, description="Recommended test cases by QA")
    questions_for_owner: List[str] = Field(default_factory=list, description="Questions for the project owner")
    selected_option: Optional[str] = Field(default=None, description="The option chosen by the human owner")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

