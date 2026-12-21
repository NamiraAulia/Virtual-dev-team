from __future__ import annotations

import asyncio
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.plan import (
    BlastRadiusItem,
    BusinessFlowStep,
    CriticalQuestion,
    DecisionCriterion,
    DecisionMatrix,
    DecisionMatrixRow,
    GapAnalysisItem,
    ImpactAssessment,
    PlanOption,
    StandardPlan,
    compute_decision_matrix,
)
from app.domain.task import AnalysisType, ExecutionMode, TaskCreate, TaskStatus
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.security.auth import Principal, verify_api_key
from app.main import app
from app.use_cases.autonomous_decision import AutonomousDecisionService
from app.use_cases.kpi_service import KPIService
from app.use_cases.patch_generator import InvalidTaskStatusError, PatchGeneratorUseCase
from app.use_cases.plan_export import render_plan_markdown


def _build_sample_plan(task_id: str) -> StandardPlan:
    matrix = compute_decision_matrix(
        DecisionMatrix(
            criteria=[
                DecisionCriterion(name="Speed", weight=2),
                DecisionCriterion(name="Safety", weight=5),
                DecisionCriterion(name="Maintainability", weight=3),
            ],
            rows=[
                DecisionMatrixRow(
                    option_id="A",
                    scores={"Speed": 5, "Safety": 2, "Maintainability": 2},
                    pros="Fast",
                    cons="Risky",
                ),
                DecisionMatrixRow(
                    option_id="B",
                    scores={"Speed": 4, "Safety": 5, "Maintainability": 4},
                    pros="Balanced",
                    cons="Moderate effort",
                ),
                DecisionMatrixRow(
                    option_id="C",
                    scores={"Speed": 1, "Safety": 5, "Maintainability": 5},
                    pros="Cleanest",
                    cons="Slow",
                ),
            ],
        )
    )
    return StandardPlan(
        task_id=task_id,
        problem_summary="Permintaan fitur diskon bertingkat per cabang pada alur checkout.",
        knowns=["Checkout memakai OrderService di backend."],
        unknowns=["Apakah diskon boleh digabung dengan voucher?"],
        options=[
            PlanOption(
                id="A",
                title="Diskon Hardcoded",
                steps=["Tambah if-else di checkout"],
                affected_files=["src/checkout.py"],
                estimated_effort="Low (30 mins)",
                risks="Sulit dirawat",
            ),
            PlanOption(
                id="B",
                title="Rule Engine Diskon Terstruktur",
                steps=["Buat tabel discount_rules", "Evaluasi di OrderService"],
                affected_files=["src/checkout.py", "src/discount.py"],
                estimated_effort="Medium (2 hours)",
                risks="Minimal",
            ),
            PlanOption(
                id="C",
                title="Promo Microservice Terpisah",
                steps=["Pisah service promo"],
                affected_files=["src/checkout.py", "src/promo_client.py"],
                estimated_effort="High (2 days)",
                risks="Overkill",
            ),
        ],
        impact=ImpactAssessment(
            functionality="Mengubah kalkulasi subtotal checkout.",
            data_integrity="Menambah kolom discount_amount pada tabel orders.",
            performance="Dampak minimal (< 5ms).",
            security="Perlu validasi diskon di server, bukan client.",
        ),
        recommendation="Option B",
        recommendation_reason="Seimbang antara fleksibilitas aturan bisnis dan risiko regresi.",
        test_suggestions=["Uji kombinasi diskon + pajak"],
        questions_for_owner=["Apakah diskon berlaku untuk transaksi lama?"],
        critical_questions=[
            CriticalQuestion(
                category="business_rule",
                question="Apakah diskon bertingkat boleh digabung dengan kode voucher?",
                why_it_matters="Menghindari kerugian margin akibat double-discount.",
                if_ignored_risk="Total belanja bisa menjadi negatif atau jauh di bawah HPP.",
            ),
        ],
        business_process_flow=[
            BusinessFlowStep(
                step_number=1,
                actor="Kasir",
                action="Memilih item keranjang dan menekan tombol bayar.",
                data_touched="cart_items",
                code_ref="src/checkout.py:12",
            ),
        ],
        blast_radius=[
            BlastRadiusItem(
                component="Laporan Pendapatan Harian",
                impact_type="database",
                severity="high",
                reason="Total net_amount berubah jika diskon tidak dipisah dari gross_amount.",
                code_ref="src/reports.py:88",
            ),
        ],
        gap_analysis=[
            GapAnalysisItem(
                area="Aturan Diskon Cabang",
                current_state="Hanya mendukung 1 diskon flat global.",
                target_state="Diskon bertingkat berbeda tiap cabang.",
                gap_description="Belum ada relasi branch_id pada tabel diskon.",
                severity="high",
                effort="Medium",
                evidence="src/checkout.py:45",
            ),
        ],
        decision_matrix=matrix,
    )


class TestCriticalAnalysisMode(unittest.TestCase):
    def setUp(self) -> None:
        SupabaseClient._offline_mode = True
        SupabaseClient._initialized = True
        SupabaseClient._mem_tasks.clear()
        SupabaseClient._plans_cache.clear()
        SupabaseClient._mem_logs.clear()
        self.db = SupabaseClient(url="http://offline", key="offline")
        self._orig_overrides = dict(app.dependency_overrides)
        self.settings = Settings(
            google_generative_ai_api_key="test-key",
            github_personal_access_token="test-gh",
            supabase_url="http://offline",
            supabase_service_role_key="offline",
            autonomous_mode=True,
            autonomous_kill_switch=False,
        )

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(self._orig_overrides)

    def test_compute_decision_matrix_deterministic(self) -> None:
        raw = DecisionMatrix(
            criteria=[
                DecisionCriterion(name="Speed", weight=2),
                DecisionCriterion(name="Safety", weight=5),
                DecisionCriterion(name="Maintainability", weight=3),
            ],
            rows=[
                DecisionMatrixRow(option_id="a", scores={"speed": 5, "safety": 2, "maintainability": 2}),
                DecisionMatrixRow(option_id="b", scores={"Speed": 4, "Safety": 5, "Maintainability": 4}),
                DecisionMatrixRow(option_id="c", scores={"Speed": 1, "Safety": 5, "Maintainability": 5}),
            ],
        )
        result = compute_decision_matrix(raw)
        # A: (5*2 + 2*5 + 2*3) / 10 = 2.6
        # B: (4*2 + 5*5 + 4*3) / 10 = 4.5
        # C: (1*2 + 5*5 + 5*3) / 10 = 4.2
        self.assertEqual(result.weighted_totals["A"], 2.6)
        self.assertEqual(result.weighted_totals["B"], 4.5)
        self.assertEqual(result.weighted_totals["C"], 4.2)
        self.assertEqual(result.winner, "B")

    def test_autonomous_decision_blocked_for_analysis_only(self) -> None:
        task = self.db.create_task(
            TaskCreate(
                title="Analisis Fitur Diskon Bertingkat",
                description="User minta diskon per cabang",
                repo_full_name="owner/repo",
                execution_mode=ExecutionMode.ANALYSIS_ONLY,
                analysis_type=AnalysisType.FEATURE_ANALYSIS,
            )
        )
        task = self.db.update_task_status(task.id, TaskStatus.PLAN_READY) or task
        plan = _build_sample_plan(task.id)
        plan.questions_for_owner = []  # even if no questions, analysis_only MUST halt
        self.db.save_plan(plan)

        mock_patch_gen = MagicMock()
        mock_patch_gen.execute = AsyncMock()
        svc = AutonomousDecisionService(patch_generator=mock_patch_gen)

        updated_task, patch_set = asyncio.run(
            svc.maybe_auto_decide(task=task, plan=plan, db=self.db, settings=self.settings)
        )
        self.assertIsNone(patch_set)
        self.assertEqual(updated_task.status, TaskStatus.PLAN_READY)
        mock_patch_gen.execute.assert_not_called()

    def test_patch_generator_blocks_analysis_only_task(self) -> None:
        task = self.db.create_task(
            TaskCreate(
                title="Gap Analysis Checkout",
                description="Analisis gap fitur checkout",
                repo_full_name="owner/repo",
                execution_mode=ExecutionMode.ANALYSIS_ONLY,
                analysis_type=AnalysisType.GAP_ANALYSIS,
            )
        )
        patch_gen = PatchGeneratorUseCase()
        with self.assertRaises(InvalidTaskStatusError):
            asyncio.run(patch_gen.execute(task_id=task.id, db=self.db, settings=self.settings))

    def test_render_plan_markdown_includes_all_five_pillars(self) -> None:
        task = self.db.create_task(
            TaskCreate(
                title="Diskon Bertingkat",
                description="Analisis dampak diskon per cabang",
                repo_full_name="owner/repo",
                execution_mode=ExecutionMode.ANALYSIS_ONLY,
                analysis_type=AnalysisType.FEATURE_ANALYSIS,
                business_context="Diminta oleh tim operasional untuk promo Q4.",
            )
        )
        plan = _build_sample_plan(task.id)
        md, filename = render_plan_markdown(task, plan)

        self.assertTrue(filename.endswith(".md"))
        self.assertIn("Pertanyaan Kritis", md)
        self.assertIn("Peta Alur Bisnis", md)
        self.assertIn("Blast Radius", md)
        self.assertIn("Gap Analysis", md)
        self.assertIn("Weighted Decision Matrix", md)
        self.assertIn("**4.50**", md)
        self.assertIn("promo Q4", md)

    def test_parse_json_plan_strips_think_block_and_raises_on_truncated_json(self) -> None:
        from app.use_cases.plan_generator import PlanGeneratorUseCase

        pg = PlanGeneratorUseCase()
        raw_with_think = (
            "<think>Let me inspect {some: pseudo} thoughts first.</think>\n"
            "```json\n"
            '{"problem_summary": "Refresh wipes plan", "options": []}\n'
            "```"
        )
        parsed = pg._parse_json_plan(raw_with_think, "task-123")
        self.assertEqual(parsed["problem_summary"], "Refresh wipes plan")
        self.assertEqual(parsed["task_id"], "task-123")

        with self.assertRaises(ValueError):
            pg._parse_json_plan('{"problem_summary": "truncated...', "task-123")

    def test_fallback_plan_marks_is_fallback_and_avoids_kasir_text(self) -> None:
        from app.use_cases.plan_generator import PlanGeneratorUseCase

        task = self.db.create_task(
            TaskCreate(
                title="Hasil analisis hilang setelah halaman di-refresh",
                description="Setelah refresh F5 di dashboard Virtual Dev Team, plan hilang.",
                repo_full_name="NamiraAulia/Virtual-dev-team",
                execution_mode=ExecutionMode.ANALYSIS_ONLY,
                analysis_type=AnalysisType.BUG_RCA,
            )
        )
        pg = PlanGeneratorUseCase()
        plan = pg._generate_contextual_fallback_plan(
            task,
            language="id",
            repo_files=["backend/app/main.py", "frontend/src/App.tsx"],
            fallback_reason="Primary (deepseek-v4.1-flash): empty content",
        )
        self.assertTrue(plan.is_fallback)
        self.assertIn("empty content", plan.fallback_reason or "")
        self.assertNotIn("kasir", plan.impact.functionality.lower())
        self.assertEqual(plan.options[0].affected_files, ["backend/app/main.py"])

    def test_api_complete_analysis_export_and_kpi(self) -> None:
        task = self.db.create_task(
            TaskCreate(
                title="Analisis Fitur Baru",
                description="Tambah multi-outlet",
                repo_full_name="owner/repo",
                execution_mode=ExecutionMode.ANALYSIS_ONLY,
                analysis_type=AnalysisType.FEATURE_ANALYSIS,
            )
        )
        self.db.update_task_status(task.id, TaskStatus.PLAN_READY)
        self.db.save_plan(_build_sample_plan(task.id))

        app.dependency_overrides[verify_api_key] = lambda: Principal(
            kind="api_key", subject="test-owner"
        )
        client = TestClient(app)

        # Export endpoint works
        export_resp = client.get(f"/api/v1/tasks/{task.id}/plan/export")
        self.assertEqual(export_resp.status_code, 200)
        export_data = export_resp.json()
        self.assertIn("Weighted Decision Matrix", export_data["markdown"])

        # Auto-patch attempt on analysis_only task is rejected with 400
        bad_resp = client.post(
            f"/api/v1/tasks/{task.id}/decide",
            json={"decision": "approve", "selected_option": "B", "auto_generate_patch": True},
        )
        self.assertEqual(bad_resp.status_code, 400)

        # Completing analysis transitions cleanly to analysis_completed
        done_resp = client.post(
            f"/api/v1/tasks/{task.id}/decide",
            json={"decision": "complete_analysis", "selected_option": "B"},
        )
        self.assertEqual(done_resp.status_code, 200)
        self.assertEqual(done_resp.json()["status"], "analysis_completed")

        # KPI counts analysis_completed positively (100% acceptance, not rejected)
        kpi = KPIService().compute_summary(self.db)
        self.assertEqual(kpi.metrics.accepted_tasks, 1)
        self.assertEqual(kpi.metrics.rejected_tasks, 0)
        self.assertEqual(kpi.metrics.acceptance_rate_pct, 100.0)

    def test_plan_generation_records_token_usage_for_kpi(self) -> None:
        import asyncio
        import json
        from unittest.mock import AsyncMock, patch
        from app.use_cases.plan_generator import PlanGeneratorUseCase

        task = self.db.create_task(
            TaskCreate(
                title="Audit token tracking",
                description="Verify plan token usage appears in KPI",
                repo_full_name="owner/repo",
                execution_mode=ExecutionMode.ANALYSIS_ONLY,
                analysis_type=AnalysisType.BUG_RCA,
            )
        )
        sample_json = json.dumps(_build_sample_plan(task.id).model_dump(mode="json"))

        async def _fake_compat_chat(**kwargs):
            usage_out = kwargs.get("usage_out")
            if usage_out is not None:
                usage_out["prompt_tokens"] = 1200
                usage_out["completion_tokens"] = 800
                usage_out["total_tokens"] = 2000
            return sample_json

        from types import SimpleNamespace

        pg = PlanGeneratorUseCase()
        fake_settings = SimpleNamespace(
            github_personal_access_token="",
            openai_compatible_api_key="test-key",
            openai_compatible_base_url="https://inference.freepi.ai/v1",
            openai_compatible_model="deepseek-v4.1-flash",
            google_generative_ai_api_key="",
        )
        with (
            patch("app.use_cases.plan_generator.call_openai_compatible_chat", side_effect=_fake_compat_chat),
            patch("app.use_cases.plan_generator.notifier.send_plan_ready_alert", new=AsyncMock()),
        ):
            _, plan = asyncio.run(
                pg.execute(
                    task_id=task.id,
                    db=self.db,
                    settings=fake_settings,
                    model_name="deepseek-v4.1-flash",
                    language="id",
                )
            )

        self.assertEqual(plan.prompt_tokens, 1200)
        self.assertEqual(plan.completion_tokens, 800)
        self.assertEqual(plan.total_tokens, 2000)
        self.assertEqual(plan.model_used, "deepseek-v4.1-flash")

        kpi = KPIService().compute_summary(self.db)
        self.assertEqual(kpi.metrics.total_prompt_tokens, 1200)
        self.assertEqual(kpi.metrics.total_completion_tokens, 800)
        self.assertEqual(kpi.metrics.total_tokens, 2000)
        self.assertGreater(kpi.metrics.estimated_cost_usd, 0.0)

    def test_parse_json_plan_unwraps_wrapper_and_gives_clear_error_instead_of_none(self) -> None:
        from app.use_cases.plan_generator import PlanGeneratorUseCase

        pg = PlanGeneratorUseCase()

        # Wrapper object {"plan": {...}}
        wrapped = '{"plan": {"problem_summary": "Wrapped summary", "options": []}}'
        parsed = pg._parse_json_plan(wrapped, "task-wrap")
        self.assertEqual(parsed["problem_summary"], "Wrapped summary")
        self.assertEqual(parsed["task_id"], "task-wrap")

        # Prose with stray braces followed by valid StandardPlan JSON
        noisy = 'Note: {foo} is not JSON. Here is the plan: {"problem_summary": "Clean", "options": []}'
        parsed_noisy = pg._parse_json_plan(noisy, "task-noisy")
        self.assertEqual(parsed_noisy["problem_summary"], "Clean")

        # Empty response should never say ": None"
        with self.assertRaises(ValueError) as empty_ctx:
            pg._parse_json_plan("   ", "task-empty")
        self.assertNotIn("None", str(empty_ctx.exception))
        self.assertIn("empty response", str(empty_ctx.exception))

        # Non-plan JSON (e.g. tool call) should never say ": None"
        with self.assertRaises(ValueError) as tool_ctx:
            pg._parse_json_plan('{"tool": "read_file", "file_path": "a.py"}', "task-tool")
        self.assertNotIn("None", str(tool_ctx.exception))
        self.assertIn("missing required keys", str(tool_ctx.exception))

    def test_compat_model_retries_once_when_returning_tool_call_json(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from app.use_cases.plan_generator import PlanGeneratorUseCase

        task = self.db.create_task(
            TaskCreate(
                title="Fix qa_reviewer todo",
                description="Refactor todo_fixme in backend/app/infrastructure/ai/qa_reviewer.py",
                repo_full_name="owner/repo",
                execution_mode=ExecutionMode.PLAN_THEN_PATCH,
                analysis_type=AnalysisType.BUG_RCA,
            )
        )
        valid_plan = _build_sample_plan(task.id).model_dump_json()
        calls: list[dict[str, str]] = []

        async def _fake_compat_chat(**kwargs):
            calls.append({
                "system_instruction": kwargs.get("system_instruction", ""),
                "user_prompt": kwargs.get("user_prompt", ""),
            })
            if len(calls) == 1:
                return '{"tool": "read_file", "file_path": "backend/app/infrastructure/ai/qa_reviewer.py"}'
            return valid_plan

        pg = PlanGeneratorUseCase()
        fake_settings = SimpleNamespace(
            github_personal_access_token="",
            openai_compatible_api_key="test-key",
            openai_compatible_base_url="https://inference.freepi.ai/v1",
            openai_compatible_model="deepseek-v4.1-flash",
            google_generative_ai_api_key="",
        )
        with (
            patch("app.use_cases.plan_generator.call_openai_compatible_chat", side_effect=_fake_compat_chat),
            patch("app.use_cases.plan_generator.notifier.send_plan_ready_alert", new=AsyncMock()),
        ):
            _, plan = asyncio.run(
                pg.execute(
                    task_id=task.id,
                    db=self.db,
                    settings=fake_settings,
                    model_name="deepseek-v4.1-flash",
                    language="id",
                )
            )

        self.assertEqual(len(calls), 2)
        self.assertIn("SINGLE-TURN JSON MODE", calls[0]["system_instruction"])
        self.assertIn("CORRECTION REQUIRED", calls[1]["user_prompt"])
        self.assertFalse(plan.is_fallback)
        self.assertEqual(plan.model_used, "deepseek-v4.1-flash")


if __name__ == "__main__":
    unittest.main()
