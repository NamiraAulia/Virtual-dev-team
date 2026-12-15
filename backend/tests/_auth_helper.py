"""Shared test helper providing valid API headers when `API_AUTH_TOKEN` is configured in `.env`."""

from app.config import get_settings


def auth_headers() -> dict[str, str]:
    token = (get_settings().api_auth_token or "").strip()
    return {"X-API-Key": token} if token else {}
