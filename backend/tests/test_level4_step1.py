import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient
from tests._auth_helper import auth_headers

from app.config import Settings
from app.domain.patch import PatchAction, PatchSet
from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.ai.ast_verifier import validate_patched_syntax, verify_patch_set
from app.main import app
from app.presentation.api_v1.tasks import get_db as get_tasks_db, get_settings
from app.use_cases.patch_generator import PatchGeneratorUseCase

client = TestClient(app, headers=auth_headers())


class TestLevel4Step1(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.mock_db = MagicMock()
        self.mock_settings = Settings(
            google_generative_ai_api_key="test-api-key",
            github_personal_access_token="ghp_dummy_offline",
            supabase_url="https://dummy.supabase.co",
            supabase_service_role_key="test-key",
            target_repo="NamiraAulia/gopos-app",
            sandbox_workspace_dir=None,
        )
        app.dependency_overrides[get_tasks_db] = lambda: self.mock_db
        app.dependency_overrides[get_settings] = lambda: self.mock_settings

        now = datetime.now(timezone.utc)
        self.approved_task = TaskRecord(
            id="task-l4-1",
            title="Perbesar ukuran font UI kasir",
            description="Operator lansia kesulitan membaca angka nominal",
            repo_full_name="NamiraAulia/gopos-app",
            status=TaskStatus.APPROVED,
            created_at=now,
            updated_at=now,
        )
        self.sample_plan = StandardPlan(
            task_id="task-l4-1",
            problem_summary="Font kasir terlalu kecil (11px-14px)",
            knowns=["Menggunakan Tailwind CSS di POSScreen.tsx"],
            unknowns=[],
            options=[
                PlanOption(
                    id="A",
                    title="Global CSS Root",
                    steps=["Ubah font-size root di src/index.css dari 14px ke 16px"],
                    affected_files=["src/index.css"],
                    estimated_effort="15m",
                    risks="Minimal",
                ),
                PlanOption(
                    id="B",
                    title="Tipografi Terarah POSScreen",
                    steps=["Ubah text-base menjadi text-xl di src/components/POSScreen.tsx"],
                    affected_files=["src/components/POSScreen.tsx"],
                    estimated_effort="1h",
                    risks="Rendah",
                ),
                PlanOption(
                    id="C",
                    title="Accessibility Context",
                    steps=["Tambah AccessibilityContext"],
                    affected_files=["src/context/AccessibilityContext.tsx"],
                    estimated_effort="3h",
                    risks="Sedang",
                ),
            ],
            impact=ImpactAssessment(
                functionality="Meningkatkan keterbacaan",
                data_integrity="Aman",
                performance="Nol dampak",
                security="Aman",
            ),
            recommendation="Option B",
            recommendation_reason="Fokus pada komponen kasir",
            test_suggestions=["Cek layout header dan tombol bayar"],
            questions_for_owner=[],
            selected_option="B",
        )

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_ast_verifier_python_syntax_check(self):
        valid_ok, valid_err = validate_patched_syntax("app/service.py", "def add(a, b):\n    return a + b\n")
        self.assertTrue(valid_ok)
        self.assertIsNone(valid_err)

        bad_ok, bad_err = validate_patched_syntax("app/service.py", "def add(a, b)\n    return a + b\n")
        self.assertFalse(bad_ok)
        self.assertIn("Python AST SyntaxError", bad_err or "")

    def test_ast_verifier_tsx_delimiter_and_score(self):
        mock_github = MagicMock()
        mock_github.read_full_file = lambda p, _m=mock_github: _m.read_file(p)
        mock_github.read_file.return_value = {
            "path": "src/components/POSScreen.tsx",
            "content": (
                "export const POSScreen = () => {\n"
                '  return <div className="text-xs">Don\'t miss total</div>;\n'
                "};\n"
            ),
        }

        good_patch = PatchSet(
            task_id="t-1",
            summary="Perbesar font",
            actions=[
                PatchAction(
                    file_path="src/components/POSScreen.tsx",
                    search_block='  return <div className="text-xs">Don\'t miss total</div>;',
                    replace_block='  return <div className="text-xl font-bold">Don\'t miss total</div>;',
                    explanation="Ganti text-xs ke text-xl",
                )
            ],
        )
        report = verify_patch_set(good_patch, mock_github, plan_affected_files=["src/components/POSScreen.tsx"])
        self.assertTrue(report.passed)
        self.assertGreaterEqual(report.confidence_score, 95.0)
        self.assertEqual(report.ast_score, 30.0)

        # Broken TSX patch (unclosed brace) must be rejected so self-repair triggers
        broken_patch = PatchSet(
            task_id="t-1",
            summary="Broken JSX",
            actions=[
                PatchAction(
                    file_path="src/components/POSScreen.tsx",
                    search_block='  return <div className="text-xs">Don\'t miss total</div>;',
                    replace_block='  return <div className="text-xl">{total</div>;',
                    explanation="Broken brace",
                )
            ],
        )
        bad_report = verify_patch_set(broken_patch, mock_github)
        self.assertFalse(bad_report.passed)
        self.assertIn("invalid syntax", (bad_report.error_message or "").lower())

    async def test_patch_generator_accepts_approved_status_and_injects_plan_spec(self):
        exploring_task = self.approved_task.model_copy(update={"status": TaskStatus.EXPLORING})
        patch_ready_task = self.approved_task.model_copy(
            update={"status": TaskStatus.PATCH_READY, "confidence_score": 99.5}
        )
        self.mock_db.get_task.side_effect = [self.approved_task, exploring_task]
        self.mock_db.get_plan.return_value = self.sample_plan
        self.mock_db.update_task_status.return_value = patch_ready_task

        verified_patch_set = PatchSet(
            task_id="task-l4-1",
            summary="Implemented Option B",
            actions=[
                PatchAction(
                    file_path="src/components/POSScreen.tsx",
                    search_block="text-base",
                    replace_block="text-xl",
                    explanation="Perbesar teks header",
                )
            ],
            confidence_score=99.5,
            verification_details={
                "passed": True,
                "confidence_score": 99.5,
                "exact_match_score": 50.0,
                "ast_score": 30.0,
                "safety_score": 19.5,
                "checked_files": ["src/components/POSScreen.tsx"],
                "checks_passed": 2,
                "checks_total": 2,
            },
        )

        captured_kwargs = {}

        async def fake_run_exploration(task, db=None, language="en", plan_context=None, plan_affected_files=None):
            captured_kwargs["plan_context"] = plan_context
            captured_kwargs["plan_affected_files"] = plan_affected_files
            return verified_patch_set

        mock_engine = MagicMock()
        mock_engine.model_name = "gemini-flash-latest"
        mock_engine.run_exploration = AsyncMock(side_effect=fake_run_exploration)

        use_case = PatchGeneratorUseCase(
            engine_factory=MagicMock(return_value=mock_engine),
            github_factory=MagicMock(return_value=MagicMock()),
        )

        updated_task, result_patch = await use_case.execute(
            task_id="task-l4-1",
            db=self.mock_db,
            settings=self.mock_settings,
            language="id",
        )

        self.assertEqual(updated_task.status, TaskStatus.PATCH_READY)
        self.assertEqual(result_patch.confidence_score, 99.5)
        self.assertIn("Option B", captured_kwargs["plan_context"] or "")
        self.assertEqual(captured_kwargs["plan_affected_files"], ["src/components/POSScreen.tsx"])
        self.mock_db.update_task_status.assert_called_with(
            "task-l4-1",
            TaskStatus.PATCH_READY,
            summary="Implemented Option B",
            confidence_score=99.5,
            verification_breakdown=verified_patch_set.verification_details,
        )

    @patch("app.presentation.api_v1.tasks.patch_generator_use_case")
    def test_decide_approve_with_auto_generate_patch(self, mock_patch_uc):
        plan_ready_task = self.approved_task.model_copy(update={"status": TaskStatus.PLAN_READY})
        patch_ready_task = self.approved_task.model_copy(
            update={"status": TaskStatus.PATCH_READY, "confidence_score": 99.5}
        )
        self.mock_db.get_task.return_value = plan_ready_task
        self.mock_db.get_plan.return_value = self.sample_plan
        self.mock_db.update_task_status.return_value = self.approved_task

        mock_patch_uc.execute = AsyncMock(return_value=(patch_ready_task, MagicMock()))

        res = client.post(
            "/api/v1/tasks/task-l4-1/decide",
            json={
                "decision": "approve",
                "selected_option": "B",
                "auto_generate_patch": True,
                "language": "id",
            },
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "patch_ready")
        self.assertEqual(data["confidence_score"], 99.5)
        mock_patch_uc.execute.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
