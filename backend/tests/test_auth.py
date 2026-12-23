import hashlib
import hmac
import unittest
from unittest.mock import MagicMock
from fastapi import HTTPException

from app.config import Settings
from app.infrastructure.security.auth import verify_api_key, verify_sentry_signature


class TestAuthSecurity(unittest.IsolatedAsyncioTestCase):
    def test_verify_api_key_when_no_token_configured(self):
        settings = Settings(
            google_generative_ai_api_key="mock",
            github_personal_access_token="mock",
            supabase_url="http://mock",
            supabase_service_role_key="mock",
            api_auth_token=None,
            owner_emails=None,
        )
        self.assertTrue(verify_api_key(x_api_key=None, authorization=None, settings=settings))

    def test_verify_api_key_with_valid_x_api_key(self):
        settings = Settings(
            google_generative_ai_api_key="mock",
            github_personal_access_token="mock",
            supabase_url="http://mock",
            supabase_service_role_key="mock",
            api_auth_token="secret-key-123",
        )
        self.assertTrue(verify_api_key(x_api_key="secret-key-123", authorization=None, settings=settings))

    def test_verify_api_key_with_valid_bearer_token(self):
        settings = Settings(
            google_generative_ai_api_key="mock",
            github_personal_access_token="mock",
            supabase_url="http://mock",
            supabase_service_role_key="mock",
            api_auth_token="secret-key-123",
        )
        self.assertTrue(verify_api_key(x_api_key=None, authorization="Bearer secret-key-123", settings=settings))

    def test_verify_api_key_with_invalid_token(self):
        settings = Settings(
            google_generative_ai_api_key="mock",
            github_personal_access_token="mock",
            supabase_url="http://mock",
            supabase_service_role_key="mock",
            api_auth_token="secret-key-123",
        )
        with self.assertRaises(HTTPException) as ctx:
            verify_api_key(x_api_key="wrong-token", authorization=None, settings=settings)
        self.assertEqual(ctx.exception.status_code, 401)

    async def test_verify_sentry_signature_valid(self):
        secret = "sentry-secret-999"
        settings = Settings(
            google_generative_ai_api_key="mock",
            github_personal_access_token="mock",
            supabase_url="http://mock",
            supabase_service_role_key="mock",
            sentry_webhook_secret=secret,
        )
        body = b'{"event": "test"}'
        sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

        mock_request = MagicMock()
        mock_request.headers.get.return_value = sig

        async def get_body():
            return body

        mock_request.body = get_body

        verified = await verify_sentry_signature(mock_request, settings=settings)
        self.assertTrue(verified)

    async def test_verify_sentry_signature_invalid(self):
        secret = "sentry-secret-999"
        settings = Settings(
            google_generative_ai_api_key="mock",
            github_personal_access_token="mock",
            supabase_url="http://mock",
            supabase_service_role_key="mock",
            sentry_webhook_secret=secret,
        )
        mock_request = MagicMock()
        mock_request.headers.get.return_value = "invalid-sig"

        async def get_body():
            return b'{"event": "test"}'

        mock_request.body = get_body

        with self.assertRaises(HTTPException) as ctx:
            await verify_sentry_signature(mock_request, settings=settings)
        self.assertEqual(ctx.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
