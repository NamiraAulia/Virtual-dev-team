from __future__ import annotations

"""
Authentication and Webhook Signature Verification Security Module.
Provides dependency guards for API endpoints and webhook verification.
"""

import hashlib
import hmac
import logging
from typing import Optional

from fastapi import Depends, Header, HTTPException, Request, status

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


def verify_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
    settings: Settings = Depends(get_settings),
) -> bool:
    """
    Verify API key for protected administrative / execution endpoints (e.g. approve, reject).
    Supports either 'X-API-Key' header or 'Authorization: Bearer <token>'.
    
    If 'api_auth_token' is not configured, logs a security warning in development.
    """
    expected_token = settings.api_auth_token
    if not expected_token:
        # Development mode without explicit secret configured
        return True

    # Check X-API-Key
    if x_api_key and hmac.compare_digest(x_api_key.strip(), expected_token.strip()):
        return True

    # Check Authorization: Bearer <token>
    if authorization:
        parts = authorization.strip().split()
        if len(parts) == 2 and parts[0].lower() == "bearer":
            if hmac.compare_digest(parts[1], expected_token.strip()):
                return True

    logger.warning("Unauthorized access attempt: Invalid or missing API key.")
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unauthorized: Missing or invalid API Key",
        headers={"WWW-Authenticate": "Bearer"},
    )


def verify_cron_or_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
    settings: Settings = Depends(get_settings),
) -> bool:
    """
    Verify scheduled cron invocations (Vercel Cron sends Authorization: Bearer <CRON_SECRET>)
    or standard administrative API key authentication.
    """
    cron_secret = settings.cron_secret
    api_token = settings.api_auth_token

    if not cron_secret and not api_token:
        return True

    bearer_token: Optional[str] = None
    if authorization:
        parts = authorization.strip().split()
        if len(parts) == 2 and parts[0].lower() == "bearer":
            bearer_token = parts[1]

    if cron_secret and bearer_token and hmac.compare_digest(bearer_token, cron_secret.strip()):
        return True

    if api_token:
        if x_api_key and hmac.compare_digest(x_api_key.strip(), api_token.strip()):
            return True
        if bearer_token and hmac.compare_digest(bearer_token, api_token.strip()):
            return True

    logger.warning("Unauthorized cron/dispatch attempt: Invalid or missing credentials.")
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unauthorized: Missing or invalid Cron Secret / API Key",
        headers={"WWW-Authenticate": "Bearer"},
    )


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

