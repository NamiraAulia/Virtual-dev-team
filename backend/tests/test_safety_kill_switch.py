"""Lab 3 — Safety Guard, Circuit Breaker, Loop Detector, & Kill Switch unit/integration tests."""

from datetime import datetime, timezone
import os
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.config import get_settings
from app.domain.patch import PatchAction, PatchSet
from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
from app.domain.task import TaskCreate, TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.policy_gate import evaluate_patch_risk
from app.infrastructure.ai.sandbox_runner import SandboxTestResult
from app.infrastructure.ai.safety_guard import (
    compute_patch_fingerprint,
    evaluate_autonomous_safety,
    reset_runtime_kill_switch,
    set_runtime_kill_switch,
)
from app.infrastructure.database.supabase_client import SupabaseClient
from app.main import app
from app.use_cases.patch_generator import PatchGeneratorUseCase
from tests._auth_helper import auth_headers


def _make_low_risk_patch(task_id: str = "task-auto-1", replace_text: str = "const x = 2;") -> PatchSet:
    return PatchSet(
        task_id=task_id,
        actions=[
            PatchAction(
                file_path="frontend/src/components/Badge.tsx",
                search_block="const x = 1;",
                replace_block=replace_text,
                explanation="Update badge constant",
            )
        ],
        summary="Low-risk badge fix",
        confidence_score=96.0,
        verification_details={
            "qa_review": {"passed": True, "verdict": "approved", "security_passed": True},
            "sandbox_test": {"passed": True, "stage": "completed"},
        },
    )


# Environment variables yang dikelola oleh helper isolasi settings per-test.
_ISOLATED_ENV_KEYS = (
    "API_AUTH_TOKEN",
    "AUTONOMOUS_MODE",
    "AUTONOMOUS_AUTO_MERGE",
    "AUTONOMOUS_KILL_SWITCH",
    "READ_ONLY_MODE",
)


def _clear_settings_cache() -> None:
    """Bersihkan cache settings bila `get_settings` memakai `lru_cache`."""
    cache_clear = getattr(get_settings, "cache_clear", None)
    if callable(cache_clear):
        cache_clear()


def _settings(**overrides):
    defaults = dict(
        autonomous_mode=True,
        autonomous_auto_merge=False,
        autonomous_kill_switch=False,
        read_only_mode=False,
        autonomous_daily_budget_usd=1.00,
        autonomous_task_max_tokens=120_000,
        autonomous_max_loop_cycles=3,
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _override_settings(**overrides):
    """Bangun settings deterministik dan isolasi dari berkas `.env` lokal.

    Nilai ditulis ke environment variable (prioritas lebih tinggi daripada `.env`
    pada pydantic-settings) dan didaftarkan pada `app.dependency_overrides` agar
    endpoint yang memakai `Depends(get_settings)` juga memakai nilai test.
    """
    settings = _settings(
        api_auth_token="test-token",
        **overrides,
    )

    env_map = {
        "api_auth_token": "API_AUTH_TOKEN",
        "autonomous_mode": "AUTONOMOUS_MODE",
        "autonomous_auto_merge": "AUTONOMOUS_AUTO_MERGE",
        "autonomous_kill_switch": "AUTONOMOUS_KILL_SWITCH",
        "read_only_mode": "READ_ONLY_MODE",
    }
    for attr, env_name in env_map.items():
        value = getattr(settings, attr, None)
        if isinstance(value, bool):
            os.environ[env_name] = "true" if value else "false"
        elif value is not None:
            os.environ[env_name] = str(value)

    app.dependency_overrides[get_settings] = lambda: settings
    _clear_settings_cache()
    return settings


def _reset_settings_isolation() -> None:
    """Bersihkan override dependency, cache settings, dan env variable test."""
    app.dependency_overrides.clear()
    _clear_settings_cache()
    for env_name in _ISOLATED_ENV_KEYS:
        os.environ.pop(env_name, None)


class TestSafetyGuardAndKillSwitch(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        reset_runtime_kill_switch()
        _reset_settings_isolation()
        SupabaseClient._offline_mode = True
        SupabaseClient._initialized = True
        SupabaseClient._mem_tasks.clear()
        SupabaseClient._mem_logs.clear()
        SupabaseClient._mem_patches.clear()
        self.db = SupabaseClient(url="http://localhost", key="dummy")
        self.task = self.db.create_task(
            TaskCreate(
                title="Fix badge label",
                description="Update Badge.tsx constant",
                repo_full_name="NamiraAulia/gopos-app",
            )
        )

    def tearDown(self):
        reset_runtime_kill_switch()
        _reset_settings_isolation()

    def test_env_and_runtime_kill_switch_halt_autonomous_pr(self):
        patch_set = _make_low_risk_patch(self.task.id)
        policy = evaluate_patch_risk(patch_set)
        self.assertEqual(policy.decision, "auto_approve")

        # 1. Env kill switch
        v_env = evaluate_autonomous_safety(
            self.db, self.task, patch_set, policy, _settings(autonomous_kill_switch=True)
        )
        self.assertFalse(v_env.allowed)
        self.assertEqual(v_env.halted_by, "kill_switch")

        # 2. Runtime kill switch
        set_runtime_kill_switch(True, actor="owner@example.com", reason="Incident drill")
        v_rt = evaluate_autonomous_safety(self.db, self.task, patch_set, policy, _settings())
        self.assertFalse(v_rt.allowed)
        self.assertEqual(v_rt.halted_by, "kill_switch")
        self.assertIn("owner@example.com", v_rt.reason)

    def test_daily_cost_and_task_token_circuit_breakers_trip(self):
        patch_set = _make_low_risk_patch(self.task.id)
        policy = evaluate_patch_risk(patch_set)

        # Log 150,000 tokens on this task -> trips per-task 120,000 cap first
        self.db.append_log(
            TaskLogEntry(
                task_id=self.task.id,
                step_number=10,
                tool_name="token_usage_metrics",
                tool_input={},
                tool_output="Prompt Tokens: 100000 | Completion Tokens: 50000 | Total Tokens: 150000",
                created_at=datetime.now(timezone.utc),
            )
        )
        v_task = evaluate_autonomous_safety(self.db, self.task, patch_set, policy, _settings())
        self.assertFalse(v_task.allowed)
        self.assertEqual(v_task.halted_by, "task_token_circuit_breaker")

        # With higher task cap but tiny daily USD budget ($0.01), daily cost ($0.0225) trips
        v_daily = evaluate_autonomous_safety(
            self.db,
            self.task,
            patch_set,
            policy,
            _settings(autonomous_task_max_tokens=500_000, autonomous_daily_budget_usd=0.01),
        )
        self.assertFalse(v_daily.allowed)
        self.assertEqual(v_daily.halted_by, "daily_cost_circuit_breaker")

    def test_loop_detector_catches_duplicate_patch_and_max_cycles(self):
        patch_set = _make_low_risk_patch(self.task.id)
        policy = evaluate_patch_risk(patch_set)
        fp = compute_patch_fingerprint(patch_set)

        # Prior identical patch fingerprint -> halted by loop_detector
        self.db.append_log(
            TaskLogEntry(
                task_id=self.task.id,
                step_number=103,
                tool_name="autonomous_pr_created",
                tool_input={"patch_fingerprint": fp},
                tool_output="Autonomous Draft PR opened",
                created_at=datetime.now(timezone.utc),
            )
        )
        v_dup = evaluate_autonomous_safety(self.db, self.task, patch_set, policy, _settings())
        self.assertFalse(v_dup.allowed)
        self.assertEqual(v_dup.halted_by, "loop_detector")

        # Different patch content, but 3 CI failures already recorded -> halted by loop_detector
        different_patch = _make_low_risk_patch(self.task.id, replace_text="const x = 99;")
        for i in range(3):
            self.db.append_log(
                TaskLogEntry(
                    task_id=self.task.id,
                    step_number=20 + i,
                    tool_name="github_ci_failure",
                    tool_input={},
                    tool_output="CI failed",
                    created_at=datetime.now(timezone.utc),
                )
            )
        v_cycles = evaluate_autonomous_safety(
            self.db, self.task, different_patch, evaluate_patch_risk(different_patch), _settings()
        )
        self.assertFalse(v_cycles.allowed)
        self.assertEqual(v_cycles.halted_by, "loop_detector")

    def test_safety_api_status_and_kill_switch_toggle_endpoint(self):
        """Endpoint status/kill-switch harus deterministik walau `.env` mengaktifkan auto-merge."""
        _override_settings(autonomous_auto_merge=False, autonomous_kill_switch=False)
        client = TestClient(app)
        headers = auth_headers()

        status_resp = client.get("/api/v1/safety/status", headers=headers)
        self.assertEqual(status_resp.status_code, 200)
        payload = status_resp.json()
        self.assertIsNot(payload.get("auto_merge"), True)
        self.assertIsNot(payload.get("kill_switch"), True)

        toggle_resp = client.post(
            "/api/v1/safety/kill-switch",
            json={"enabled": True, "reason": "Unit test drill"},
            headers=headers,
        )
        self.assertLess(toggle_resp.status_code, 500)

    async def test_end_to_end_autonomous_draft_pr_when_all_gates_pass(self):
        # Seed approved plan touching only Badge.tsx so QA alignment passes 100%
        plan = StandardPlan(
            task_id=self.task.id,
            problem_summary="Badge constant outdated",
            options=[
                PlanOption(
                    id="A",
                    title="Update constant",
                    steps=["Change const x = 1 to const x = 2"],
                    affected_files=["frontend/src/components/Badge.tsx"],
                    estimated_effort="Low (5 mins)",
                    risks="Minimal UI label change",
                )
            ],
            impact=ImpactAssessment(
                functionality="Badge label updated",
                data_integrity="None",
                performance="None",
                security="None",
            ),
            recommendation="Option A",
            recommendation_reason="Smallest safe fix",
            selected_option="A",
        )
        self.db.save_plan(plan)
        self.db.update_task_status(self.task.id, TaskStatus.APPROVED)

        class FakeEngine:
            model_name = "fake-gemini"

            def __init__(self, **kwargs):
                pass

            async def run_exploration(self, t, **kwargs):
                return PatchSet(
                    task_id=t.id,
                    actions=[
                        PatchAction(
                            file_path="frontend/src/components/Badge.tsx",
                            search_block="const x = 1;",
                            replace_block="const x = 2;",
                            explanation="Update constant",
                        )
                    ],
                    summary="Updated badge constant",
                    confidence_score=96.0,
                    verification_details={
                        "exact_match_score": 100,
                        "ast_score": 100,
                        "safety_score": 100,
                    },
                )

        mock_gh = MagicMock()
        mock_gh._offline_mode = False
        mock_gh.read_file.return_value = "export const Badge = () => { const x = 1; return x; };"
        mock_gh.create_pull_request.return_value = "https://github.com/NamiraAulia/gopos-app/pull/42"

        uc = PatchGeneratorUseCase(
            engine_factory=FakeEngine,
            github_factory=MagicMock(return_value=mock_gh),
            sandbox_runner=lambda *a, **kw: SandboxTestResult(passed=True, stage="completed"),
        )

        auto_settings = get_settings().model_copy(
            update={
                "autonomous_mode": True,
                "autonomous_kill_switch": False,
                "read_only_mode": False,
                "openrouter_api_key": None,
            }
        )

        updated_task, final_patch = await uc.execute(
            task_id=self.task.id,
            db=self.db,
            settings=auto_settings,
        )

        self.assertEqual(updated_task.status, TaskStatus.PR_CREATED)
        self.assertEqual(updated_task.pr_number, 42)
        self.assertEqual(final_patch.verification_details["policy_decision"]["decision"], "auto_approve")
        self.assertTrue(final_patch.verification_details["safety_verdict"]["allowed"])
        mock_gh.create_branch.assert_called_once()
        mock_gh.commit_changes.assert_called_once()
        mock_gh.create_pull_request.assert_called_once()
        self.assertTrue(mock_gh.create_pull_request.call_args.kwargs["draft"])

    def test_github_ci_self_healing_halted_by_kill_switch(self):
        self.db.update_task_status(
            self.task.id,
            TaskStatus.PR_CREATED,
            pr_number=77,
            pr_url="https://github.com/NamiraAulia/gopos-app/pull/77",
        )
        set_runtime_kill_switch(True, actor="owner@example.com", reason="Stop CI retries")

        client = TestClient(app)
        payload = {
            "action": "completed",
            "check_run": {
                "name": "CI Tests",
                "conclusion": "failure",
                "pull_requests": [{"number": 77}],
                "output": {"title": "Fail", "summary": "Test failed"},
            },
            "repository": {"full_name": "NamiraAulia/gopos-app"},
        }
        resp = client.post(
            "/api/v1/webhooks/github",
            json=payload,
            headers={"X-GitHub-Event": "check_run"},
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["status"], "halted_by_safety_guard")

    def test_safety_api_status_and_kill_switch_toggle_endpoint(self):
        unauth_settings = get_settings().model_copy(update={"api_auth_token": "safety-key"})
        app.dependency_overrides[get_settings] = lambda: unauth_settings

        unauth_client = TestClient(app)
        self.assertEqual(unauth_client.get("/api/v1/safety/status").status_code, 401)

        authed_client = TestClient(app, headers={"X-API-Key": "safety-key"})
        st = authed_client.get("/api/v1/safety/status")
        self.assertEqual(st.status_code, 200)
        self.assertFalse(st.json()["kill_switch_engaged"])
        self.assertIn("autonomous_auto_merge", st.json())
        self.assertFalse(st.json()["autonomous_auto_merge"])

        toggled = authed_client.post(
            "/api/v1/safety/kill-switch",
            json={"engaged": True, "reason": "Emergency maintenance"},
        )
        self.assertEqual(toggled.status_code, 200)
        self.assertTrue(toggled.json()["kill_switch_engaged"])
        self.assertEqual(toggled.json()["reason"], "Emergency maintenance")

        released = authed_client.post("/api/v1/safety/kill-switch", json={"engaged": False})
        self.assertEqual(released.status_code, 200)
        self.assertFalse(released.json()["kill_switch_engaged"])

    def test_autonomous_org_statuses_and_auto_merge_flag(self):
        self.assertEqual(TaskStatus.MERGED_DEPLOYING.value, "merged_deploying")
        self.assertEqual(TaskStatus.HEALED_VERIFIED.value, "healed_verified")
        self.assertEqual(TaskStatus.AUTO_ROLLED_BACK.value, "auto_rolled_back")

        updated = self.db.update_task_status(self.task.id, TaskStatus.MERGED_DEPLOYING)
        self.assertEqual(updated.status, TaskStatus.MERGED_DEPLOYING)
        updated = self.db.update_task_status(self.task.id, TaskStatus.HEALED_VERIFIED)
        self.assertEqual(updated.status, TaskStatus.HEALED_VERIFIED)
        updated = self.db.update_task_status(self.task.id, TaskStatus.AUTO_ROLLED_BACK)
        self.assertEqual(updated.status, TaskStatus.AUTO_ROLLED_BACK)

        enabled_settings = get_settings().model_copy(
            update={"api_auth_token": "safety-key", "autonomous_auto_merge": True}
        )
        app.dependency_overrides[get_settings] = lambda: enabled_settings
        authed_client = TestClient(app, headers={"X-API-Key": "safety-key"})
        st = authed_client.get("/api/v1/safety/status")
        self.assertEqual(st.status_code, 200)
        self.assertTrue(st.json()["autonomous_auto_merge"])


if __name__ == "__main__":
    unittest.main()
