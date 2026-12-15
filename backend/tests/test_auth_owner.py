"""Owner login (Supabase JWT) + API key + fail-closed tests for the auth guard."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.infrastructure.security import auth
from app.infrastructure.security.auth import verify_api_key, verify_cron_or_api_key

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyLTEiLCJlbWFpbCI6Im93bmVyQGV4YW1wbGUuY29tIn0.signature-part"


def _settings(api_token=None, owners=None, cron=None):
    return SimpleNamespace(
        api_auth_token=api_token,
        owner_emails=owners,
        cron_secret=cron,
        supabase_url="http://supabase.local",
        supabase_service_role_key="service-key",
    )


def _request(path="/api/v1/tasks", query=None):
    return SimpleNamespace(url=SimpleNamespace(path=path), query_params=query or {})


class TestOwnerAuth(unittest.TestCase):
    def setUp(self):
        auth._user_cache.clear()
        self._env = patch.dict(os.environ, {}, clear=False)
        self._env.start()
        os.environ.pop("VERCEL", None)
        os.environ.pop("VERCEL_ENV", None)

    def tearDown(self):
        self._env.stop()

    def test_dev_mode_open_locally_but_fail_closed_on_vercel(self):
        p = verify_api_key(request=None, x_api_key=None, authorization=None, settings=_settings())
        self.assertEqual(p.kind, "dev")
        os.environ["VERCEL"] = "1"
        with self.assertRaises(HTTPException) as ctx:
            verify_api_key(request=None, x_api_key=None, authorization=None, settings=_settings())
        self.assertEqual(ctx.exception.status_code, 503)

    @patch("app.infrastructure.security.auth.fetch_supabase_user")
    def test_owner_jwt_is_accepted(self, mock_fetch):
        mock_fetch.return_value = {"id": "user-1", "email": "Owner@Example.com"}
        p = verify_api_key(
            request=_request(), x_api_key=None, authorization=f"Bearer {JWT}",
            settings=_settings(owners="owner@example.com"),
        )
        self.assertEqual((p.kind, p.subject, p.user_id), ("owner", "owner@example.com", "user-1"))

    @patch("app.infrastructure.security.auth.fetch_supabase_user")
    def test_non_owner_jwt_is_forbidden(self, mock_fetch):
        mock_fetch.return_value = {"id": "user-2", "email": "stranger@example.com"}
        with self.assertRaises(HTTPException) as ctx:
            verify_api_key(
                request=_request(), x_api_key=None, authorization=f"Bearer {JWT}",
                settings=_settings(owners="owner@example.com"),
            )
        self.assertEqual(ctx.exception.status_code, 403)

    @patch("app.infrastructure.security.auth.fetch_supabase_user", return_value=None)
    def test_invalid_or_missing_credentials_are_unauthorized(self, _mock):
        for header in (None, f"Bearer {JWT}", "Bearer wrong"):
            with self.assertRaises(HTTPException) as ctx:
                verify_api_key(
                    request=_request(), x_api_key=None, authorization=header,
                    settings=_settings(api_token="machine-key", owners="owner@example.com"),
                )
            self.assertEqual(ctx.exception.status_code, 401, header)

    def test_machine_api_key_still_works_with_owner_login_enabled(self):
        p = verify_api_key(
            request=_request(), x_api_key="machine-key", authorization=None,
            settings=_settings(api_token="machine-key", owners="owner@example.com"),
        )
        self.assertEqual(p.kind, "api_key")

    @patch("app.infrastructure.security.auth.fetch_supabase_user")
    def test_access_token_query_param_only_for_stream(self, mock_fetch):
        mock_fetch.return_value = {"id": "user-1", "email": "owner@example.com"}
        s = _settings(owners="owner@example.com")
        p = verify_api_key(
            request=_request("/api/v1/tasks/t1/stream", {"access_token": JWT}),
            x_api_key=None, authorization=None, settings=s,
        )
        self.assertEqual(p.kind, "owner")
        with self.assertRaises(HTTPException):
            verify_api_key(
                request=_request("/api/v1/tasks/t1", {"access_token": JWT}),
                x_api_key=None, authorization=None, settings=s,
            )

    @patch("app.infrastructure.security.auth.fetch_supabase_user")
    def test_cron_guard_accepts_cron_secret_and_owner(self, mock_fetch):
        mock_fetch.return_value = {"id": "user-1", "email": "owner@example.com"}
        s = _settings(cron="cron-secret", owners="owner@example.com")
        self.assertEqual(verify_cron_or_api_key(x_api_key=None, authorization="Bearer cron-secret", settings=s).kind, "cron")
        self.assertEqual(verify_cron_or_api_key(x_api_key=None, authorization=f"Bearer {JWT}", settings=s).kind, "owner")

    @patch("app.infrastructure.security.auth.httpx.get")
    def test_supabase_user_lookup_is_cached(self, mock_get):
        mock_get.return_value = MagicMock(status_code=200, json=lambda: {"id": "u", "email": "owner@example.com"})
        s = _settings(owners="owner@example.com")
        auth.fetch_supabase_user(JWT, s)
        auth.fetch_supabase_user(JWT, s)
        self.assertEqual(mock_get.call_count, 1)
        self.assertEqual(mock_get.call_args.kwargs["headers"]["Authorization"], f"Bearer {JWT}")

    @patch("app.infrastructure.security.auth.fetch_supabase_user")
    def test_http_routes_enforce_auth_and_expose_config(self, mock_fetch):
        from fastapi.testclient import TestClient
        from app.config import get_settings
        from app.main import app

        base_settings = get_settings().model_copy(
            update={"api_auth_token": "route-key", "owner_emails": "owner@example.com"}
        )
        app.dependency_overrides[get_settings] = lambda: base_settings
        try:
            unauth_client = TestClient(app)
            cfg = unauth_client.get("/api/v1/auth/config")
            self.assertEqual(cfg.status_code, 200)
            self.assertEqual(
                cfg.json(),
                {"login_required": True, "supabase_login_enabled": True, "api_key_enabled": True},
            )

            self.assertEqual(unauth_client.get("/api/v1/tasks").status_code, 401)
            self.assertEqual(unauth_client.get("/api/v1/auth/me").status_code, 401)

            mock_fetch.return_value = {"id": "u-1", "email": "owner@example.com"}
            me = unauth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {JWT}"})
            self.assertEqual(me.status_code, 200)
            self.assertEqual(me.json()["kind"], "owner")
            self.assertEqual(me.json()["subject"], "owner@example.com")
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
