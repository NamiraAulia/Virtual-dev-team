from __future__ import annotations

"""
Level 5 Safety & Emergency Kill Switch API (`/api/v1/safety`).

Protected by `verify_api_key` so only an authenticated Owner (Supabase JWT) or
machine admin (`API_AUTH_TOKEN`) can inspect spend or toggle the kill switch.
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.infrastructure.ai.safety_guard import (
    compute_token_spend,
    get_runtime_kill_switch,
    is_kill_switch_engaged,
    set_runtime_kill_switch,
)
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.security.auth import Principal, verify_api_key

router = APIRouter(
    prefix="/api/v1/safety",
    tags=["safety"],
    dependencies=[Depends(verify_api_key)],
)


def get_db(settings: Settings = Depends(get_settings)) -> SupabaseClient:
    return SupabaseClient(url=settings.supabase_url, key=settings.supabase_service_role_key)


class SafetyStatusResponse(BaseModel):
    autonomous_mode: bool
    autonomous_auto_merge: bool
    kill_switch_engaged: bool
    env_kill_switch: bool
    runtime_kill_switch: bool
    kill_switch_source: Optional[str] = None
    updated_by: Optional[str] = None
    reason: Optional[str] = None
    updated_at: Optional[datetime] = None
    daily_tokens: int
    daily_cost_usd: float
    daily_budget_usd: float
    budget_tripped: bool
    task_max_tokens: int
    max_loop_cycles: int


class KillSwitchToggleRequest(BaseModel):
    engaged: bool = Field(..., description="True to halt all autonomous actions immediately")
    reason: Optional[str] = Field(default=None, max_length=240)


def _build_status(db: SupabaseClient, settings: Settings) -> SafetyStatusResponse:
    rt = get_runtime_kill_switch()
    engaged, source = is_kill_switch_engaged(settings)
    spend = compute_token_spend(db)
    budget = float(getattr(settings, "autonomous_daily_budget_usd", 1.00))
    return SafetyStatusResponse(
        autonomous_mode=bool(getattr(settings, "autonomous_mode", False)),
        autonomous_auto_merge=bool(getattr(settings, "autonomous_auto_merge", False)),
        kill_switch_engaged=engaged,
        env_kill_switch=bool(getattr(settings, "autonomous_kill_switch", False)),
        runtime_kill_switch=rt.engaged,
        kill_switch_source=source,
        updated_by=rt.updated_by,
        reason=rt.reason,
        updated_at=rt.updated_at,
        daily_tokens=spend["daily_tokens"],
        daily_cost_usd=spend["daily_cost_usd"],
        daily_budget_usd=budget,
        budget_tripped=spend["daily_cost_usd"] >= budget,
        task_max_tokens=int(getattr(settings, "autonomous_task_max_tokens", 120_000)),
        max_loop_cycles=int(getattr(settings, "autonomous_max_loop_cycles", 3)),
    )


@router.get("/status", response_model=SafetyStatusResponse)
def get_safety_status(
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SafetyStatusResponse:
    """Return live kill switch, autonomous mode, and daily cost circuit breaker status."""
    return _build_status(db, settings)


@router.post("/kill-switch", response_model=SafetyStatusResponse)
def toggle_kill_switch(
    body: KillSwitchToggleRequest,
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    principal: Principal = Depends(verify_api_key),
) -> SafetyStatusResponse:
    """Engage or release the runtime emergency kill switch (audited with caller identity)."""
    set_runtime_kill_switch(
        body.engaged,
        actor=principal.subject,
        reason=body.reason,
    )
    return _build_status(db, settings)
