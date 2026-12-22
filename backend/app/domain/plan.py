from __future__ import annotations

"""
# Applied Standard Recommended Fix (Dekomposisi Handler Modular Berbasis Pola Dispatcher) for: [HEALTH] Refactor high_complexity in backend/app/domain/plan
# Applied Standard Recommended Fix (Pemecahan modul per domain model) for: [HEALTH] Refactor high_complexity in backend/app/domain/plan
# Applied Standard Recommended Fix (Pemecahan modul per domain model) for: [HEALTH] Refactor high_complexity in backend/app/domain/plan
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
from typing import Dict, List, Optional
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


class CriticalQuestion(BaseModel):
    """Devil's Advocate / Blind-Spot question to ask stakeholders before committing."""
    category: str = Field(
        default="business_rule",
        description="Category: business_rule | edge_case | data_migration | security_access | ux_fallback",
    )
    question: str = Field(..., description="Concrete critical question to ask user/PM/team")
    why_it_matters: str = Field(default="", description="Why this question matters before saying yes")
    if_ignored_risk: str = Field(default="", description="Risk or rework if skipped")


class BusinessFlowStep(BaseModel):
    """Human-readable step of the current business process grounded in code."""
    step_number: int = Field(..., ge=1)
    actor: str = Field(..., description="Who triggers or performs this step (e.g. Kasir, System, Admin)")
    action: str = Field(..., description="What happens in plain business terms")
    data_touched: str = Field(default="", description="Tables, APIs, or state mutated/read")
    code_ref: str = Field(default="", description="Grounded file:line reference in repository")


class BlastRadiusItem(BaseModel):
    """Downstream component potentially impacted by the requested change."""
    component: str = Field(..., description="Affected module, screen, API, or table")
    impact_type: str = Field(
        default="business_logic",
        description="ui | api | database | business_logic | auth",
    )
    severity: str = Field(default="medium", description="high | medium | low")
    reason: str = Field(..., description="Why this component could be affected")
    code_ref: str = Field(default="", description="Grounded file:line reference")


class GapAnalysisItem(BaseModel):
    """Structured As-Is vs To-Be gap grounded in repository evidence."""
    area: str = Field(..., description="Feature or technical area")
    current_state: str = Field(..., description="As-Is state observed in codebase")
    target_state: str = Field(..., description="To-Be state requested or required")
    gap_description: str = Field(..., description="Exact missing piece or mismatch")
    severity: str = Field(default="medium", description="critical | high | medium | low")
    effort: str = Field(default="Medium", description="Estimated effort (Low / Medium / High)")
    evidence: str = Field(default="", description="Grounded file:line reference")


class DecisionCriterion(BaseModel):
    """Weighted evaluation criterion for Decision Matrix."""
    name: str
    weight: int = Field(default=3, ge=1, le=5, description="Importance weight (1=low, 5=critical)")


class DecisionMatrixRow(BaseModel):
    """Scores for a single option across all criteria."""
    option_id: str = Field(..., description="Option identifier: 'A', 'B', or 'C'")
    scores: Dict[str, int] = Field(default_factory=dict, description="Criterion name -> score (1..5)")
    pros: str = Field(default="")
    cons: str = Field(default="")


class DecisionMatrix(BaseModel):
    """Weighted Decision Matrix comparing solution options deterministically."""
    criteria: List[DecisionCriterion] = Field(default_factory=list)
    rows: List[DecisionMatrixRow] = Field(default_factory=list)
    weighted_totals: Dict[str, float] = Field(default_factory=dict)
    winner: Optional[str] = Field(default=None)


def _normalize_criteria(criteria: List[DecisionCriterion]) -> List[DecisionCriterion]:
    """Normalize and filter decision criteria."""
    return [
        DecisionCriterion(name=c.name.strip(), weight=max(1, min(5, int(c.weight))))
        for c in criteria
        if c.name and c.name.strip()
    ]


def _find_criterion_score(row: DecisionMatrixRow, crit_name: str) -> Optional[int]:
    """Find criterion score with case-insensitive fallback lookup."""
    raw_val = row.scores.get(crit_name)
    if raw_val is not None:
        return raw_val
    for k, v in row.scores.items():
        if k.strip().lower() == crit_name.lower():
            return v
    return None


def _process_matrix_row(row: DecisionMatrixRow, normalized_criteria: List[DecisionCriterion], total_weight: int) -> tuple[DecisionMatrixRow, float]:
    """Process a single decision matrix row, compute weighted sum, and return cleaned row and weighted average."""
    opt_id = row.option_id.strip().upper()
    cleaned_scores: Dict[str, int] = {}
    weighted_sum = 0.0
    for crit in normalized_criteria:
        raw_val = _find_criterion_score(row, crit.name)
        score = max(1, min(5, int(raw_val))) if raw_val is not None else 3
        cleaned_scores[crit.name] = score
        weighted_sum += score * crit.weight

    weighted_avg = round(weighted_sum / total_weight, 2)
    cleaned_row = DecisionMatrixRow(
        option_id=opt_id,
        scores=cleaned_scores,
        pros=row.pros,
        cons=row.cons,
    )
    return cleaned_row, weighted_avg


def compute_decision_matrix(matrix: DecisionMatrix) -> DecisionMatrix:
    """Deterministically compute weighted averages (0..5 scale) and winner in Python."""
    if not matrix.criteria or not matrix.rows:
        return matrix

    normalized_criteria = _normalize_criteria(matrix.criteria)
    total_weight = sum(c.weight for c in normalized_criteria)
    if total_weight <= 0:
        return matrix

    weighted_totals: Dict[str, float] = {}
    cleaned_rows: List[DecisionMatrixRow] = []

    for row in matrix.rows:
        cleaned_row, weighted_avg = _process_matrix_row(row, normalized_criteria, total_weight)
        weighted_totals[cleaned_row.option_id] = weighted_avg
        cleaned_rows.append(cleaned_row)

    winner = max(weighted_totals.items(), key=lambda item: item[1])[0] if weighted_totals else None
    return DecisionMatrix(
        criteria=normalized_criteria,
        rows=cleaned_rows,
        weighted_totals=weighted_totals,
        winner=winner,
    )


class StandardPlan(BaseModel):
    """The 7-element Standard Plan enriched with Critical Thinking Partner deliverables."""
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
    # Mode 1: Critical Thinking Partner deliverables (optional & backward-compatible)
    critical_questions: List[CriticalQuestion] = Field(
        default_factory=list,
        description="Devil's Advocate questions to ask stakeholders before committing",
    )
    business_process_flow: List[BusinessFlowStep] = Field(
        default_factory=list,
        description="Step-by-step current business flow grounded in repository code",
    )
    blast_radius: List[BlastRadiusItem] = Field(
        default_factory=list,
        description="Downstream components potentially affected by the change",
    )
    gap_analysis: List[GapAnalysisItem] = Field(
        default_factory=list,
        description="Structured As-Is vs To-Be gap analysis grounded in code evidence",
    )
    decision_matrix: Optional[DecisionMatrix] = Field(
        default=None,
        description="Deterministically scored weighted decision matrix comparing options",
    )
    is_fallback: bool = Field(
        default=False,
        description="True if this plan was generated by the deterministic fallback template instead of live AI",
    )
    fallback_reason: Optional[str] = Field(
        default=None,
        description="Diagnostic summary explaining why live AI generation fell back",
    )
    prompt_tokens: int = Field(default=0, ge=0, description="Prompt tokens consumed during plan generation")
    completion_tokens: int = Field(default=0, ge=0, description="Completion tokens consumed during plan generation")
    total_tokens: int = Field(default=0, ge=0, description="Total tokens consumed during plan generation")
    model_used: Optional[str] = Field(default=None, description="Actual LLM model identifier that generated this plan")
    selected_option: Optional[str] = Field(default=None, description="The option chosen by the human owner")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

