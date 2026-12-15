from __future__ import annotations

"""Auth introspection endpoint used by the dashboard login screen."""

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.infrastructure.security.auth import (
    Principal,
    _is_deployed,
    parse_owner_emails,
    verify_api_key,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class AuthConfigResponse(BaseModel):
    login_required: bool
    supabase_login_enabled: bool
    api_key_enabled: bool


class WhoAmIResponse(BaseModel):
    kind: str
    subject: str
    user_id: Optional[str] = None


@router.get("/config", response_model=AuthConfigResponse)
def get_auth_config(settings: Settings = Depends(get_settings)) -> AuthConfigResponse:
    """Public: tells the frontend which auth methods are enforced (no secrets exposed)."""
    has_owners = bool(parse_owner_emails(getattr(settings, "owner_emails", None)))
    has_api_key = bool((getattr(settings, "api_auth_token", None) or "").strip())
    login_required = has_owners or has_api_key or _is_deployed()
    return AuthConfigResponse(
        login_required=login_required,
        supabase_login_enabled=has_owners,
        api_key_enabled=has_api_key,
    )


@router.get("/me", response_model=WhoAmIResponse)
def who_am_i(principal: Principal = Depends(verify_api_key)) -> WhoAmIResponse:
    """Return the authenticated caller (401 if not logged in, 403 if not an Owner)."""
    return WhoAmIResponse(kind=principal.kind, subject=principal.subject, user_id=principal.user_id)
