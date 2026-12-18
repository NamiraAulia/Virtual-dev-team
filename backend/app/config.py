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
    openai_compatible_api_key: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices(
            "openai_compatible_api_key",
            "freepi_api_key",
        ),
    )
    openai_compatible_base_url: str = Field(
        default="https://inference.freepi.ai/v1",
        validation_alias=AliasChoices(
            "openai_compatible_base_url",
            "freepi_base_url",
        ),
    )
    openai_compatible_model: str = Field(
        default="deepseek-v4.1-flash",
        validation_alias=AliasChoices(
            "openai_compatible_model",
            "freepi_model",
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
    # Comma-separated allowlist of Supabase Auth emails allowed to act as Owner (login via JWT)
    owner_emails: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("owner_emails"),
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
    discord_public_key: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("discord_public_key"),
    )
    discord_application_id: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("discord_application_id", "discord_app_id"),
    )
    discord_bot_token: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("discord_bot_token"),
    )
    cron_secret: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("cron_secret"),
    )
    read_only_mode: bool = Field(
        default=False,
        validation_alias=AliasChoices("read_only_mode", "mode_intip"),
    )
    # Level 5 Autonomous Safety & Kill Switch Settings (Lab 3)
    autonomous_mode: bool = Field(
        default=False,
        validation_alias=AliasChoices("autonomous_mode"),
    )
    autonomous_auto_merge: bool = Field(
        default=False,
        validation_alias=AliasChoices("autonomous_auto_merge"),
    )
    autonomous_kill_switch: bool = Field(
        default=False,
        validation_alias=AliasChoices("autonomous_kill_switch"),
    )
    autonomous_daily_budget_usd: float = Field(
        default=1.00,
        validation_alias=AliasChoices("autonomous_daily_budget_usd"),
    )
    autonomous_task_max_tokens: int = Field(
        default=120_000,
        validation_alias=AliasChoices("autonomous_task_max_tokens"),
    )
    autonomous_max_loop_cycles: int = Field(
        default=3,
        validation_alias=AliasChoices("autonomous_max_loop_cycles"),
    )
    autonomous_watchdog_window_minutes: int = Field(
        default=20,
        validation_alias=AliasChoices("autonomous_watchdog_window_minutes"),
    )
    sandbox_workspace_dir: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("sandbox_workspace_dir"),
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
