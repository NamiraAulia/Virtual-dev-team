import unittest
from fastapi.testclient import TestClient
from tests._auth_helper import auth_headers

from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
from app.domain.task import TaskCreate
from app.infrastructure.ai.roles import TeamRole, get_role_instruction, get_role_skills
from app.infrastructure.database.supabase_client import SupabaseClient
from app.main import app


class TestRoleSkillsAndBrainstorm(unittest.TestCase):
    """Tests for Role Skills, multi-turn chat history, and interactive brainstorm meetings."""

    def setUp(self) -> None:
        SupabaseClient._mem_tasks.clear()
        SupabaseClient._mem_patches.clear()
        SupabaseClient._mem_logs.clear()
        SupabaseClient._plans_cache.clear()
        SupabaseClient._mem_memories.clear()
        SupabaseClient._offline_mode = True
        SupabaseClient._initialized = True
        self.db = SupabaseClient(url="http://localhost", key="dummy")
        self.client = TestClient(app, headers=auth_headers())

    def test_each_role_has_distinct_skills_and_instructions(self) -> None:
        for role in (TeamRole.PM, TeamRole.DEVELOPER, TeamRole.QA):
            skills = get_role_skills(role)
            self.assertGreaterEqual(len(skills), 4)
            instr = get_role_instruction(role)
            self.assertIn("Core Skills:", instr)

        self.assertNotEqual(get_role_skills(TeamRole.PM), get_role_skills(TeamRole.DEVELOPER))
        self.assertNotEqual(get_role_skills(TeamRole.DEVELOPER), get_role_skills(TeamRole.QA))

    def test_chat_and_meeting_use_task_context_and_not_hardcoded_gopos(self) -> None:
        task = self.db.create_task(
            TaskCreate(
                title="Optimasi Query Dashboard Analytics",
                description="Percepat endpoint analitik agar latency di bawah 200ms.",
                repo_full_name="acme/analytics-api",
            )
        )
        plan = StandardPlan(
            task_id=task.id,
            problem_summary="Query agregasi lambat karena full table scan",
            knowns=["Endpoint /analytics lambat"],
            unknowns=[],
            options=[
                PlanOption(
                    id="A",
                    title="Tambah Index SQL",
                    steps=["Buat composite index"],
                    affected_files=["backend/db/queries.py"],
                    estimated_effort="Low",
                    risks="Minimal",
                ),
                PlanOption(
                    id="B",
                    title="Index + Redis Cache",
                    steps=["Index + cache TTL 60s"],
                    affected_files=["backend/db/queries.py", "backend/cache.py"],
                    estimated_effort="Medium",
                    risks="Cache invalidation",
                ),
            ],
            impact=ImpactAssessment(
                functionality="Lebih cepat",
                data_integrity="Aman",
                performance="Latency turun 70%",
                security="Aman",
            ),
            recommendation="Option B",
            recommendation_reason="Menurunkan beban DB sekaligus mempercepat response",
            test_suggestions=["Benchmark latency < 200ms", "Test cache miss fallback"],
        )
        self.db.save_plan(plan)

        chat_resp = self.client.post(
            f"/api/v1/tasks/{task.id}/chat?language=id",
            json={
                "role": "developer",
                "message": "Bagaimana perbandingan risiko Opsi A vs B?",
                "history": [{"sender": "Pemilik", "text": "Kita perlu percepat endpoint analitik."}],
            },
        )
        self.assertEqual(chat_resp.status_code, 200)
        chat_data = chat_resp.json()
        self.assertEqual(chat_data["role"], "developer")
        self.assertGreaterEqual(len(chat_data.get("skills_used", [])), 4)
        self.assertNotIn("gopos-app", chat_data["message"].lower())
        self.assertIn("backend/db/queries.py", chat_data["message"])

        meeting_resp = self.client.post(
            f"/api/v1/tasks/{task.id}/meeting?language=id",
            json={"topic": "Bandingkan Opsi A vs B untuk latency dan cache invalidation"},
        )
        self.assertEqual(meeting_resp.status_code, 200)
        meeting_data = meeting_resp.json()
        self.assertEqual(
            meeting_data["topic"],
            "Bandingkan Opsi A vs B untuk latency dan cache invalidation",
        )
        self.assertEqual(len(meeting_data["turns"]), 3)
        full_text = " ".join(t["statement"] for t in meeting_data["turns"]) + " " + meeting_data["consensus_summary"]
        self.assertNotIn("gopos-app", full_text.lower())
        self.assertIn("backend/db/queries.py", full_text)


if __name__ == "__main__":
    unittest.main()
