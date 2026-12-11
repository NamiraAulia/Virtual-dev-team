from __future__ import annotations

"""
Centralized application settings.
Loads environment variables from .env file using Pydantic BaseSettings.
"""

from functools import lru_cache
from typing import Optional
# pyrefly: ignore [missing-import]
from pydantic import Field, AliasChoices
# pyrefly: ignore [missing-import]
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    google_generative_ai_api_key: str = Field(
        ...,
        validation_alias=AliasChoices(
            "google_generative_ai_api_key",
            "gemini_api_key",
        ),
    )
    openrouter_api_key: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices(
            "openrouter_api_key",
            "open_router_api_key",
        ),
    )
    github_personal_access_token: str = Field(
        ...,
        validation_alias=AliasChoices(
            "github_personal_access_token",
            "github_token",
        ),
    )
    supabase_url: str = Field(
        ...,
        validation_alias=AliasChoices(
            "supabase_url",
            "next_public_supabase_url",
            "vite_supabase_url",
        ),
    )
    supabase_service_role_key: str = Field(
        ...,
        validation_alias=AliasChoices(
            "supabase_service_role_key",
            "supabase_key",
            "next_public_supabase_publishable_key",
        ),
    )

    # Default target repository — can be overridden per task or environment
    target_repo: str = Field(
        default="NamiraAulia/gopos-app",
        validation_alias=AliasChoices("target_repo", "github_repo"),
    )

    # Security & Protection Settings
    api_auth_token: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("api_auth_token", "virtual_dev_team_api_token"),
    )
    sentry_dsn: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("sentry_dsn"),
    )
    sentry_webhook_secret: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("sentry_webhook_secret"),
    )
    discord_webhook_url: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("discord_webhook_url", "discord_alert_webhook"),
    )
    cron_secret: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("cron_secret"),
    )
    read_only_mode: bool = Field(
        default=False,
        validation_alias=AliasChoices("read_only_mode", "mode_intip"),
    )
    cors_allowed_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
        ],
        validation_alias=AliasChoices("cors_allowed_origins"),
    )


def get_settings() -> Settings:
    """Application settings accessor (re-reads .env so token updates take effect immediately)."""
    return Settings()
