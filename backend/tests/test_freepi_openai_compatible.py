"""Unit tests for OpenAI-compatible FreePI (`deepseek-v4.1-flash`) provider integration."""

from datetime import datetime, timezone
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app.config import get_settings
from app.domain.task import TaskRecord, TaskStatus
from app.infrastructure.ai.openrouter_engine import (
    OpenRouterEngine,
    call_openai_compatible_chat,
    normalize_chat_completions_url,
)
from app.infrastructure.security.sanitizer import DataSanitizer
from app.use_cases.patch_generator import PatchGeneratorUseCase

DUMMY_FREEPI_KEY = "ak_TESTKEY00000000000000000000"


class TestFreePIOpenAICompatible(unittest.IsolatedAsyncioTestCase):
    def test_normalize_chat_completions_url(self):
        self.assertEqual(
            normalize_chat_completions_url("https://inference.freepi.ai/v1"),
            "https://inference.freepi.ai/v1/chat/completions",
        )
        self.assertEqual(
            normalize_chat_completions_url("https://inference.freepi.ai/v1/"),
            "https://inference.freepi.ai/v1/chat/completions",
        )
        self.assertEqual(
            normalize_chat_completions_url("https://inference.freepi.ai/v1/chat/completions"),
            "https://inference.freepi.ai/v1/chat/completions",
        )

    def test_sanitizer_redacts_ak_prefix_api_key(self):
        cleaned = DataSanitizer.sanitize_text(f"Header key is {DUMMY_FREEPI_KEY} in logs")
        self.assertNotIn(DUMMY_FREEPI_KEY, cleaned)
        self.assertIn("[REDACTED_FREEPI_KEY]", cleaned)

    @patch("app.infrastructure.ai.openrouter_engine.httpx.AsyncClient")
    async def test_call_openai_compatible_chat_posts_expected_payload(self, mock_client_cls):
        mock_resp = MagicMock(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": "Hello from DeepSeek!"}}]},
        )
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_resp
        mock_client_cls.return_value.__aenter__.return_value = mock_client

        reply = await call_openai_compatible_chat(
            api_key=DUMMY_FREEPI_KEY,
            base_url="https://inference.freepi.ai/v1",
            model="deepseek-v4.1-flash",
            system_instruction="You are helpful.",
            user_prompt="Say hello",
        )
        self.assertEqual(reply, "Hello from DeepSeek!")
        call_args = mock_client.post.call_args
        self.assertEqual(call_args.args[0], "https://inference.freepi.ai/v1/chat/completions")
        self.assertEqual(call_args.kwargs["headers"]["Authorization"], f"Bearer {DUMMY_FREEPI_KEY}")
        self.assertEqual(call_args.kwargs["json"]["model"], "deepseek-v4.1-flash")

    async def test_patch_generator_routes_deepseek_model_to_freepi_endpoint(self):
        now = datetime.now(timezone.utc)
        task = TaskRecord(
            id="task-freepi-1",
            title="Update greeting",
            description="Change hello string",
            source="manual",
            status=TaskStatus.APPROVED,
            repo_full_name="owner/repo",
            created_at=now,
            updated_at=now,
        )
        db = MagicMock()
        db.get_task.return_value = task
        db.get_plan.return_value = None
        db.get_logs_by_task.return_value = []
        db.update_task_status.return_value = task

        mock_gh = MagicMock()
        mock_gh.repo_full_name = "owner/repo"
        mock_gh.read_full_file = lambda p, _m=mock_gh: _m.read_file(p)
        mock_gh.read_file.return_value = "const msg = 'hi';\n"

        captured: dict[str, str] = {}

        async def fake_run_exploration(self_engine, t, **kwargs):
            captured["api_url"] = self_engine.api_url
            captured["model_name"] = self_engine.model_name
            from app.domain.patch import PatchAction, PatchSet

            return PatchSet(
                task_id=t.id,
                summary="Updated greeting via DeepSeek",
                actions=[
                    PatchAction(
                        file_path="src/app.ts",
                        search_block="const msg = 'hi';",
                        replace_block="const msg = 'hello';",
                        explanation="Greet properly",
                    )
                ],
                confidence_score=95.0,
            )

        settings = get_settings().model_copy(
            update={
                "openai_compatible_api_key": DUMMY_FREEPI_KEY,
                "openai_compatible_base_url": "https://inference.freepi.ai/v1",
                "openai_compatible_model": "deepseek-v4.1-flash",
                "autonomous_mode": False,
            }
        )

        uc = PatchGeneratorUseCase(github_factory=MagicMock(return_value=mock_gh))
        with patch.object(OpenRouterEngine, "run_exploration", new=fake_run_exploration):
            _, patch_set = await uc.execute(
                task_id=task.id,
                db=db,
                settings=settings,
                model_name="deepseek-v4.1-flash",
            )

        self.assertEqual(captured["api_url"], "https://inference.freepi.ai/v1/chat/completions")
        self.assertEqual(captured["model_name"], "deepseek-v4.1-flash")
        self.assertEqual(patch_set.summary, "Updated greeting via DeepSeek")

    def test_extract_patch_set_handles_invalid_escapes_trailing_commas_and_nested_backticks(self) -> None:
        from app.infrastructure.ai.engine_common import extract_patch_set_from_text

        raw_response = r'''Here is the patch:
```json
{
  "summary": "Fix regex and markdown docstring",
  "actions": [
    {
      "file_path": "backend/app/helper.py",
      "search_block": "pattern = re.compile(r\"\\s+\")",
      "replace_block": "pattern = re.compile(r\"\s+\d+\")\n# Example: ```python\n# pass\n# ```",
      "explanation": "Match digits after whitespace",
    },
  ]
}
```'''
        patch_set = extract_patch_set_from_text(raw_response, "task-123")
        self.assertEqual(patch_set.summary, "Fix regex and markdown docstring")
        self.assertEqual(len(patch_set.actions), 1)
        self.assertEqual(patch_set.actions[0].file_path, "backend/app/helper.py")

    def test_openrouter_extract_message_content_falls_back_to_reasoning(self) -> None:
        from app.infrastructure.ai.openrouter_engine import OpenRouterEngine

        msg = {
            "content": "",
            "reasoning_content": '{"summary": "ok", "actions": [{"file_path": "a.py", "search_block": "x", "replace_block": "y", "explanation": "z"}]}',
        }
        extracted = OpenRouterEngine._extract_message_content(msg)
        self.assertIn('"actions"', extracted)

    def test_qa_reviewer_rejects_placeholder_fallback_patch(self) -> None:
        from app.domain.patch import PatchAction, PatchSet
        from app.infrastructure.ai.qa_reviewer import review_patch_against_plan

        ps = PatchSet(
            task_id="task-fb-1",
            summary="[Fallback Mode — AI Patch Gagal: ValueError] Patch terarah",
            actions=[
                PatchAction(
                    file_path="backend/app/infrastructure/database/supabase_client.py",
                    search_block='from __future__ import annotations\n\n"""',
                    replace_block='from __future__ import annotations\n\n"""\n# Applied Standard Recommended Fix for: Test',
                    explanation="Fallback stub",
                )
            ],
        )
        report = review_patch_against_plan(ps, language="id", is_fallback=True)
        self.assertFalse(report.passed)
        self.assertEqual(report.verdict, "changes_requested")
        self.assertEqual(report.qa_score, 0.0)


if __name__ == "__main__":
    unittest.main()
