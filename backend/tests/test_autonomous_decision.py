from __future__ import annotations

import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-key")

from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.ai.policy_gate import evaluate_plan_risk, extract_option_id
from app.infrastructure.ai.safety_guard import (
    evaluate_plan_safety,
    reset_runtime_kill_switch,
    set_runtime_kill_switch,
)
from app.use_cases.autonomous_decision import AutonomousDecisionService


def _make_plan(
    *,
    affected_files: list[str] | None = None,
    questions: list[str] | None = None,
    effort: str = "Low (15 mins)",
    recommendation: str = "Option B",
) -> StandardPlan:
    files = ["backend/app/utils/helper.py"] if affected_files is None else affected_files
    return StandardPlan(
        task_id="task-auto-1",
        problem_summary="Null pointer in helper",
        knowns=["Trace shows helper.py line 12"],
        unknowns=[],
        options=[
            PlanOption(
                id="A",
                title="Quick guard",
                steps=["Add None check"],
                affected_files=files,
                estimated_effort="Low (10 mins)",
                risks="Minimal",
            ),
            PlanOption(
                id="B",
                title="Targeted fix with unit test",
                steps=["Validate input", "Add test"],
                affected_files=files,
                estimated_effort=effort,
                risks="Low",
            ),
        ],
        impact=ImpactAssessment(
            functionality="Prevents crash",
            data_integrity="None",
            performance="Negligible",
            security="None",
        ),
        recommendation=recommendation,
        recommendation_reason="Balanced and safe",
        test_suggestions=["Test None input"],
        questions_for_owner=questions or [],
    )


def _make_task(status: TaskStatus = TaskStatus.PLAN_READY) -> TaskRecord:
    now = datetime.now(timezone.utc)
    return TaskRecord(
        id="task-auto-1",
        title="Fix NullPointer in helper",
        description="Crash on empty payload",
        repo_full_name="owner/repo",
        status=status,
        created_at=now,
        updated_at=now,
    )


def _make_settings(**overrides) -> SimpleNamespace:
    defaults = {
        "autonomous_mode": True,
        "autonomous_auto_merge": False,
        "autonomous_kill_switch": False,
        "read_only_mode": False,
        "autonomous_daily_budget_usd": 1.00,
        "autonomous_task_max_tokens": 120_000,
        "autonomous_max_loop_cycles": 3,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _make_mock_db() -> MagicMock:
    db = MagicMock()
    db.get_logs.return_value = []
    db.get_daily_token_logs.return_value = []
    db.update_task_status.side_effect = lambda tid, st: _make_task(status=st)
    return db


class TestEvaluatePlanRisk(unittest.TestCase):
    def test_extract_option_id(self):
        self.assertEqual(extract_option_id("Option B"), "B")
        self.assertEqual(extract_option_id("c"), "C")
        self.assertIsNone(extract_option_id(""))

    def test_low_risk_plan_auto_approves(self):
        plan = _make_plan(affected_files=["src/utils/format.py", "tests/test_format.py"])
        decision = evaluate_plan_risk(plan)
        self.assertEqual(decision.decision, "auto_approve")
        self.assertEqual(decision.risk_level, "low")
        self.assertTrue(decision.auto_approve_eligible)
        self.assertEqual(decision.metrics["option_id"], "B")

    def test_sensitive_path_triggers_human_review_high(self):
        plan = _make_plan(affected_files=["backend/app/auth/jwt_handler.py"])
        decision = evaluate_plan_risk(plan)
        self.assertEqual(decision.decision, "human_review")
        self.assertEqual(decision.risk_level, "high")
        self.assertIn("sensitive_path", decision.rules_triggered)

    def test_blast_radius_over_max_files_triggers_medium(self):
        plan = _make_plan(affected_files=["a.py", "b.py", "c.py", "d.py"])
        decision = evaluate_plan_risk(plan)
        self.assertEqual(decision.decision, "human_review")
        self.assertEqual(decision.risk_level, "medium")
        self.assertIn("blast_radius_files", decision.rules_triggered)

    def test_open_owner_questions_triggers_medium(self):
        plan = _make_plan(questions=["Should we keep legacy API format?"])
        decision = evaluate_plan_risk(plan)
        self.assertEqual(decision.decision, "human_review")
        self.assertEqual(decision.risk_level, "medium")
        self.assertIn("owner_questions_pending", decision.rules_triggered)

    def test_empty_affected_files_triggers_medium(self):
        plan = _make_plan(affected_files=[])
        decision = evaluate_plan_risk(plan)
        self.assertEqual(decision.decision, "human_review")
        self.assertEqual(decision.risk_level, "medium")
        self.assertIn("no_affected_files", decision.rules_triggered)

    def test_high_effort_triggers_medium(self):
        plan = _make_plan(effort="High (3 days)")
        decision = evaluate_plan_risk(plan)
        self.assertEqual(decision.decision, "human_review")
        self.assertEqual(decision.risk_level, "medium")
        self.assertIn("high_effort_estimate", decision.rules_triggered)


class TestAutonomousDecisionService(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        reset_runtime_kill_switch()

    def tearDown(self) -> None:
        reset_runtime_kill_switch()

    async def test_low_risk_autonomous_mode_approves_and_triggers_patch(self):
        db = _make_mock_db()
        task = _make_task(TaskStatus.PLAN_READY)
        plan = _make_plan(affected_files=["src/service.py"])
        settings = _make_settings(autonomous_mode=True)

        patch_gen = MagicMock()
        patch_gen.execute = AsyncMock(return_value=(_make_task(TaskStatus.PATCH_READY), None))

        service = AutonomousDecisionService(patch_generator=patch_gen)
        result_task, _ = await service.maybe_auto_decide(
            task=task,
            plan=plan,
            db=db,
            settings=settings,
        )

        self.assertEqual(plan.selected_option, "B")
        db.save_plan.assert_called_once_with(plan)
        db.update_task_status.assert_called_once_with("task-auto-1", TaskStatus.APPROVED)
        patch_gen.execute.assert_awaited_once()
        self.assertEqual(result_task.status, TaskStatus.PATCH_READY)

    async def test_autonomous_mode_disabled_stays_plan_ready(self):
        db = _make_mock_db()
        task = _make_task(TaskStatus.PLAN_READY)
        plan = _make_plan(affected_files=["src/service.py"])
        settings = _make_settings(autonomous_mode=False)

        patch_gen = MagicMock()
        patch_gen.execute = AsyncMock()

        service = AutonomousDecisionService(patch_generator=patch_gen)
        result_task, patch_set = await service.maybe_auto_decide(
            task=task,
            plan=plan,
            db=db,
            settings=settings,
        )

        self.assertIsNone(plan.selected_option)
        db.update_task_status.assert_not_called()
        patch_gen.execute.assert_not_awaited()
        self.assertEqual(result_task.status, TaskStatus.PLAN_READY)
        self.assertIsNone(patch_set)

    async def test_sensitive_plan_stays_plan_ready_even_when_autonomous(self):
        db = _make_mock_db()
        task = _make_task(TaskStatus.PLAN_READY)
        plan = _make_plan(affected_files=["backend/app/payments/stripe.py"])
        settings = _make_settings(autonomous_mode=True)

        patch_gen = MagicMock()
        patch_gen.execute = AsyncMock()

        service = AutonomousDecisionService(patch_generator=patch_gen)
        result_task, _ = await service.maybe_auto_decide(
            task=task,
            plan=plan,
            db=db,
            settings=settings,
        )

        db.update_task_status.assert_not_called()
        patch_gen.execute.assert_not_awaited()
        self.assertEqual(result_task.status, TaskStatus.PLAN_READY)

    async def test_kill_switch_halts_autonomous_decision(self):
        set_runtime_kill_switch(True, actor="owner@example.com", reason="Incident freeze")
        db = _make_mock_db()
        task = _make_task(TaskStatus.PLAN_READY)
        plan = _make_plan(affected_files=["src/service.py"])
        settings = _make_settings(autonomous_mode=True)

        policy = evaluate_plan_risk(plan)
        verdict = evaluate_plan_safety(db=db, task=task, policy=policy, settings=settings)
        self.assertFalse(verdict.allowed)
        self.assertEqual(verdict.halted_by, "kill_switch")

        patch_gen = MagicMock()
        patch_gen.execute = AsyncMock()

        service = AutonomousDecisionService(patch_generator=patch_gen)
        result_task, _ = await service.maybe_auto_decide(
            task=task,
            plan=plan,
            db=db,
            settings=settings,
        )
        patch_gen.execute.assert_not_awaited()
        self.assertEqual(result_task.status, TaskStatus.PLAN_READY)
