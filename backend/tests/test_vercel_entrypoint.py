import importlib.util
import os
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient


class TestVercelEntrypoint(unittest.TestCase):
    """Verify Vercel serverless entrypoint api/index.py and core routes."""

    def test_api_index_exports_fastapi_app_and_serves_health(self) -> None:
        repo_root = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..")
        )
        index_path = os.path.join(repo_root, "api", "index.py")
        self.assertTrue(os.path.exists(index_path), "api/index.py must exist")

        spec = importlib.util.spec_from_file_location("vercel_api_index", index_path)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        self.assertTrue(hasattr(module, "app"))
        self.assertIsInstance(module.app, FastAPI)

        from tests._auth_helper import auth_headers

        client = TestClient(module.app)
        health = client.get("/api/v1/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json().get("status"), "ok")

        kpi = client.get("/api/v1/kpi/summary", headers=auth_headers())
        self.assertEqual(kpi.status_code, 200)
        self.assertIn("metrics", kpi.json())


if __name__ == "__main__":
    unittest.main()
