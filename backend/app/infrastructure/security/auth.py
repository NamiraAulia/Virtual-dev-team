from __future__ import annotations

"""
Authentication and Webhook Signature Verification Security Module.

Two accepted credentials for protected `/api/v1` endpoints:
1. Machine API key  : `X-API-Key: <API_AUTH_TOKEN>` or `Authorization: Bearer <API_AUTH_TOKEN>`
                      (scripts, CI, GitHub Actions).
2. Owner login (JWT): `Authorization: Bearer <Supabase access_token>` from the dashboard login.
                      Verified server-side against Supabase Auth (`/auth/v1/user`) and authorized
                      only if the email is in `OWNER_EMAILS` (server-controlled allowlist —
                      never user-editable metadata).

If neither `API_AUTH_TOKEN` nor `OWNER_EMAILS` is configured, endpoints stay open for local
development ONLY. On Vercel the guard fails closed (HTTP 503) instead of running unprotected.
"""

import hashlib
import hmac
import logging
import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

import httpx
from fastapi import Depends, Header, HTTPException, Request, status

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

_USER_CACHE_TTL_SECONDS = 60.0
_USER_CACHE_MAX = 256
_user_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_cache_lock = threading.Lock()


@dataclass(frozen=True)
class Principal:
    """Authenticated caller identity (used for audit trails such as `approved_by`)."""

    kind: str  # "api_key" | "owner" | "cron" | "dev"
    subject: str  # email for owners, label for machine credentials
    user_id: Optional[str] = None

    def __bool__(self) -> bool:  # keeps backward compatibility with `-> bool` guards
        return True


DEV_PRINCIPAL = Principal(kind="dev", subject="dev-mode (auth disabled)")


def parse_owner_emails(raw: Optional[str]) -> set[str]:
    return {e.strip().lower() for e in (raw or "").split(",") if e.strip()}


def _is_deployed() -> bool:
    return bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))


def _extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.strip().split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return None


def _looks_like_jwt(token: str) -> bool:
    return token.count(".") == 2 and len(token) > 40


def fetch_supabase_user(token: str, settings: Settings) -> Optional[dict[str, Any]]:
    """Validate a Supabase access token server-side. Returns the user dict or None."""
    key = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.monotonic()
    with _cache_lock:
        cached = _user_cache.get(key)
        if cached and cached[0] > now:
            return cached[1]

    base_url = (settings.supabase_url or "").rstrip("/")
    api_key = settings.supabase_service_role_key
    if not base_url or not api_key:
        return None
    try:
        resp = httpx.get(
            f"{base_url}/auth/v1/user",
            headers={"apikey": api_key, "Authorization": f"Bearer {token}"},
            timeout=5.0,
        )
    except httpx.HTTPError as err:
        logger.warning("Supabase Auth verification unavailable: %s", type(err).__name__)
        return None
    if resp.status_code != 200:
        return None
    user = resp.json()
    with _cache_lock:
        if len(_user_cache) >= _USER_CACHE_MAX:
            _user_cache.clear()
        _user_cache[key] = (now + _USER_CACHE_TTL_SECONDS, user)
    return user


def _resolve_owner(token: str, settings: Settings) -> Optional[Principal]:
    owners = parse_owner_emails(getattr(settings, "owner_emails", None))
    if not owners or not _looks_like_jwt(token):
        return None
    user = fetch_supabase_user(token, settings)
    if not user:
        return None
    email = (user.get("email") or "").strip().lower()
    if email not in owners:
        logger.warning("Authenticated Supabase user is not in OWNER_EMAILS allowlist.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: this account is not an authorized Owner",
        )
    return Principal(kind="owner", subject=email, user_id=user.get("id"))


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _dev_mode_or_fail_closed() -> Principal:
    if _is_deployed():
        logger.error("Auth not configured on a deployed environment; refusing request.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server auth is not configured (set API_AUTH_TOKEN and/or OWNER_EMAILS).",
        )
    return DEV_PRINCIPAL


def verify_api_key(
    request: Request = None,  # type: ignore[assignment]
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
    settings: Settings = Depends(get_settings),
) -> Principal:
    """Guard for protected endpoints: accepts machine API key or Owner Supabase JWT."""
    api_token = (getattr(settings, "api_auth_token", None) or "").strip()
    owners = parse_owner_emails(getattr(settings, "owner_emails", None))
    if not api_token and not owners:
        return _dev_mode_or_fail_closed()

    bearer = _extract_bearer(authorization)
    # EventSource cannot send headers: allow `?access_token=` for SSE stream endpoints only.
    if not bearer and request is not None and request.url.path.endswith("/stream"):
        bearer = request.query_params.get("access_token")

    if api_token:
        if x_api_key and hmac.compare_digest(x_api_key.strip(), api_token):
            return Principal(kind="api_key", subject="api-key")
        if bearer and hmac.compare_digest(bearer, api_token):
            return Principal(kind="api_key", subject="api-key")

    if bearer:
        owner = _resolve_owner(bearer, settings)
        if owner:
            return owner

    logger.warning("Unauthorized access attempt: invalid or missing credentials.")
    raise _unauthorized("Unauthorized: Missing or invalid API Key / login session")


def verify_cron_or_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
    settings: Settings = Depends(get_settings),
) -> Principal:
    """
    Verify scheduled cron invocations (Vercel Cron sends Authorization: Bearer <CRON_SECRET>),
    the administrative API key, or a logged-in Owner.
    """
    cron_secret = (getattr(settings, "cron_secret", None) or "").strip()
    api_token = (getattr(settings, "api_auth_token", None) or "").strip()
    owners = parse_owner_emails(getattr(settings, "owner_emails", None))

    if not cron_secret and not api_token and not owners:
        return _dev_mode_or_fail_closed()

    bearer = _extract_bearer(authorization)
    if cron_secret and bearer and hmac.compare_digest(bearer, cron_secret):
        return Principal(kind="cron", subject="cron")

    if api_token:
        if x_api_key and hmac.compare_digest(x_api_key.strip(), api_token):
            return Principal(kind="api_key", subject="api-key")
        if bearer and hmac.compare_digest(bearer, api_token):
            return Principal(kind="api_key", subject="api-key")

    if bearer:
        owner = _resolve_owner(bearer, settings)
        if owner:
            return owner

    logger.warning("Unauthorized cron/dispatch attempt: Invalid or missing credentials.")
    raise _unauthorized("Unauthorized: Missing or invalid Cron Secret / API Key")


async def verify_sentry_signature(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> bool:
    """
    Verify Sentry webhook HMAC-SHA256 signature if sentry_webhook_secret is configured.
    Sentry sends signature in the 'sentry-hook-signature' header.
    """
    secret = settings.sentry_webhook_secret
    if not secret:
        # If no secret configured, allow (with warning for audit)
        return True

    signature = request.headers.get("sentry-hook-signature")
    if not signature:
        logger.warning("Sentry webhook received without 'sentry-hook-signature' header.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: Missing Sentry webhook signature",
        )

    body = await request.body()
    computed = hmac.new(
        key=secret.encode("utf-8"),
        msg=body,
        digestmod=hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(computed, signature):
        logger.warning("Sentry webhook signature mismatch.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: Invalid Sentry webhook signature",
        )

    return True
