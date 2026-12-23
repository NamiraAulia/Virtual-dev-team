from __future__ import annotations

import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from tests._auth_helper import auth_headers

from app.config import Settings, get_settings
from app.domain.patch import PatchRecord
from app.domain.task import TaskCreate, TaskRecord, TaskStatus
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.github.adapter import GitHubAdapter
from app.main import app
from app.presentation.api_v1.tasks import get_db
from app.use_cases.plan_generator import PlanGeneratorUseCase


class TestPipelineReliabilityGuards(unittest.IsolatedAsyncioTestCase):
    """Tests for Options 3, 4, and 5: search_code tree fallback, pre-run revalidation, and PR QA lock."""

    def test_search_code_falls_back_to_git_tree_when_github_search_returns_empty(self) -> None:
        adapter = GitHubAdapter(token="dummy", repo_full_name="NamiraAulia/Virtual-dev-team")
        adapter._offline_mode = False
        adapter._repo = MagicMock()
        adapter._github = MagicMock()
        # Simulate GitHub Search API returning 0 results (unindexed repo / rate limit)
        adapter._github.search_code.return_value = iter([])

        blob1 = MagicMock()
        blob1.type = "blob"
        blob1.path = "backend/app/domain/__init__.py"
        blob1.size = 320

        blob2 = MagicMock()
        blob2.type = "blob"
        blob2.path = "backend/app/domain/plan.py"
        blob2.size = 540

        tree = MagicMock()
        tree.tree = [blob1, blob2]
        adapter._repo.default_branch = "main"
        adapter._repo.get_branch.return_value = MagicMock(commit=MagicMock(sha="abc123"))
        adapter._repo.get_git_tree.return_value = tree

        adapter._file_cache["backend/app/domain/__init__.py"] = {
            "path": "backend/app/domain/__init__.py",
            "content": "from app.domain.plan import StandardPlan, PlanOption\n",
            "size": 53,
            "encoding": "utf-8",
        }
        adapter._file_cache["backend/app/domain/plan.py"] = {
            "path": "backend/app/domain/plan.py",
            "content": "class StandardPlan:\n    pass\n",
            "size": 29,
            "encoding": "utf-8",
        }

        results = adapter.search_code("StandardPlan")
        matched_paths = [r.get("path") for r in results if isinstance(r, dict)]
        self.assertIn("backend/app/domain/__init__.py", matched_paths)
        self.assertIn("backend/app/domain/plan.py", matched_paths)

    async def test_stale_false_positive_syntax_error_task_auto_closes_before_llm(self) -> None:
        from unittest.mock import patch

        with (
            patch.object(SupabaseClient, "_persist_to_file", return_value=None),
            patch.object(SupabaseClient, "_load_from_file", return_value=None),
        ):
            SupabaseClient._offline_mode = True
            SupabaseClient._mem_tasks = {}
            SupabaseClient._mem_logs = {}
            db = SupabaseClient(url="http://mock", key="mock-service-role")

            stale_task = db.create_task(
                TaskCreate(
                    title="SyntaxError in Gemini AI Engine",
                    description=(
                        "Python AST SyntaxError in gemini_engine.py at line 200 due to an expected indented block.\n\n"
                        "**File:** `backend/app/infrastructure/ai/gemini_engine.py:200`\n"
                        "**Severity:** critical"
                    ),
                    repo_full_name="NamiraAulia/Virtual-dev-team",
                    source="scanner",
                    fingerprint="backend/app/infrastructure/ai/gemini_engine.py:syntax_error",
                )
            )

            valid_full_py = "def run_engine(x: int) -> int:\n    return x + 1\n"
            fake_gh = MagicMock()
            fake_gh.read_full_file.return_value = {"content": valid_full_py}

            uc = PlanGeneratorUseCase(github_factory=lambda **kw: fake_gh)
            settings = Settings(
                google_generative_ai_api_key="mock",
                github_personal_access_token="ghp_dummy_offline",
                supabase_url="http://mock",
                supabase_service_role_key="mock-service-role",
                sandbox_workspace_dir=None,
            )

            closed_task, noop_plan = await uc.execute(
                task_id=stale_task.id,
                db=db,
                settings=settings,
                language="id",
            )
            self.assertEqual(closed_task.status, TaskStatus.REJECTED)
            self.assertIn("syntax_error", closed_task.summary or "")
            self.assertEqual(noop_plan.model_used, "static-revalidator-0-token")
            logs = db.get_logs_by_task(stale_task.id)
            self.assertTrue(any(entry.tool_name == "issue_revalidation" for entry in logs))

    def test_approve_endpoint_blocks_pr_when_qa_failed_or_needs_review(self) -> None:
        mock_db = MagicMock(spec=SupabaseClient)
        app.dependency_overrides[get_db] = lambda: mock_db
        rw_settings = get_settings().model_copy(
            update={"read_only_mode": False, "github_personal_access_token": "ghp_dummy_offline"}
        )
        app.dependency_overrides[get_settings] = lambda: rw_settings
        client = TestClient(app, headers=auth_headers())
        now = datetime.now(timezone.utc)

        try:
            # Case 1: Task is in needs_review
            needs_review_task = TaskRecord(
                id="task-qa-lock-1",
                title="Refactor plan.py",
                description="desc",
                repo_full_name="NamiraAulia/Virtual-dev-team",
                status=TaskStatus.NEEDS_REVIEW,
                created_at=now,
                updated_at=now,
            )
            mock_db.get_task.return_value = needs_review_task
            mock_db.get_patches_by_task.return_value = [
                PatchRecord(
                    id="p-nr-1",
                    task_id="task-qa-lock-1",
                    file_path="backend/app/domain/plan.py",
                    search_block="a = 1",
                    replace_block="a = 2",
                    explanation="fix",
                    status="pending",
                    created_at=now,
                )
            ]
            res1 = client.post("/api/v1/tasks/task-qa-lock-1/approve")
            self.assertEqual(res1.status_code, 400)
            self.assertIn("needs_review", res1.json()["detail"])

            # Case 2: Task status is patch_ready (legacy row) but QA verdict is changes_requested
            qa_failed_task = TaskRecord(
                id="task-qa-lock-2",
                title="Refactor plan.py",
                description="desc",
                repo_full_name="NamiraAulia/Virtual-dev-team",
                status=TaskStatus.PATCH_READY,
                verification_breakdown={
                    "passed": False,
                    "confidence_score": 40.0,
                    "qa_review": {
                        "passed": False,
                        "verdict": "changes_requested",
                        "qa_score": 0.0,
                        "findings": ["Targeted issue still present"],
                    },
                },
                created_at=now,
                updated_at=now,
            )
            mock_db.get_task.return_value = qa_failed_task
            res2 = client.post("/api/v1/tasks/task-qa-lock-2/approve")
            self.assertEqual(res2.status_code, 400)
            self.assertIn("QA Gatekeeper", res2.json()["detail"])

            # Case 3: Placeholder `# Applied ... for: ...` patch is blocked even if status=patch_ready
            placeholder_task = TaskRecord(
                id="task-qa-lock-3",
                title="Refactor plan.py",
                description="desc",
                repo_full_name="NamiraAulia/Virtual-dev-team",
                status=TaskStatus.PATCH_READY,
                created_at=now,
                updated_at=now,
            )
            mock_db.get_task.return_value = placeholder_task
            mock_db.get_patches_by_task.return_value = [
                PatchRecord(
                    id="p-ph-1",
                    task_id="task-qa-lock-3",
                    file_path="backend/app/domain/plan.py",
                    search_block="from __future__ import annotations",
                    replace_block="from __future__ import annotations\n# Applied Standard Fix for: Refactor plan.py",
                    explanation="placeholder",
                    status="pending",
                    created_at=now,
                )
            ]
            res3 = client.post("/api/v1/tasks/task-qa-lock-3/approve")
            self.assertEqual(res3.status_code, 400)
            self.assertIn("placeholder", res3.json()["detail"])
        finally:
            app.dependency_overrides.clear()

    def test_decide_endpoint_returns_json_error_with_cors_on_patch_failure(self) -> None:
        from app.presentation.api_v1 import tasks as tasks_api
        from app.use_cases.patch_generator import ExplorationExecutionError

        mock_db = MagicMock(spec=SupabaseClient)
        app.dependency_overrides[get_db] = lambda: mock_db
        now = datetime.now(timezone.utc)
        plan_ready_task = TaskRecord(
            id="task-decide-err-1",
            title="[HEALTH] Refactor ast_verifier.py",
            description="desc",
            repo_full_name="NamiraAulia/Virtual-dev-team",
            status=TaskStatus.PLAN_READY,
            created_at=now,
            updated_at=now,
        )
        mock_db.get_task.return_value = plan_ready_task
        mock_db.get_plan.return_value = None
        mock_db.update_task_status.return_value = plan_ready_task.model_copy(update={"status": TaskStatus.APPROVED})

        client = TestClient(app, headers={**auth_headers(), "Origin": "http://localhost:5173"})
        try:
            with patch.object(
                tasks_api.patch_generator_use_case,
                "execute",
                side_effect=ExplorationExecutionError("AI timeout after 180s"),
            ):
                res = client.post(
                    "/api/v1/tasks/task-decide-err-1/decide",
                    json={"decision": "approve", "selected_option": "B", "auto_generate_patch": True},
                )
            self.assertEqual(res.status_code, 500)
            self.assertIn("AI timeout after 180s", res.json()["detail"])
            self.assertEqual(res.headers.get("access-control-allow-origin"), "http://localhost:5173")
        finally:
            app.dependency_overrides.clear()

    def test_patch_set_output_schema_has_no_additional_properties(self):
        from google.genai._transformers import t_schema
        from app.domain.patch import PatchSetOutput

        schema = t_schema(None, PatchSetOutput)
        self.assertNotIn("additional_properties=True", str(schema))
        self.assertEqual(set(schema.properties.keys()), {"task_id", "actions", "summary"})

    def test_resolve_targeted_test_command_matches_patched_module(self):
        from app.domain.patch import PatchAction, PatchSet
        from app.use_cases.patch_generator import _resolve_targeted_test_command

        patch_set = PatchSet(
            task_id="t-target-1",
            actions=[
                PatchAction(
                    file_path="backend/app/infrastructure/ai/sandbox_runner.py",
                    search_block="a",
                    replace_block="b",
                    explanation="test",
                )
            ],
            summary="test",
        )
        repo_root = Path(__file__).resolve().parents[2]
        cmd = _resolve_targeted_test_command(patch_set, str(repo_root), None)
        self.assertIsNotNone(cmd)
        self.assertIn("tests/test_sandbox_runner.py", cmd)

    async def test_sandbox_timeout_does_not_trigger_ai_self_repair(self):
        from app.config import Settings
        from app.domain.patch import PatchAction, PatchSet
        from app.infrastructure.ai.qa_reviewer import QAReviewReport
        from app.infrastructure.ai.sandbox_runner import SandboxTestResult
        from app.use_cases.patch_generator import PatchGeneratorUseCase

        now = datetime.now(timezone.utc)
        task = TaskRecord(
            id="t-sb-timeout",
            title="[HEALTH] Fix something",
            description="desc",
            repo_full_name="NamiraAulia/Virtual-dev-team",
            status=TaskStatus.APPROVED,
            created_at=now,
            updated_at=now,
        )
        mock_db = MagicMock(spec=SupabaseClient)
        mock_db.get_task.return_value = task
        mock_db.get_plan.return_value = None
        mock_db.get_project_by_repo.return_value = None
        mock_db.update_task_status.return_value = task.model_copy(update={"status": TaskStatus.NEEDS_REVIEW})

        patch_set = PatchSet(
            task_id="t-sb-timeout",
            actions=[
                PatchAction(
                    file_path="backend/app/domain/plan.py",
                    search_block="a",
                    replace_block="b",
                    explanation="update",
                )
            ],
            summary="summary",
            confidence_score=95.0,
            verification_details={"ast_passed": True},
        )
        mock_engine = MagicMock()
        mock_engine.model_name = "gemini-flash-latest"
        mock_engine.run_exploration = AsyncMock(return_value=patch_set)

        timeout_runner = MagicMock(
            return_value=SandboxTestResult(
                passed=False,
                stage="timeout",
                exit_code=-1,
                error_summary="Sandbox test timed out after 30s.",
            )
        )
        uc = PatchGeneratorUseCase(
            engine_factory=lambda **kwargs: mock_engine,
            github_factory=lambda **kwargs: MagicMock(),
            sandbox_runner=timeout_runner,
            max_sandbox_repairs=2,
        )
        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_key="test-key",
            github_token="test-gh",
            google_generative_ai_api_key="AIza-test",
        )
        with patch(
            "app.use_cases.patch_generator.apply_qa_gatekeeper",
            return_value=QAReviewReport(
                passed=True,
                verdict="approved",
                qa_score=100.0,
                plan_alignment_passed=True,
                security_passed=True,
                hygiene_passed=True,
                findings=[],
                suggested_tests=[],
            ),
        ):
            await uc.execute("t-sb-timeout", mock_db, settings)
        self.assertEqual(mock_engine.run_exploration.await_count, 1)

    def test_decide_endpoint_async_patch_returns_immediately(self):
        from app.presentation.api_v1 import tasks as tasks_api

        mock_db = MagicMock(spec=SupabaseClient)
        app.dependency_overrides[get_db] = lambda: mock_db
        now = datetime.now(timezone.utc)
        plan_ready_task = TaskRecord(
            id="task-decide-async-1",
            title="[HEALTH] Refactor ast_verifier.py",
            description="desc",
            repo_full_name="NamiraAulia/Virtual-dev-team",
            status=TaskStatus.PLAN_READY,
            created_at=now,
            updated_at=now,
        )
        approved_task = plan_ready_task.model_copy(update={"status": TaskStatus.APPROVED})
        mock_db.get_task.return_value = plan_ready_task
        mock_db.get_plan.return_value = None
        mock_db.update_task_status.return_value = approved_task

        client = TestClient(app, headers={**auth_headers(), "Origin": "http://localhost:5173"})
        try:
            with patch.object(
                tasks_api.patch_generator_use_case,
                "execute",
                new=AsyncMock(return_value=(approved_task, MagicMock())),
            ) as mock_exec:
                res = client.post(
                    "/api/v1/tasks/task-decide-async-1/decide",
                    json={
                        "decision": "approve",
                        "selected_option": "B",
                        "auto_generate_patch": True,
                        "async_patch": True,
                    },
                )
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json()["status"], "approved")
                self.assertEqual(mock_exec.await_count, 1)
        finally:
            app.dependency_overrides.clear()

    def test_run_endpoint_async_patch_returns_immediately(self):
        from app.presentation.api_v1 import tasks as tasks_api

        mock_db = MagicMock(spec=SupabaseClient)
        app.dependency_overrides[get_db] = lambda: mock_db
        now = datetime.now(timezone.utc)
        approved_task = TaskRecord(
            id="task-run-async-1",
            title="[HEALTH] Refactor ast_verifier.py",
            description="desc",
            repo_full_name="NamiraAulia/Virtual-dev-team",
            status=TaskStatus.APPROVED,
            created_at=now,
            updated_at=now,
        )
        mock_db.get_task.return_value = approved_task

        client = TestClient(app, headers={**auth_headers(), "Origin": "http://localhost:5173"})
        try:
            with patch.object(
                tasks_api.patch_generator_use_case,
                "execute",
                new=AsyncMock(return_value=(approved_task, MagicMock())),
            ) as mock_exec:
                res = client.post(
                    "/api/v1/tasks/task-run-async-1/run?async_patch=true",
                )
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json()["status"], "approved")
                self.assertEqual(mock_exec.await_count, 1)
        finally:
            app.dependency_overrides.clear()

    def test_reset_preserves_plan_ready_when_plan_exists(self):
        mock_db = MagicMock(spec=SupabaseClient)
        app.dependency_overrides[get_db] = lambda: mock_db
        now = datetime.now(timezone.utc)
        exploring_task = TaskRecord(
            id="task-reset-plan-1",
            title="Test",
            description="desc",
            repo_full_name="NamiraAulia/Virtual-dev-team",
            status=TaskStatus.EXPLORING,
            created_at=now,
            updated_at=now,
        )
        plan_ready_task = exploring_task.model_copy(update={"status": TaskStatus.PLAN_READY})
        mock_db.get_task.return_value = exploring_task
        mock_db.get_plan.return_value = MagicMock()
        mock_db.update_task_status.return_value = plan_ready_task

        client = TestClient(app, headers={**auth_headers(), "Origin": "http://localhost:5173"})
        try:
            res = client.post("/api/v1/tasks/task-reset-plan-1/reset")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["status"], "plan_ready")
            mock_db.update_task_status.assert_called_once_with(
                "task-reset-plan-1", TaskStatus.PLAN_READY, clear_patch_fields=True
            )
        finally:
            app.dependency_overrides.clear()

    def test_reset_to_pending_when_preserve_plan_false(self):
        mock_db = MagicMock(spec=SupabaseClient)
        app.dependency_overrides[get_db] = lambda: mock_db
        now = datetime.now(timezone.utc)
        exploring_task = TaskRecord(
            id="task-reset-plan-2",
            title="Test",
            description="desc",
            repo_full_name="NamiraAulia/Virtual-dev-team",
            status=TaskStatus.EXPLORING,
            created_at=now,
            updated_at=now,
        )
        pending_task = exploring_task.model_copy(update={"status": TaskStatus.PENDING})
        mock_db.get_task.return_value = exploring_task
        mock_db.update_task_status.return_value = pending_task

        client = TestClient(app, headers={**auth_headers(), "Origin": "http://localhost:5173"})
        try:
            res = client.post("/api/v1/tasks/task-reset-plan-2/reset?preserve_plan=false")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["status"], "pending")
            mock_db.update_task_status.assert_called_once_with(
                "task-reset-plan-2", TaskStatus.PENDING, clear_patch_fields=True
            )
        finally:
            app.dependency_overrides.clear()

    def test_async_patch_failure_reverts_status_and_logs_error(self):
        import asyncio
        from app.config import Settings
        from app.presentation.api_v1 import tasks as tasks_api

        mock_db = MagicMock(spec=SupabaseClient)
        mock_db.get_patches_by_task.return_value = []
        mock_db.get_plan.return_value = MagicMock()

        async def _run():
            with patch.object(
                tasks_api.patch_generator_use_case,
                "execute",
                new=AsyncMock(side_effect=RuntimeError("LLM quota hit")),
            ):
                await tasks_api._run_async_patch_generation(
                    task_id="task-bg-fail-1",
                    db=mock_db,
                    settings=Settings(),
                    language="id",
                    model_name=None,
                )

        asyncio.run(_run())
        mock_db.update_task_status.assert_called_once_with("task-bg-fail-1", TaskStatus.PLAN_READY)
        mock_db.append_log.assert_called_once()
        log_arg = mock_db.append_log.call_args[0][0]
        self.assertEqual(log_arg.tool_name, "patch_generation_failed")
        self.assertIn("LLM quota hit", log_arg.tool_output)

    def test_verify_endpoint_reuses_stored_patches_with_zero_llm_calls(self):
        from app.domain.patch import PatchRecord
        from app.infrastructure.ai.qa_reviewer import QAReviewReport
        from app.presentation.api_v1 import tasks as tasks_api

        mock_db = MagicMock(spec=SupabaseClient)
        app.dependency_overrides[get_db] = lambda: mock_db
        now = datetime.now(timezone.utc)
        needs_review_task = TaskRecord(
            id="task-verify-1",
            title="[HEALTH] Refactor ast_verifier.py",
            description="desc",
            repo_full_name="NamiraAulia/Virtual-dev-team",
            status=TaskStatus.NEEDS_REVIEW,
            summary="Refactored helper cleanly",
            created_at=now,
            updated_at=now,
        )
        patch_ready_task = needs_review_task.model_copy(update={"status": TaskStatus.PATCH_READY, "confidence_score": 95.0})
        stored_patch = PatchRecord(
            id="patch-1",
            task_id="task-verify-1",
            file_path="backend/app/infrastructure/ai/ast_verifier.py",
            search_block="def old_fn():\n    pass",
            replace_block="def new_fn():\n    return True",
            explanation="Clean refactor",
            status="pending",
            created_at=now,
        )
        mock_db.get_task.return_value = needs_review_task
        mock_db.get_patches_by_task.return_value = [stored_patch]
        mock_db.get_plan.return_value = None
        mock_db.update_task_status.return_value = patch_ready_task

        client = TestClient(app, headers={**auth_headers(), "Origin": "http://localhost:5173"})
        try:
            with (
                patch("app.use_cases.patch_generator.verify_patch_set_locally", return_value=(True, None)) as mock_ast,
                patch(
                    "app.use_cases.patch_generator.apply_qa_gatekeeper",
                    return_value=QAReviewReport(
                        passed=True,
                        verdict="approved",
                        qa_score=100.0,
                        plan_alignment_passed=True,
                        security_passed=True,
                        hygiene_passed=True,
                        findings=[],
                        suggested_tests=[],
                    ),
                ) as mock_qa,
                patch("app.use_cases.patch_generator.apply_risk_policy_gate"),
                patch("app.use_cases.patch_generator.apply_safety_guard"),
                patch("app.use_cases.patch_generator.notify_patch_ready", new=AsyncMock()),
                patch.object(tasks_api.patch_generator_use_case, "_github_factory", return_value=MagicMock()),
                patch.object(tasks_api.patch_generator_use_case, "_sandbox_runner", None),
            ):
                res = client.post("/api/v1/tasks/task-verify-1/verify?language=id")
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json()["status"], "patch_ready")
                mock_ast.assert_called_once()
                mock_qa.assert_called_once()
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
