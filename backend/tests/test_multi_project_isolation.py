from __future__ import annotations

import os
import tempfile
import unittest
from fastapi.testclient import TestClient
from tests._auth_helper import auth_headers

# Ensure minimal test environment variables before importing app
os.environ.setdefault("GOOGLE_GENERATIVE_AI_API_KEY", "test-key")
os.environ.setdefault("GITHUB_PERSONAL_ACCESS_TOKEN", "test-gh-token")
os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-key")

from app.domain.episodic_memory import EpisodicMemoryCreate
from app.domain.project import ProjectCreate
from app.domain.task import TaskCreate, TaskStatus
from app.infrastructure.database import supabase_client as supabase_client_module
from app.infrastructure.database.supabase_client import SupabaseClient
from app.main import app


class TestMultiProjectIsolation(unittest.TestCase):
    """Tests for Phase 1: Project isolation, proposed task gates, and agent states."""

    def setUp(self) -> None:
        self._orig_db_path = supabase_client_module._DB_FILE_PATH
        self._tmp_dir = tempfile.TemporaryDirectory()
        supabase_client_module._DB_FILE_PATH = os.path.join(self._tmp_dir.name, "test_local_db.json")
        SupabaseClient._mem_projects.clear()
        SupabaseClient._mem_agent_states.clear()
        SupabaseClient._mem_tasks.clear()
        SupabaseClient._mem_memories.clear()
        self.db = SupabaseClient(
            url="https://example.supabase.co",
            key="test-service-key",
        )
        # Force offline in-memory mode for deterministic isolated testing
        SupabaseClient._offline_mode = True
        self.client = TestClient(app, headers=auth_headers())

    def tearDown(self) -> None:
        SupabaseClient._mem_projects.clear()
        SupabaseClient._mem_agent_states.clear()
        SupabaseClient._mem_tasks.clear()
        SupabaseClient._mem_memories.clear()
        supabase_client_module._DB_FILE_PATH = self._orig_db_path
        self._tmp_dir.cleanup()

    def test_project_crud_and_task_isolation(self) -> None:
        proj_a = self.db.create_project(
            ProjectCreate(
                name="Alpha App",
                repo_full_name="org-a/alpha-app",
                last_scanned_commit_sha="abc111",
                daily_token_limit=25000,
                max_proposed_tasks=5,
            )
        )
        proj_b = self.db.create_project(
            ProjectCreate(
                name="Beta App",
                repo_full_name="org-b/beta-app",
                last_scanned_commit_sha="def222",
            )
        )

        task_a = self.db.create_task(
            TaskCreate(
                title="Fix null pointer in Alpha",
                description="Null check missing",
                repo_full_name="org-a/alpha-app",
                project_id=proj_a.id,
                source="scanner",
                fingerprint="alpha:null-ptr",
                initial_status=TaskStatus.PROPOSED,
            )
        )
        task_b = self.db.create_task(
            TaskCreate(
                title="Fix race condition in Beta",
                description="Race condition",
                repo_full_name="org-b/beta-app",
                project_id=proj_b.id,
                source="scanner",
                fingerprint="beta:race",
                initial_status=TaskStatus.PROPOSED,
            )
        )

        tasks_a = self.db.list_tasks(project_id=proj_a.id)
        tasks_b = self.db.list_tasks(project_id=proj_b.id)
        self.assertIn(task_a.id, [t.id for t in tasks_a])
        self.assertNotIn(task_b.id, [t.id for t in tasks_a])
        self.assertIn(task_b.id, [t.id for t in tasks_b])
        self.assertNotIn(task_a.id, [t.id for t in tasks_b])

        # Verify deduplication and proposed count per project
        dup = self.db.find_active_task_by_fingerprint(proj_a.id, "alpha:null-ptr")
        self.assertIsNotNone(dup)
        self.assertEqual(dup.id, task_a.id)
        self.assertEqual(self.db.count_proposed_tasks(proj_a.id), 1)

    def test_episodic_memory_strict_project_isolation(self) -> None:
        proj_a = self.db.create_project(
            ProjectCreate(name="Iso A", repo_full_name="iso/repo-a")
        )
        proj_b = self.db.create_project(
            ProjectCreate(name="Iso B", repo_full_name="iso/repo-b")
        )

        self.db.save_episodic_memory(
            EpisodicMemoryCreate(
                repo_full_name="iso/repo-a",
                project_id=proj_a.id,
                lesson="Always use snake_case in Repo A",
            )
        )
        self.db.save_episodic_memory(
            EpisodicMemoryCreate(
                repo_full_name="iso/repo-b",
                project_id=proj_b.id,
                lesson="Always use camelCase in Repo B",
            )
        )

        mem_a = self.db.list_episodic_memories(project_id=proj_a.id)
        mem_b = self.db.list_episodic_memories(project_id=proj_b.id)
        self.assertTrue(any("Repo A" in m.lesson for m in mem_a))
        self.assertFalse(any("Repo B" in m.lesson for m in mem_a))
        self.assertTrue(any("Repo B" in m.lesson for m in mem_b))
        self.assertFalse(any("Repo A" in m.lesson for m in mem_b))

    def test_proposed_task_approve_and_reject_endpoints(self) -> None:
        proj = self.db.create_project(
            ProjectCreate(name="Gate App", repo_full_name="gate/app")
        )
        t_approve = self.db.create_task(
            TaskCreate(
                title="Proposed bug 1",
                description="Scanner found bug 1",
                repo_full_name="gate/app",
                project_id=proj.id,
                source="scanner",
                initial_status=TaskStatus.PROPOSED,
            )
        )
        t_reject = self.db.create_task(
            TaskCreate(
                title="Proposed false positive",
                description="Scanner flagged intentional pattern",
                repo_full_name="gate/app",
                project_id=proj.id,
                source="scanner",
                initial_status=TaskStatus.PROPOSED,
            )
        )

        res_app = self.client.post(f"/api/v1/tasks/{t_approve.id}/approve-proposed")
        self.assertEqual(res_app.status_code, 200)
        self.assertEqual(res_app.json()["status"], "pending")

        res_rej = self.client.post(
            f"/api/v1/tasks/{t_reject.id}/reject-proposed",
            json={"reason": "Intentional fallback pattern"},
        )
        self.assertEqual(res_rej.status_code, 200)
        self.assertEqual(res_rej.json()["status"], "rejected")

        # Verify rejection reason stored in project EpisodicMemory
        memories = self.db.list_episodic_memories(project_id=proj.id)
        self.assertTrue(
            any("Intentional fallback pattern" in m.lesson for m in memories)
        )

    def test_projects_api_and_agent_states(self) -> None:
        res_create = self.client.post(
            "/api/v1/projects",
            json={
                "name": "API Project",
                "repo_full_name": "api-org/my-service",
                "last_scanned_commit_sha": "123456abcdef",
            },
        )
        self.assertEqual(res_create.status_code, 201)
        project_id = res_create.json()["id"]

        self.db.upsert_agent_state(
            project_id=project_id,
            role="Developer",
            status="scanning",
            message="Scanning recent diff",
        )
        res_states = self.client.get(f"/api/v1/projects/{project_id}/agent-states")
        self.assertEqual(res_states.status_code, 200)
        states = res_states.json()
        self.assertEqual(len(states), 1)
        self.assertEqual(states[0]["role"], "Developer")
        self.assertEqual(states[0]["status"], "scanning")
