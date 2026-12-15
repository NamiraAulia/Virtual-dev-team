from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from app.domain.patch import PatchAction, PatchSet
from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.ai.ast_verifier import verify_patch_set
from app.infrastructure.ai.gemini_engine import GeminiEngine
from app.infrastructure.github.adapter import GitHubAdapter
from app.use_cases.patch_generator import PatchGeneratorUseCase
from app.use_cases.plan_generator import PlanGeneratorUseCase


class TestPlanPatchAlignment(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.task = TaskRecord(
            id="task-align-1",
            title="Fix JWT refresh token expiry check",
            description="Users are logged out early when refresh token rotates in backend/app/auth.py",
            repo_full_name="acme/backend-api",
            status=TaskStatus.PENDING,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )

    def test_gemini_fallback_models_aligned(self) -> None:
        self.assertEqual(GeminiEngine.MODEL_NAME, "gemini-flash-latest")
        for expected in [
            "gemini-flash-latest",
            "gemini-flash-lite-latest",
            "gemini-2.5-flash",
            "gemini-3.5-flash",
            "gemini-4-hydrogen",
        ]:
            self.assertIn(expected, GeminiEngine.FALLBACK_MODELS)

    def test_ast_verifier_rejects_mismatched_plan_affected_files(self) -> None:
        mock_github = MagicMock()
        mock_github.read_file.return_value = {
            "content": "def helper():\n    return 1\n",
        }
        patch_set = PatchSet(
            task_id=self.task.id,
            summary="Wrong file edit",
            actions=[
                PatchAction(
                    file_path="src/unrelated.py",
                    search_block="def helper():\n    return 1",
                    replace_block="def helper():\n    return 2",
                    explanation="Modified unrelated file",
                )
            ],
        )

        report = verify_patch_set(
            patch_set,
            mock_github,
            plan_affected_files=["backend/app/auth.py"],
        )
        self.assertFalse(report.passed)
        self.assertIn("backend/app/auth.py", report.error_message or "")

    def test_ast_verifier_accepts_matching_plan_affected_files(self) -> None:
        mock_github = MagicMock()
        mock_github.read_file.return_value = {
            "content": "def verify_token():\n    return True\n",
        }
        patch_set = PatchSet(
            task_id=self.task.id,
            summary="Aligned edit",
            actions=[
                PatchAction(
                    file_path="backend/app/auth.py",
                    search_block="def verify_token():\n    return True",
                    replace_block="def verify_token():\n    return False",
                    explanation="Updated auth check",
                )
            ],
        )

        report = verify_patch_set(
            patch_set,
            mock_github,
            plan_affected_files=["backend/app/auth.py"],
        )
        self.assertTrue(report.passed)

    def test_fallback_plan_uses_discovered_repo_files(self) -> None:
        uc = PlanGeneratorUseCase()
        plan = uc._generate_contextual_fallback_plan(
            self.task,
            language="id",
            repo_files=["backend/app/auth.py", "backend/app/routes.py", "tests/test_auth.py"],
        )
        all_files = {f for opt in plan.options for f in opt.affected_files}
        self.assertIn("backend/app/auth.py", all_files)
        self.assertNotIn("src/components/POSScreen.tsx", all_files)

    def test_contextual_patch_respects_selected_option_affected_files(self) -> None:
        uc = PatchGeneratorUseCase()
        plan = StandardPlan(
            task_id=self.task.id,
            problem_summary="Token refresh bug",
            knowns=["Issue in backend/app/auth.py"],
            unknowns=[],
            options=[
                PlanOption(
                    id="A",
                    title="Opsi A: Quick Fix",
                    steps=["Update backend/app/auth.py"],
                    affected_files=["backend/app/auth.py"],
                    estimated_effort="15m",
                    risks="Low",
                ),
                PlanOption(
                    id="B",
                    title="Opsi B: Standard Fix",
                    steps=["Update backend/app/routes.py"],
                    affected_files=["backend/app/routes.py"],
                    estimated_effort="1h",
                    risks="Low",
                ),
            ],
            impact=ImpactAssessment(
                functionality="Fix auth",
                data_integrity="Safe",
                performance="Neutral",
                security="Improved",
            ),
            recommendation="Option B",
            recommendation_reason="Balanced",
            test_suggestions=[],
            questions_for_owner=[],
            selected_option="B",
        )
        mock_github = MagicMock()
        mock_github.read_file.return_value = {
            "content": "from fastapi import APIRouter\nrouter = APIRouter()\n",
        }
        patch_set = uc._generate_contextual_patch(
            self.task,
            language="id",
            plan=plan,
            github_adapter=mock_github,
        )
        self.assertEqual([a.file_path for a in patch_set.actions], ["backend/app/routes.py"])
        self.assertIn("Opsi B", patch_set.summary)

    def test_prefetch_matches_root_level_files(self) -> None:
        adapter = GitHubAdapter(token="dummy", repo_full_name="acme/web")
        with patch.object(
            adapter,
            "read_file",
            side_effect=lambda p: {"content": f"// {p}"} if p in ("tailwind.config.js", "src/index.css") else {"error": "404"},
        ):
            prefetched = adapter.prefetch_relevant_files("Check tailwind.config.js and src/index.css")
        self.assertIn("tailwind.config.js", prefetched)
        self.assertIn("src/index.css", prefetched)

    async def test_plan_generator_falls_back_across_gemini_models(self) -> None:
        uc = PlanGeneratorUseCase()
        mock_client = MagicMock()
        ok_resp = MagicMock()

        def side_effect(*, model, contents, config):
            if model == "gemini-flash-latest":
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return ok_resp

        mock_client.models.generate_content.side_effect = side_effect
        resp, used_model = await uc._call_gemini_with_fallback(
            client=mock_client,
            preferred_model="gemini-flash-latest",
            contents=[],
            config=MagicMock(),
        )
        self.assertIs(resp, ok_resp)
        self.assertEqual(used_model, "gemini-flash-lite-latest")


if __name__ == "__main__":
    unittest.main()
