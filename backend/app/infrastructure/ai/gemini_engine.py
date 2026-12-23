from __future__ import annotations

from typing import Optional

"""
Gemini AI Engine.

Autonomous agentic loop powered by Google Gemini 2.0 Flash (temperature: 0).
Uses function-calling with GitHubAdapter tools (list_directory, read_file, search_code)
to explore a repository and generate structured PatchSets conforming to PatchProposal schema.
Includes local verification (search_block exact match) and self-repair retry loop.
Enforces a 5-round exploration guardrail and 2-attempt self-repair limit.
"""

import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

# pyrefly: ignore [missing-import]
from google import genai
# pyrefly: ignore [missing-import]
from google.genai import types

from app.domain.patch import PatchAction, PatchProposal, PatchSet, PatchSetOutput
from app.domain.task import TaskRecord
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.engine_common import (
    execute_github_tool,
    extract_patch_set_from_text,
    format_missing_planned_files_notice,
    verify_patch_set_locally,
)
from app.infrastructure.ai.ast_verifier import verify_patch_set
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.events.event_bus import task_event_bus
from app.infrastructure.github.adapter import GitHubAdapter

logger = logging.getLogger(__name__)


class TokenMetrics:
    """Tracks token consumption and API call count per task for cost and rate limit auditing."""

    def __init__(self) -> None:
        self.api_calls: int = 0
        self.prompt_tokens: int = 0
        self.candidates_tokens: int = 0
        self.total_tokens: int = 0

    def record_call(self, response: Any, model: str) -> None:
        self.api_calls += 1
        usage = getattr(response, "usage_metadata", None)
        if usage:
            p = getattr(usage, "prompt_token_count", 0) or 0
            c = getattr(usage, "candidates_token_count", 0) or 0
            t = getattr(usage, "total_token_count", 0) or (p + c)
            self.prompt_tokens += p
            self.candidates_tokens += c
            self.total_tokens += t
            logger.info(
                "Gemini Usage (Call #%d, Model: %s): prompt=%d, candidates=%d, total=%d | Cumulative: %d tokens across %d calls",
                self.api_calls,
                model,
                p,
                c,
                t,
                self.total_tokens,
                self.api_calls,
            )
        else:
            logger.info("Gemini Usage (Call #%d, Model: %s): usage_metadata not provided", self.api_calls, model)


SYSTEM_INSTRUCTION = """You are an elite Autonomous Software Maintenance AI Engineer.
Your mission is to investigate an issue or task in a GitHub repository, identify the root cause, and propose a precise search-and-replace patch.

You have access to 3 tools to explore the codebase:
1. list_directory(path: str): List files and folders at a directory path (use "" for root).
2. read_file(file_path: str, start_line: int | None = None, end_line: int | None = None): Read the content of a text file. Use start_line and end_line whenever possible to conserve tokens and read only relevant sections.
3. search_code(query: str): Search for code occurrences or symbols across the repository.

Operational Guidelines (Ponytail + Observation + Compact + API Accuracy):
- Observation-First: Inspect real file contents and specific line ranges with tools before editing; never guess file paths, symbols, or missing tests without verifying.
- Ponytail (YAGNI / Minimalist): Choose the simplest fix that solves the root cause. Keep total changed lines small (ideally <= 80 lines, <= 3 files) — avoid over-engineering, speculative helpers, or rewriting unrelated code.
- Compact Context: Read only the line ranges needed, and stop calling tools once you have enough context to produce the exact fix.
- Library & API Accuracy: Verify exact framework/library signatures from existing imports and usage in the repository.

Final Response Format:
Your final response MUST be a valid JSON object matching this schema (do NOT include extraneous conversation outside or inside the JSON block):
```json
{
  "summary": "Brief, clear explanation of the root cause and the changes made.",
  "actions": [
    {
      "file_path": "path/to/target/file.py",
      "search_block": "exact lines of code in the target file to be replaced",
      "replace_block": "new replacement lines of code",
      "explanation": "Why this specific change was made."
    }
  ]
}
```

Important Rules for search_block:
- search_block must match the exact indentation, whitespace, and lines currently in the file.
- Keep search_block concise and uniquely identifiable.
"""


class GeminiEngine:
    """
    Autonomous AI agent powered by Gemini 2.0 Flash.

    Configuration:
        - model: gemini-2.0-flash
        - temperature: 0 (deterministic output)
        - max_tool_rounds: 5 (guardrail against infinite loops)
        - max_repair_attempts: 2 (self-repair retry limit on verification failure)
    """

    MODEL_NAME = "gemini-flash-latest"
    FALLBACK_MODELS = [
        "gemini-flash-latest",
        "gemini-flash-lite-latest",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-4-hydrogen",
    ]
    TEMPERATURE = 0.0
    MAX_TOOL_ROUNDS = 3
    MAX_REPAIR_ATTEMPTS = 2

    def __init__(
        self,
        api_key: str,
        github_adapter: GitHubAdapter,
        client: genai.Client | None = None,
        model_name: str | None = None,
    ) -> None:
        self._api_key = api_key
        self._github = github_adapter
        self._client = client or genai.Client(api_key=api_key)
        self.model_name = model_name or self.MODEL_NAME
        self.metrics = TokenMetrics()
        logger.info(
            "GeminiEngine initialized for repo '%s' with model '%s' (temp=%s, max_rounds=%d, max_repairs=%d)",
            github_adapter.repo_full_name,
            self.model_name,
            self.TEMPERATURE,
            self.MAX_TOOL_ROUNDS,
            self.MAX_REPAIR_ATTEMPTS,
        )

    async def _generate_content_with_fallback(
        self,
        contents: list[types.Content],
        config: types.GenerateContentConfig,
    ) -> types.GenerateContentResponse:
        """
        Calls generate_content in a worker thread using the configured model.
        If a rate limit (429), quota exhaustion, or service unavailability occurs,
        automatically tries fallback models and applies non-blocking asyncio.sleep retry.
        Tracks token usage metrics across calls.
        """
        models_to_try = [self.model_name] + [m for m in self.FALLBACK_MODELS if m != self.model_name]
        last_error = None

        for attempt in range(2):
            for model_candidate in models_to_try:
                try:
                    response = await asyncio.to_thread(
                        self._client.models.generate_content,
                        model=model_candidate,
                        contents=contents,
                        config=config,
                    )
                    if model_candidate != self.model_name:
                        logger.info("Successfully completed request using fallback model '%s'", model_candidate)
                        self.model_name = model_candidate
                    if getattr(response, "candidates", None):
                        finish_reason = getattr(response.candidates[0], "finish_reason", None)
                        if finish_reason is not None:
                            fr_str = str(finish_reason)
                            if "MAX_TOKENS" in fr_str.upper():
                                logger.warning("Gemini response truncated (finish_reason=%s) on model '%s'", fr_str, model_candidate)
                            else:
                                logger.debug("Gemini response finish_reason=%s on model '%s'", fr_str, model_candidate)
                    self.metrics.record_call(response, model_candidate)
                    return response
                except Exception as e:
                    err_str = str(e)
                    if any(x in err_str for x in ["429", "RESOURCE_EXHAUSTED", "Quota exceeded", "503", "404", "NOT_FOUND"]):
                        logger.warning(
                            "Model '%s' failed with error (%s). Trying fallback candidate...",
                            model_candidate,
                            err_str[:200],
                        )
                        last_error = e
                        continue
                    raise

            # If all model candidates failed due to 429 rate limit on first attempt, wait briefly and retry
            if attempt == 0 and last_error and any(x in str(last_error) for x in ["429", "RESOURCE_EXHAUSTED", "Quota exceeded"]):
                # Try to extract retry delay from error message, default to 5 seconds
                delay_match = re.search(r"retry in (\d+(?:\.\d+)?)s", str(last_error))
                retry_wait = min(float(delay_match.group(1)), 6.0) if delay_match else 3.0
                logger.info("Gemini RPM limit reached. Auto-waiting %.1fs before retrying...", retry_wait)
                await asyncio.sleep(retry_wait)

        raise last_error or RuntimeError("All model candidates failed.")

    def _get_tools(self) -> list[Any]:
        """
        Define the callable tools for Gemini function-calling.
        """

        def list_directory(path: str = "") -> list[dict]:
            """
            List files and directories at the given path in the repository.
            Args:
                path: Directory path relative to repository root. Use empty string '' for root.
            """
            return self._github.list_directory(path=path)

        def read_file(file_path: str, start_line: Optional[int] = None, end_line: Optional[int] = None) -> dict:
            """
            Read the contents of a file from the repository, optionally specifying line range.
            Args:
                file_path: Relative path to the file within the repository.
                start_line: 1-indexed start line number to begin reading from (optional).
                end_line: 1-indexed end line number to stop reading at (optional).
            """
            return self._github.read_file(file_path=file_path, start_line=start_line, end_line=end_line)

        def search_code(query: str) -> list[dict]:
            """
            Search for code matching a query within the repository.
            Args:
                query: Search query string (e.g. function name, class name, error message).
            """
            return self._github.search_code(query=query)

        return [list_directory, read_file, search_code]

    def _execute_tool(self, name: str, args: dict[str, Any]) -> Any:
        """Execute a tool call against the GitHub adapter with normalized tool names."""
        return execute_github_tool(self._github, name, args)

    def _extract_patch_set(self, response_text: str, task_id: str) -> PatchSet:
        """Extract and parse a structured PatchSet from Gemini's response text."""
        return extract_patch_set_from_text(response_text, task_id)

    def verify_patch_locally(
        self,
        patch_set: PatchSet,
        repair_attempts_used: int = 0,
        plan_affected_files: list[str] | None = None,
    ) -> tuple[bool, str | None]:
        """Verify proposed patch actions against repo files and AST syntax invariants."""
        return verify_patch_set_locally(
            patch_set=patch_set,
            github=self._github,
            repair_attempts_used=repair_attempts_used,
            plan_affected_files=plan_affected_files,
        )


    def _extract_response_text(self, response: types.GenerateContentResponse) -> str:
        """Safely extract plain text from Gemini response, including multi-part and thought parts."""
        parts_text: list[str] = []
        if response.candidates and len(response.candidates) > 0:
            content = response.candidates[0].content
            if content and content.parts:
                for p in content.parts:
                    if getattr(p, "text", None) and p.text and p.text.strip():
                        parts_text.append(p.text.strip())
                    elif getattr(p, "function_call", None):
                        fc = p.function_call
                        if fc and fc.args:
                            parts_text.append(json.dumps(fc.args))
        if parts_text:
            return "\n".join(parts_text).strip()

        try:
            if response.text and response.text.strip():
                return response.text.strip()
        except Exception:
            pass

        return ""

    async def _resolve_and_verify_patch_set(
        self,
        response_text: str,
        task: TaskRecord,
        contents: list[types.Content],
        plan_affected_files: list[str] | None = None,
        system_instruction: str = SYSTEM_INSTRUCTION,
    ) -> PatchSet:
        """
        Extracts PatchSet, verifies locally (search match + AST), and triggers self-repair retries if verification fails.
        """
        current_text = response_text
        repair_attempt = 0

        while True:
            error_message: str | None = None
            candidate_patch_set: PatchSet | None = None

            if not current_text or not current_text.strip():
                error_message = "AI response text was empty or did not contain JSON."
            else:
                try:
                    candidate_patch_set = self._extract_patch_set(current_text, task.id)
                    is_valid, verify_err = self.verify_patch_locally(
                        candidate_patch_set,
                        repair_attempts_used=repair_attempt,
                        plan_affected_files=plan_affected_files,
                    )
                    if not is_valid:
                        error_message = verify_err
                except Exception as parse_err:
                    error_message = f"Invalid PatchSet format: {parse_err}"

            # If valid and verified, return immediately
            if candidate_patch_set is not None and error_message is None:
                logger.info("Task id=%s | PatchSet successfully verified locally.", task.id)
                return candidate_patch_set

            # If validation failed and we still have repair attempts remaining:
            if repair_attempt < self.MAX_REPAIR_ATTEMPTS:
                repair_attempt += 1
                logger.warning(
                    "Task id=%s | Patch verification failed: %s. Initiating self-repair attempt %d/%d.",
                    task.id,
                    error_message,
                    repair_attempt,
                    self.MAX_REPAIR_ATTEMPTS,
                )

                repair_prompt = (
                    f"Your proposed patch failed local verification with the following error:\n"
                    f"{error_message}\n\n"
                    f"Please review the error, inspect the target file if needed, and output a corrected, "
                    f"valid PatchSet JSON conforming strictly to the PatchProposal schema."
                )

                contents.append(
                    types.Content(role="user", parts=[types.Part.from_text(text=repair_prompt)])
                )

                repair_config = types.GenerateContentConfig(
                    temperature=self.TEMPERATURE,
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=PatchSetOutput,
                )

                repair_response = await self._generate_content_with_fallback(
                    contents=contents,
                    config=repair_config,
                )

                if repair_response.candidates and len(repair_response.candidates) > 0 and repair_response.candidates[0].content:
                    contents.append(repair_response.candidates[0].content)

                current_text = self._extract_response_text(repair_response)
            else:
                logger.error(
                    "Task id=%s | Max self-repair attempts (%d) reached. Last error: %s",
                    task.id,
                    self.MAX_REPAIR_ATTEMPTS,
                    error_message,
                )
                if candidate_patch_set is not None:
                    raise ValueError(
                        f"PatchSet failed local verification after {self.MAX_REPAIR_ATTEMPTS} repair attempts: {error_message}"
                    )
                raise ValueError(
                    f"Failed to parse valid PatchSet JSON after {self.MAX_REPAIR_ATTEMPTS} repair attempts: {error_message}"
                )

    async def run_exploration(
        self,
        task: TaskRecord,
        db: SupabaseClient | None = None,
        language: str = "en",
        plan_context: str | None = None,
        plan_affected_files: list[str] | None = None,
        max_tool_rounds: int | None = None,
    ) -> PatchSet:
        """
        Execute the autonomous agentic loop:
        1. Send task description + tools to Gemini 2.0 Flash (temp: 0).
        2. Loop: if Gemini requests tool call -> execute tool -> return output -> repeat.
        3. Enforce 5-round guardrail.
        4. When Gemini finishes, parse and locally verify structured PatchSet (with self-repair retry).
        """
        logger.info(
            "Starting autonomous exploration for task id=%s title='%s' (language=%s)",
            task.id,
            task.title,
            language,
        )

        sys_inst = SYSTEM_INSTRUCTION
        if language == "id":
            sys_inst += (
                "\n\nLanguage Directive:\n"
                "You MUST write the 'summary' and each action's 'explanation' field in professional Bahasa Indonesia. "
                "The JSON schema keys, file paths, search_block, and replace_block must remain exact code and must NOT be translated."
            )
        else:
            sys_inst += (
                "\n\nLanguage Directive:\n"
                "You MUST write the 'summary' and each action's 'explanation' field in clear, professional English, "
                "even if the task title or description is written in another language. "
                "The JSON schema keys, file paths, search_block, and replace_block must remain exact code and must NOT be translated."
            )

        # Pre-fetch relevant files from task text (and approved plan target files) to accelerate exploration
        prefetch_hint = f"{task.title}\n{task.description}"
        if plan_affected_files:
            prefetch_hint += "\n" + "\n".join(plan_affected_files)
        prefetched = await asyncio.to_thread(self._github.prefetch_relevant_files, prefetch_hint) or {}
        missing_planned: list[str] = []
        if plan_affected_files:
            missing_paths = [
                p.strip().lstrip("./")
                for p in plan_affected_files
                if p.strip().lstrip("./") and p.strip().lstrip("./") not in prefetched
            ]
            if missing_paths:
                def _read_planned_file(path: str) -> tuple[str, str | None]:
                    try:
                        full_reader = getattr(self._github, "read_full_file", None)
                        file_res = (
                            full_reader(path)
                            if callable(full_reader)
                            else self._github.read_file(file_path=path)
                        )
                        if isinstance(file_res, dict) and "content" in file_res and not file_res.get("error"):
                            return path, file_res["content"]
                    except Exception:
                        pass
                    return path, None

                planned_results = await asyncio.gather(
                    *(asyncio.to_thread(_read_planned_file, p) for p in missing_paths)
                )
                for p_path, p_content in planned_results:
                    if p_content is not None:
                        prefetched[p_path] = p_content
                    else:
                        missing_planned.append(p_path)
        cleaned_planned = [p.strip().lstrip("./") for p in (plan_affected_files or []) if p and p.strip()]
        missing_planned_set = set(missing_planned)
        existing_planned = [p for p in cleaned_planned if p not in missing_planned_set]
        all_planned_prefetched = bool(existing_planned) and all(p in prefetched for p in existing_planned)
        use_single_turn = max_tool_rounds == 1 or all_planned_prefetched
        config = (
            types.GenerateContentConfig(
                temperature=self.TEMPERATURE,
                system_instruction=sys_inst,
                response_mime_type="application/json",
            )
            if use_single_turn
            else types.GenerateContentConfig(
                temperature=self.TEMPERATURE,
                system_instruction=sys_inst,
                tools=self._get_tools(),
            )
        )
        context_blocks: list[str] = []

        if plan_context:
            context_blocks.append(f"--- [Approved Architectural Plan Specification] ---\n{plan_context}\n--- [End of Approved Plan] ---")
        if missing_planned:
            context_blocks.append(format_missing_planned_files_notice(missing_planned))

        # Ingest project architecture context if available (Phase 1 token optimization)
        proj_ctx = self._github.read_project_context()
        if proj_ctx:
            logger.info("Task id=%s | Ingested project_context.md (%d chars)", task.id, len(proj_ctx))
            context_blocks.append(f"--- [Project Architecture Context (project_context.md)] ---\n{proj_ctx}\n--- [End of Project Context] ---")

        if prefetched and isinstance(prefetched, dict) and len(prefetched) > 0:
            logger.info("Task id=%s | Pre-fetched %d relevant file(s): %s", task.id, len(prefetched), list(prefetched.keys()))
            for p_path, p_content in prefetched.items():
                context_blocks.append(f"--- [Pre-fetched File: {p_path}] ---\n{p_content}\n--- [End of {p_path}] ---")

            log_entry = TaskLogEntry(
                task_id=task.id,
                step_number=1,
                tool_name="prefetch_files",
                tool_input={"files": list(prefetched.keys())},
                tool_output=f"Successfully pre-fetched {len(prefetched)} files: {', '.join(prefetched.keys())}",
                created_at=datetime.now(timezone.utc),
            )
            if db:
                try:
                    db.append_log(log_entry)
                except Exception as log_err:
                    logger.warning("Failed to write prefetch log: %s", log_err)
            await task_event_bus.publish(task.id, "log", log_entry.model_dump(mode="json"))

        context_str = ""
        if context_blocks:
            joined_files = "\n\n".join(context_blocks)
            if language == "id":
                context_str = (
                    f"\n\n[Konteks File Otomatis Ditemukan]:\n{joined_files}\n\n"
                    "PETUNJUK: Konten file yang relevan di atas sudah disediakan. "
                    "Jika informasi ini sudah cukup untuk memperbaiki masalah, Anda DAPAT LANGSUNG menghasilkan JSON PatchSet final tanpa perlu memanggil tools lagi."
                )
            else:
                context_str = (
                    f"\n\n[Pre-fetched File Context]:\n{joined_files}\n\n"
                    "NOTE: The relevant file contents have been pre-fetched above. "
                    "If this information is sufficient to resolve the task, you may IMMEDIATELY output the final PatchSet JSON without making tool calls."
                )

        if language == "id":
            user_prompt = (
                f"Repository: {task.repo_full_name}\n"
                f"Judul Tugas: {task.title}\n"
                f"Deskripsi Tugas:\n{task.description}"
                f"{context_str}\n\n"
                "Silakan telusuri repositori untuk mengidentifikasi masalah, verifikasi kode yang relevan, "
                "dan hasilkan JSON PatchSet final dengan ringkasan (summary) dan penjelasan (explanation) dalam Bahasa Indonesia."
            )
        else:
            user_prompt = (
                f"Repository: {task.repo_full_name}\n"
                f"Task Title: {task.title}\n"
                f"Task Description:\n{task.description}"
                f"{context_str}\n\n"
                "Please explore the repository to locate the issue, verify the relevant code, "
                "and output the final PatchSet JSON."
            )

        contents: list[types.Content] = [
            types.Content(role="user", parts=[types.Part.from_text(text=user_prompt)])
        ]

        step_counter = 1 if prefetched else 0
        round_counter = 0
        effective_max_rounds = 1 if use_single_turn else (
            max(1, max_tool_rounds) if max_tool_rounds is not None else self.MAX_TOOL_ROUNDS
        )

        while round_counter < effective_max_rounds:
            round_counter += 1
            logger.info(
                "Task id=%s | Turn round %d/%d calling Gemini model...",
                task.id,
                round_counter,
                effective_max_rounds,
            )

            # Call Gemini
            response = await self._generate_content_with_fallback(
                contents=contents,
                config=config,
            )

            # Validate response candidate
            if not response.candidates or len(response.candidates) == 0 or not response.candidates[0].content:
                raise RuntimeError("Empty or candidate-less response received from Gemini model.")

            candidate_content = response.candidates[0].content
            contents.append(candidate_content)

            # Check if Gemini triggered any function calls
            function_calls = response.function_calls
            if not function_calls:
                # No function calls -> Model produced final response
                logger.info("Task id=%s | Model produced final response in round %d.", task.id, round_counter)
                response_text = self._extract_response_text(response)
                result_patch = await self._resolve_and_verify_patch_set(
                    response_text,
                    task,
                    contents,
                    plan_affected_files=plan_affected_files,
                    system_instruction=sys_inst,
                )

                # Log cumulative metrics
                logger.info(
                    "Task id=%s | Exploration Complete | API Calls: %d | Total Tokens: %d (prompt=%d, completion=%d)",
                    task.id,
                    self.metrics.api_calls,
                    self.metrics.total_tokens,
                    self.metrics.prompt_tokens,
                    self.metrics.candidates_tokens,
                )
                metrics_log = TaskLogEntry(
                    task_id=task.id,
                    step_number=step_counter + 1,
                    tool_name="token_usage_metrics",
                    tool_input={"api_calls": self.metrics.api_calls},
                    tool_output=(
                        f"API Calls: {self.metrics.api_calls} | "
                        f"Prompt Tokens: {self.metrics.prompt_tokens} | "
                        f"Completion Tokens: {self.metrics.candidates_tokens} | "
                        f"Total Tokens: {self.metrics.total_tokens}"
                    ),
                    created_at=datetime.now(timezone.utc),
                )
                if db:
                    try:
                        db.append_log(metrics_log)
                    except Exception as log_err:
                        logger.warning("Failed to record metrics log: %s", log_err)
                return result_patch

            # Execute tool calls and build function responses
            tool_response_parts: list[types.Part] = []
            for fc in function_calls:
                step_counter += 1
                tool_name = fc.name
                tool_args = fc.args or {}

                logger.info(
                    "Task id=%s | Step %d: executing tool '%s' with args %s",
                    task.id,
                    step_counter,
                    tool_name,
                    tool_args,
                )

                tool_result = self._execute_tool(tool_name, tool_args)

                # Record audit log and publish real-time SSE event
                log_entry = TaskLogEntry(
                    task_id=task.id,
                    step_number=step_counter,
                    tool_name=tool_name,
                    tool_input=tool_args,
                    tool_output=json.dumps(tool_result)[:4000],
                    created_at=datetime.now(timezone.utc),
                )
                if db:
                    try:
                        db.append_log(log_entry)
                    except Exception as log_err:
                        logger.warning("Failed to record task audit log: %s", log_err)
                await task_event_bus.publish(task.id, "log", log_entry.model_dump(mode="json"))

                tool_response_parts.append(
                    types.Part.from_function_response(
                        name=tool_name,
                        response={"result": tool_result},
                    )
                )

            # Append tool outputs back to conversation with role='user' (Gemini API only accepts 'user' or 'model')
            contents.append(types.Content(role="user", parts=tool_response_parts))

        # If guardrail reached (3 rounds) and still calling tools, request immediate synthesis
        logger.warning(
            "Task id=%s reached max tool rounds (%d). Requesting immediate final synthesis.",
            task.id,
            self.MAX_TOOL_ROUNDS,
        )

        final_prompt = (
            f"You have reached the maximum allowed tool exploration rounds ({self.MAX_TOOL_ROUNDS}). "
            "Based strictly on the information gathered so far, provide your final PatchSet JSON immediately."
        )
        contents.append(
            types.Content(role="user", parts=[types.Part.from_text(text=final_prompt)])
        )

        # Call model with temperature 0 to finalize without further tools
        final_config = types.GenerateContentConfig(
            temperature=self.TEMPERATURE,
            system_instruction=sys_inst,
            response_mime_type="application/json",
            response_schema=PatchSetOutput,
        )
        final_response = await self._generate_content_with_fallback(
            contents=contents,
            config=final_config,
        )

        if final_response.candidates and len(final_response.candidates) > 0 and final_response.candidates[0].content:
            contents.append(final_response.candidates[0].content)

        response_text = self._extract_response_text(final_response)
        result_patch = await self._resolve_and_verify_patch_set(
            response_text,
            task,
            contents,
            plan_affected_files=plan_affected_files,
            system_instruction=sys_inst,
        )

        # Log cumulative token and API call metrics
        logger.info(
            "Task id=%s | Exploration Complete | API Calls: %d | Total Tokens: %d (prompt=%d, completion=%d)",
            task.id,
            self.metrics.api_calls,
            self.metrics.total_tokens,
            self.metrics.prompt_tokens,
            self.metrics.candidates_tokens,
        )
        metrics_log = TaskLogEntry(
            task_id=task.id,
            step_number=step_counter + 1,
            tool_name="token_usage_metrics",
            tool_input={"api_calls": self.metrics.api_calls},
            tool_output=(
                f"API Calls: {self.metrics.api_calls} | "
                f"Prompt Tokens: {self.metrics.prompt_tokens} | "
                f"Completion Tokens: {self.metrics.candidates_tokens} | "
                f"Total Tokens: {self.metrics.total_tokens}"
            ),
            created_at=datetime.now(timezone.utc),
        )
        if db:
            try:
                db.append_log(metrics_log)
            except Exception as log_err:
                logger.warning("Failed to record metrics log: %s", log_err)

        return result_patch
