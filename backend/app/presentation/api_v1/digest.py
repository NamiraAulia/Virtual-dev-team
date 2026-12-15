from __future__ import annotations

"""
Morning Digest API Endpoint.

Allows the frontend or background cron schedulers to fetch and dispatch
the daily Morning Digest report.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.notifications.notifier import notifier
from app.infrastructure.security.auth import verify_api_key, verify_cron_or_api_key
from app.use_cases.morning_digest import MorningDigest, morning_digest_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/digest", tags=["digest"])


def get_db(settings: Settings = Depends(get_settings)) -> SupabaseClient:
    return SupabaseClient(url=settings.supabase_url, key=settings.supabase_service_role_key)


class DispatchResponse(BaseModel):
    status: str
    digest: MorningDigest
    dispatched_to: list[str]


@router.get("/morning", response_model=MorningDigest)
async def get_morning_digest(
    language: str = "id",
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _authorized: bool = Depends(verify_api_key),
) -> MorningDigest:
    """Compute and retrieve today's Morning Digest."""
    return await morning_digest_service.generate_digest(
        db=db,
        api_key=settings.google_generative_ai_api_key,
        language=language,
    )


async def _execute_digest_dispatch(
    language: str,
    db: SupabaseClient,
    settings: Settings,
) -> DispatchResponse:
    """Generate Morning Digest and push to all configured external notification channels."""
    digest = await morning_digest_service.generate_digest(
        db=db,
        api_key=settings.google_generative_ai_api_key,
        language=language,
    )

    dispatched: list[str] = ["internal_dashboard"]

    # Optional Discord Webhook Dispatch if configured in settings/env
    if settings.discord_webhook_url:
        sent_discord = await notifier.send_morning_digest(
            digest,
            webhook_url=settings.discord_webhook_url,
        )
        if sent_discord:
            dispatched.append("discord")

    # Optional Telegram Dispatch if configured in settings/env
    telegram_bot_token = getattr(settings, "telegram_bot_token", None)
    telegram_chat_id = getattr(settings, "telegram_chat_id", None)
    if telegram_bot_token and telegram_chat_id:
        try:
            import httpx
            tg_url = f"https://api.telegram.org/bot{telegram_bot_token}/sendMessage"
            async with httpx.AsyncClient() as client:
                await client.post(
                    tg_url,
                    json={
                        "chat_id": telegram_chat_id,
                        "text": digest.formatted_markdown,
                        "parse_mode": "Markdown",
                    },
                    timeout=5.0,
                )
            dispatched.append("telegram")
            logger.info("Morning Digest dispatched to Telegram chat %s", telegram_chat_id)
        except Exception as tg_err:
            logger.warning("Failed to dispatch digest to Telegram: %s", tg_err)

    return DispatchResponse(
        status="success",
        digest=digest,
        dispatched_to=dispatched,
    )


@router.post("/morning/dispatch", response_model=DispatchResponse)
async def dispatch_morning_digest(
    language: str = "id",
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _authorized: bool = Depends(verify_cron_or_api_key),
) -> DispatchResponse:
    """Generate and dispatch Morning Digest to external notification channels if configured."""
    return await _execute_digest_dispatch(language=language, db=db, settings=settings)


@router.get("/morning/cron", response_model=DispatchResponse)
async def cron_dispatch_morning_digest(
    language: str = "id",
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _authorized: bool = Depends(verify_cron_or_api_key),
) -> DispatchResponse:
    """GET endpoint for Vercel Cron / external schedulers to trigger Morning Digest push."""
    return await _execute_digest_dispatch(language=language, db=db, settings=settings)

