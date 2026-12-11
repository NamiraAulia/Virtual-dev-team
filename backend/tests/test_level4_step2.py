import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from app.config import Settings
from app.domain.patch import PatchAction, PatchSet
from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.ai.qa_reviewer import review_patch_against_plan
from app.use_cases.patch_generator import PatchGeneratorUseCase


class TestLevel4Step2QAGatekeeper(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        now = datetime.now(timezone.utc)
        self.task = TaskRecord(
            id="task-qa-1",
            title="Perbesar font total kasir",
            description="Operator senior butuh font lebih besar di POSScreen",
            repo_full_name="NamiraAulia/gopos-app",
            status=TaskStatus.APPROVED,
            created_at=now,
            updated_at=now,
        )
        self.plan = StandardPlan(
            task_id="task-qa-1",
            problem_summary="Font kasir terlalu kecil",
            knowns=["Menggunakan Tailwind di src/components/POSScreen.tsx"],
            unknowns=[],
            options=[
                PlanOption(
                    id="A",
                    title="Global CSS",
                    steps=["Ubah src/index.css"],
                    affected_files=["src/index.css"],
                    estimated_effort="15m",
                    risks="Minimal",
                ),
                PlanOption(
                    id="B",
                    title="Komponen POSScreen",
                    steps=["Perbesar font total di POSScreen.tsx"],
                    affected_files=["src/components/POSScreen.tsx"],
                    estimated_effort="30m",
                    risks="Rendah",
                ),
            ],
            impact=ImpactAssessment(
                functionality="Meningkatkan keterbacaan",
                data_integrity="Aman",
                performance="Nol dampak",
                security="Aman",
            ),
            recommendation="Option B",
            recommendation_reason="Fokus pada kasir",
            test_suggestions=["Pastikan nominal total terlihat jelas di POSScreen"],
            selected_option="B",
        )

    def test_qa_review_approves_aligned_clean_patch(self):
        patch_set = PatchSet(
            task_id=self.task.id,
            summary="Perbesar font total kasir",
            actions=[
                PatchAction(
                    file_path="src/components/POSScreen.tsx",
                    search_block='<div className="text-lg">Total</div>',
                    replace_block='<div className="text-2xl font-bold">Total</div>',
                    explanation="Memperbesar font total",
                )
            ],
        )
        report = review_patch_against_plan(patch_set, plan=self.plan, task=self.task, language="id")
        self.assertTrue(report.passed)
        self.assertEqual(report.verdict, "approved")
        self.assertEqual(report.qa_score, 100.0)
        self.assertTrue(report.plan_alignment_passed)
        self.assertTrue(report.security_passed)
        self.assertTrue(report.hygiene_passed)
        self.assertGreaterEqual(len(report.suggested_tests), 2)
        self.assertTrue(any("POSScreen.tsx" in s for s in report.suggested_tests))

    def test_qa_review_flags_plan_scope_drift_and_debug_hygiene(self):
        patch_set = PatchSet(
            task_id=self.task.id,
            summary="Ubah file lain dengan console.log",
            actions=[
                PatchAction(
                    file_path="src/utils/payment.ts",
                    search_block="return amount;",
                    replace_block="console.log('debug', amount);\nreturn amount;",
                    explanation="Debug payment",
                )
            ],
        )
        report = review_patch_against_plan(patch_set, plan=self.plan, task=self.task, language="en")
        self.assertTrue(report.passed)
        self.assertEqual(report.verdict, "approved_with_warnings")
        self.assertFalse(report.plan_alignment_passed)
        self.assertTrue(report.security_passed)
        self.assertFalse(report.hygiene_passed)
        self.assertLess(report.qa_score, 100.0)

    def test_qa_review_blocks_hardcoded_secret(self):
        patch_set = PatchSet(
            task_id=self.task.id,
            summary="Tambahkan token",
            actions=[
                PatchAction(
                    file_path="src/components/POSScreen.tsx",
                    search_block="const api = null;",
                    replace_block='const api = "sk-1234567890abcdef1234567890";',
                    explanation="Hardcode secret",
                )
            ],
        )
        report = review_patch_against_plan(patch_set, plan=self.plan, task=self.task, language="en")
        self.assertFalse(report.passed)
        self.assertEqual(report.verdict, "changes_requested")
        self.assertFalse(report.security_passed)
        self.assertLessEqual(report.qa_score, 60.0)

    async def test_patch_generator_runs_qa_gatekeeper_and_logs(self):
        mock_db = MagicMock()
        mock_db.get_task.return_value = self.task
        mock_db.get_plan.return_value = self.plan
        mock_db.update_task_status.return_value = self.task

        mock_settings = Settings(
            google_generative_ai_api_key="test-key",
            github_personal_access_token="ghp_dummy",
            supabase_url="https://dummy.supabase.co",
            supabase_service_role_key="test-role-key",
            target_repo="NamiraAulia/gopos-app",
        )

        mock_patch_set = PatchSet(
            task_id=self.task.id,
            summary="Perbesar font POSScreen",
            confidence_score=96.0,
            verification_details={
                "passed": True,
                "confidence_score": 96.0,
                "exact_match_score": 100.0,
                "ast_score": 100.0,
                "safety_score": 85.0,
                "checked_files": ["src/components/POSScreen.tsx"],
                "checks_passed": 1,
                "checks_total": 1,
            },
            actions=[
                PatchAction(
                    file_path="src/components/POSScreen.tsx",
                    search_block='<h1 className="text-base">GoPOS</h1>',
                    replace_block='<h1 className="text-xl font-bold">GoPOS</h1>',
                    explanation="Perbesar judul kasir",
                )
            ],
        )

        mock_engine = MagicMock()
        mock_engine.model_name = "gemini-flash-latest"
        mock_engine.run_exploration = AsyncMock(return_value=mock_patch_set)

        uc = PatchGeneratorUseCase(
            engine_factory=lambda **kwargs: mock_engine,
            github_factory=lambda **kwargs: MagicMock(),
        )

        with patch("app.use_cases.patch_generator.task_event_bus.publish", new=AsyncMock()):
            _, result_patch = await uc.execute(self.task.id, db=mock_db, settings=mock_settings, language="id")

        self.assertIsNotNone(result_patch.verification_details)
        qa_review = result_patch.verification_details.get("qa_review")
        self.assertIsNotNone(qa_review)
        self.assertEqual(qa_review["verdict"], "approved")
        self.assertEqual(qa_review["qa_score"], 100.0)

        # Verify qa_reviewer_gatekeeper log entry was appended
        logged_tools = [call.args[0].tool_name for call in mock_db.append_log.call_args_list]
        self.assertIn("qa_reviewer_gatekeeper", logged_tools)

        # Verify update_task_status received verification_breakdown with qa_review
        final_status_call = mock_db.update_task_status.call_args_list[-1]
        self.assertEqual(final_status_call.args[1], TaskStatus.PATCH_READY)
        self.assertIn("qa_review", final_status_call.kwargs["verification_breakdown"])
