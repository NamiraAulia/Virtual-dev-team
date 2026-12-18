from __future__ import annotations

"""Unit tests for project persistence & error surfacing in SupabaseClient and projects API."""

import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.domain.project import ProjectAutonomyLevel, ProjectCreate, ProjectUpdate
from app.infrastructure.database import supabase_client as supabase_client_module
from app.infrastructure.database.supabase_client import DatabasePersistenceError, SupabaseClient
from app.main import app


class TestProjectPersistence(unittest.TestCase):
    """Verify SupabaseClient surfaces DB write errors instead of silently falling back to memory."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self._orig_db_path = supabase_client_module._DB_FILE_PATH
        self._orig_offline = SupabaseClient._offline_mode
        supabase_client_module._DB_FILE_PATH = os.path.join(self._tmp_dir.name, "test_local_db.json")
        SupabaseClient._mem_projects.clear()
        SupabaseClient._initialized = True
        SupabaseClient._offline_mode = True

    def tearDown(self) -> None:
        SupabaseClient._mem_projects.clear()
        SupabaseClient._offline_mode = self._orig_offline
        supabase_client_module._DB_FILE_PATH = self._orig_db_path
        app.dependency_overrides.clear()
        self._tmp_dir.cleanup()

    def _build_online_db(self, mock_table: MagicMock) -> SupabaseClient:
        with patch.object(supabase_client_module, "create_client") as mock_create_client:
            mock_client = MagicMock()
            mock_client.table.return_value = mock_table
            mock_create_client.return_value = mock_client
            SupabaseClient._offline_mode = False
            return SupabaseClient(url="https://example.supabase.co", key="service-role-key")

    def test_create_project_raises_when_active_supabase_fails(self) -> None:
        mock_table = MagicMock()
        mock_table.insert.return_value.execute.side_effect = RuntimeError("relation 'projects' does not exist")
        db = self._build_online_db(mock_table)

        with self.assertRaises(DatabasePersistenceError) as ctx:
            db.create_project(ProjectCreate(name="demo", repo_full_name="owner/demo"))

        self.assertIn("owner/demo", str(ctx.exception))
        self.assertEqual(len(SupabaseClient._mem_projects), 0)

    def test_create_project_retries_without_autonomy_level_when_schema_not_migrated(self) -> None:
        mock_table = MagicMock()
        inserted_row = {
            "id": "proj-123",
            "name": "demo",
            "repo_full_name": "owner/demo",
            "default_branch": "main",
            "last_scanned_commit_sha": None,
            "daily_token_limit": 50000,
            "tokens_used_today": 0,
            "max_proposed_tasks": 10,
            "discord_webhook_url": None,
            "is_active": True,
        }
        mock_resp = MagicMock()
        mock_resp.data = [inserted_row]
        mock_table.insert.return_value.execute.side_effect = [
            RuntimeError("column 'autonomy_level' does not exist"),
            mock_resp,
        ]
        db = self._build_online_db(mock_table)

        record = db.create_project(
            ProjectCreate(
                name="demo",
                repo_full_name="owner/demo",
                autonomy_level=ProjectAutonomyLevel.ANALYSIS_ONLY,
            )
        )
        self.assertEqual(record.id, "proj-123")
        self.assertEqual(record.autonomy_level, ProjectAutonomyLevel.ANALYSIS_ONLY)
        self.assertEqual(mock_table.insert.call_count, 2)

    def test_update_project_retries_without_autonomy_level(self) -> None:
        db = SupabaseClient(url="", key="")
        proj = db.create_project(ProjectCreate(name="demo", repo_full_name="owner/demo"))

        mock_table = MagicMock()
        mock_select_resp = MagicMock()
        mock_select_resp.data = [proj.model_dump(mode="json")]
        mock_table.select.return_value.eq.return_value.execute.return_value = mock_select_resp
        mock_table.update.return_value.eq.return_value.execute.side_effect = [
            RuntimeError("column 'autonomy_level' does not exist"),
            MagicMock(),
        ]
        online_db = self._build_online_db(mock_table)

        updated = online_db.update_project(
            proj.id,
            ProjectUpdate(last_scanned_commit_sha="sha-999", tokens_used_today=250),
        )
        self.assertIsNotNone(updated)
        assert updated is not None
        self.assertEqual(updated.last_scanned_commit_sha, "sha-999")
        self.assertEqual(mock_table.update.call_count, 2)

    def test_update_project_raises_when_active_supabase_fails_permanently(self) -> None:
        db = SupabaseClient(url="", key="")
        proj = db.create_project(ProjectCreate(name="demo", repo_full_name="owner/demo"))

        mock_table = MagicMock()
        mock_select_resp = MagicMock()
        mock_select_resp.data = [proj.model_dump(mode="json")]
        mock_table.select.return_value.eq.return_value.execute.return_value = mock_select_resp
        mock_table.update.return_value.eq.return_value.execute.side_effect = RuntimeError("DB write timeout")
        online_db = self._build_online_db(mock_table)

        with self.assertRaises(DatabasePersistenceError) as ctx:
            online_db.update_project(proj.id, ProjectUpdate(last_scanned_commit_sha="sha-new"))

        self.assertIn(proj.id, str(ctx.exception))
        self.assertIsNone(SupabaseClient._mem_projects[proj.id].last_scanned_commit_sha)

    def test_projects_api_returns_503_on_database_persistence_error(self) -> None:
        from app.presentation.api_v1 import projects as projects_router

        mock_db = MagicMock()
        mock_db.get_project_by_repo.return_value = None
        mock_db.create_project.side_effect = DatabasePersistenceError("Supabase insert failed")
        mock_db.update_project.side_effect = DatabasePersistenceError("Supabase update failed")

        app.dependency_overrides[get_settings] = lambda: Settings(api_auth_token="test-token")
        app.dependency_overrides[projects_router.get_db] = lambda: mock_db

        client = TestClient(app, headers={"X-API-Key": "test-token"})
        create_res = client.post(
            "/api/v1/projects",
            json={"name": "demo", "repo_full_name": "owner/demo"},
        )
        self.assertEqual(create_res.status_code, 503)
        self.assertIn("Supabase insert failed", create_res.json()["detail"])

        patch_res = client.patch(
            "/api/v1/projects/proj-1",
            json={"last_scanned_commit_sha": "sha-123"},
        )
        self.assertEqual(patch_res.status_code, 503)
        self.assertIn("Supabase update failed", patch_res.json()["detail"])


if __name__ == "__main__":
    unittest.main()
