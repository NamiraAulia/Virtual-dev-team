import asyncio
import unittest
from unittest.mock import MagicMock, patch
from app.infrastructure.github.adapter import GitHubAdapter
from app.infrastructure.queue.task_queue import TaskQueueWorker, PRIORITY_HIGH, PRIORITY_LOW, PRIORITY_NORMAL
from app.infrastructure.ai.gemini_engine import TokenMetrics


class TestPhase1Improvements(unittest.IsolatedAsyncioTestCase):
    @patch("app.infrastructure.github.adapter.Github")
    def test_github_adapter_line_range_reading(self, mock_github_cls):
        adapter = GitHubAdapter(token="mock-token", repo_full_name="test/repo")
        adapter._file_cache["sample.py"] = {
            "path": "sample.py",
            "content": "line 1\nline 2\nline 3\nline 4\nline 5\n",
            "size": 35,
            "encoding": "utf-8",
        }

        # Read specific range: lines 2 to 4
        res = adapter.read_file("sample.py", start_line=2, end_line=4)
        self.assertEqual(res["start_line"], 2)
        self.assertEqual(res["end_line"], 4)
        self.assertEqual(res["content"], "line 2\nline 3\nline 4\n")
        self.assertEqual(res["total_lines"], 5)

    @patch("app.infrastructure.github.adapter.Github")
    def test_github_adapter_large_file_guardrail(self, mock_github_cls):
        adapter = GitHubAdapter(token="mock-token", repo_full_name="test/repo")
        # Create 400 lines
        lines = [f"print({i})\n" for i in range(400)]
        adapter._file_cache["large.py"] = {
            "path": "large.py",
            "content": "".join(lines),
            "size": 4000,
            "encoding": "utf-8",
        }

        # Reading without start/end lines on large file should paginate first 200 lines to save tokens
        res = adapter.read_file("large.py")
        self.assertTrue(res.get("truncated"))
        self.assertEqual(res["start_line"], 1)
        self.assertEqual(res["end_line"], 200)
        self.assertEqual(res["total_lines"], 400)
        self.assertIn("to conserve tokens", res["notice"])

    async def test_priority_queue_ordering(self):
        queue = TaskQueueWorker(throttle_delay=0.0)
        processed = []

        async def dummy_processor(task_id: str):
            processed.append(task_id)

        queue.set_processor(dummy_processor)

        # Enqueue low priority first, then high priority
        await queue.enqueue("task-low", priority=PRIORITY_LOW)
        await queue.enqueue("task-high", priority=PRIORITY_HIGH)
        await queue.enqueue("task-normal", priority=PRIORITY_NORMAL)

        # Allow worker loop to process all 3 items
        await asyncio.sleep(0.05)
        await queue.stop()

        # High priority (1) must be processed before normal (2) and low (3)
        self.assertEqual(processed[0], "task-high")
        self.assertEqual(processed[1], "task-normal")
        self.assertEqual(processed[2], "task-low")

    def test_token_metrics_recording(self):
        metrics = TokenMetrics()
        mock_resp = MagicMock()
        mock_resp.usage_metadata.prompt_token_count = 150
        mock_resp.usage_metadata.candidates_token_count = 50
        mock_resp.usage_metadata.total_token_count = 200

        metrics.record_call(mock_resp, "gemini-flash-latest")

        self.assertEqual(metrics.api_calls, 1)
        self.assertEqual(metrics.prompt_tokens, 150)
        self.assertEqual(metrics.candidates_tokens, 50)
        self.assertEqual(metrics.total_tokens, 200)


if __name__ == "__main__":
    unittest.main()
