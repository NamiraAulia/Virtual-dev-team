from __future__ import annotations

"""
OpenRouter AI Engine.

Autonomous agentic loop powered by OpenRouter API (supports open source and free models like google/gemma-4-26b-a4b-it:free).
Uses function-calling with GitHubAdapter tools (list_directory, read_file, search_code)
to explore a repository and generate structured PatchSets conforming to PatchProposal schema.
Includes local verification (search_block exact match) and self-repair retry loop.
Enforces a 5-round exploration guardrail and 2-attempt self-repair limit.
"""

from typing import Optional
import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

import httpx

from app.domain.patch import PatchProposal, PatchSet
from app.domain.task import TaskRecord
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.engine_common import (
    execute_github_tool,
    extract_patch_set_from_text,
    format_missing_planned_files_notice,
    verify_patch_set_locally,
)
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.events.event_bus import task_event_bus
from app.infrastructure.github.adapter import GitHubAdapter

logger = logging.getLogger(__name__)

OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"


def normalize_chat_completions_url(base_url: str | None) -> str:
    """Turn an OpenAI-compatible base URL (e.g. `https://inference.freepi.ai/v1`) into `/chat/completions`."""
    if not base_url or not base_url.strip():
        return OPENROUTER_API_URL
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


async def call_openai_compatible_chat(
    *,
    api_key: str,
    base_url: str | None,
    model: str,
    system_instruction: str,
    user_prompt: str,
    temperature: float = 0.0,
    timeout: float = 60.0,
    max_tokens: int = 8192,
    json_mode: bool = False,
    usage_out: Optional[dict[str, int]] = None,
) -> str:
    """Single-turn helper for OpenAI-compatible `/chat/completions` endpoints (e.g. FreePI DeepSeek)."""
    url = normalize_chat_completions_url(base_url)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code == 400 and json_mode:
            # Some OpenAI-compatible gateways reject response_format; retry cleanly without it.
            payload.pop("response_format", None)
            resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code != 200:
            raise RuntimeError(f"OpenAI-compatible API error {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
    if usage_out is not None and isinstance(data, dict):
        raw_usage = data.get("usage")
        if isinstance(raw_usage, dict):
            p_tok = int(raw_usage.get("prompt_tokens") or 0)
            c_tok = int(raw_usage.get("completion_tokens") or 0)
            t_tok = int(raw_usage.get("total_tokens") or (p_tok + c_tok))
            usage_out["prompt_tokens"] = usage_out.get("prompt_tokens", 0) + p_tok
            usage_out["completion_tokens"] = usage_out.get("completion_tokens", 0) + c_tok
            usage_out["total_tokens"] = usage_out.get("total_tokens", 0) + t_tok
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("OpenAI-compatible API returned empty choices")
    choice0 = choices[0] or {}
    message = choice0.get("message") or {}
    finish_reason = choice0.get("finish_reason")
    content = str(message.get("content") or "").strip()
    if content:
        return content

    # Some reasoning models (e.g. DeepSeek R1/V4 on OpenAI-compatible gateways) emit output in
    # `reasoning_content` / `reasoning` when `content` is empty or truncated by token limit.
    reasoning = str(message.get("reasoning_content") or message.get("reasoning") or "").strip()
    if reasoning and "{" in reasoning and "}" in reasoning:
        logger.warning(
            "OpenAI-compatible model '%s' returned empty content (finish_reason=%s); recovering JSON from reasoning_content (%d chars).",
            model,
            finish_reason,
            len(reasoning),
        )
        return reasoning

    raise RuntimeError(
        f"OpenAI-compatible API returned empty content (model={model}, finish_reason={finish_reason}, reasoning_len={len(reasoning)})"
    )

SYSTEM_INSTRUCTION = """You are an elite Autonomous Software Maintenance AI Engineer.
Your mission is to investigate an issue or task in a GitHub repository, identify the root cause, and propose a precise search-and-replace patch.

You have access to 3 tools to explore the codebase:
1. list_directory(path: str): List files and folders at a directory path (use "" for root).
2. read_file(file_path: str): Read the full content of a text file (guardrail limit ≤ 100KB).
3. search_code(query: str): Search for code occurrences or symbols across the repository.

Operational Guidelines (Ponytail + Observation + Compact + API Accuracy):
- Observation-First: Inspect real file contents with tools before editing; never guess file paths, symbols, or missing tests without verifying the file.
- Ponytail (YAGNI / Minimalist): Choose the simplest fix that solves the root cause. Keep total changed lines small (ideally <= 80 lines, <= 3 files) — avoid over-engineering, speculative helpers, or rewriting unrelated code.
- Compact Context: Read only the files/sections needed, and stop calling tools once you have enough context to produce the exact fix.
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
CRITICAL RULE: The `search_block` must be an EXACT literal substring from the target file, including all whitespace, indentation, and newlines. Keep `search_block` and `replace_block` minimal and focused on ONLY the changed functions/sections (plus 2-3 lines of surrounding context) — NEVER copy entire large files into JSON blocks. Ensure all quotes (`\"`), backslashes (`\\`), and newlines (`\n`) inside JSON strings are properly escaped.
"""


class OpenRouterEngine:
    """
    Autonomous AI agent powered by OpenRouter API.
    """

    DEFAULT_MODEL = "nvidia/nemotron-3.5-lightning:free"
    TEMPERATURE = 0.0
    MAX_TOOL_ROUNDS = 3
    MAX_REPAIR_ATTEMPTS = 2

    def __init__(
        self,
        api_key: str,
        github_adapter: GitHubAdapter,
        model_name: str | None = None,
        base_url: str | None = None,
    ) -> None:
        self._api_key = api_key
        self._github = github_adapter
        self.model_name = model_name or self.DEFAULT_MODEL
        self.api_url = normalize_chat_completions_url(base_url)
        logger.info(
            "OpenRouterEngine initialized for repo '%s' with model '%s' (endpoint=%s)",
            github_adapter.repo_full_name,
            self.model_name,
            self.api_url,
        )

    def _get_tools_schema(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "list_directory",
                    "description": "List files and directories at the given path in repository. Use empty string '' for root.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": "Directory path relative to repo root (e.g. 'src' or '')",
                            }
                        },
                        "required": [],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read_file",
                    "description": "Read the text contents of a file from repository (max 100KB).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "file_path": {
                                "type": "string",
                                "description": "Relative path to file in repo",
                            }
                        },
                        "required": ["file_path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "search_code",
                    "description": "Search for code matching a query string across repository.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": "Search query string",
                            }
                        },
                        "required": ["query"],
                    },
                },
            },
        ]

    def _execute_tool(self, name: str, args: dict[str, Any]) -> Any:
        return execute_github_tool(self._github, name, args)

    def _extract_patch_set(self, response_text: str, task_id: str) -> PatchSet:
        return extract_patch_set_from_text(response_text, task_id)

    def verify_patch_locally(
        self,
        patch_set: PatchSet,
        repair_attempts_used: int = 0,
        plan_affected_files: list[str] | None = None,
    ) -> tuple[bool, str | None]:
        return verify_patch_set_locally(
            patch_set=patch_set,
            github=self._github,
            repair_attempts_used=repair_attempts_used,
            plan_affected_files=plan_affected_files,
        )

    async def _call_openrouter(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        if "openrouter.ai" in self.api_url:
            headers["HTTP-Referer"] = "http://localhost:5173"
            headers["X-Title"] = "Virtual Dev Team"
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": messages,
            "temperature": self.TEMPERATURE,
            "max_tokens": 8192,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        else:
            payload["response_format"] = {"type": "json_object"}

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(self.api_url, headers=headers, json=payload)
            if resp.status_code == 400 and "response_format" in payload:
                payload.pop("response_format", None)
                resp = await client.post(self.api_url, headers=headers, json=payload)
            if resp.status_code != 200:
                logger.error("OpenAI-compatible API error (%d): %s", resp.status_code, resp.text)
                raise RuntimeError(f"OpenAI-compatible API error {resp.status_code}: {resp.text}")
            return resp.json()

    @staticmethod
    def _extract_message_content(message: dict[str, Any]) -> str:
        """Extract text from message.content, falling back to reasoning_content if content is empty."""
        content = str(message.get("content") or "").strip()
        if content:
            return content
        reasoning = str(message.get("reasoning_content") or message.get("reasoning") or "").strip()
        if reasoning and "{" in reasoning and "}" in reasoning:
            return reasoning
        return ""

    def _extract_text_tool_calls(self, content: str) -> list[dict[str, Any]]:
        """Extract tool calls if the model emitted them as XML/text tags instead of standard OpenAI tool_calls."""
        calls = []
        # Pattern 1: <function=name><parameter=key>value</parameter></function>
        for m in re.finditer(r"<function=([a-zA-Z0-9_]+)>([\s\S]*?)</function>", content):
            fn_name = m.group(1).strip()
            body = m.group(2)
            args = {}
            for p in re.finditer(r"<parameter=([a-zA-Z0-9_]+)>\s*([\s\S]*?)\s*</parameter>", body):
                args[p.group(1).strip()] = p.group(2).strip()
            calls.append({"name": fn_name, "arguments": args})

        # Pattern 2: JSON formatted tool call inside ```json ``` or ``` ```
        if not calls:
            for jm in re.finditer(r"```(?:json)?\s*(\{\s*\"name\"\s*:\s*\"[a-zA-Z0-9_]+\"[\s\S]*?\})\s*```", content):
                try:
                    parsed = json.loads(jm.group(1))
                    if "name" in parsed:
                        calls.append({"name": parsed["name"], "arguments": parsed.get("arguments", {})})
                except Exception:
                    pass

        return calls

    async def run_exploration(
        self,
        task: TaskRecord,
        db: SupabaseClient | None = None,
        language: str = "en",
        plan_context: str | None = None,
        plan_affected_files: list[str] | None = None,
        max_tool_rounds: int | None = None,
    ) -> PatchSet:
        logger.info(
            "Starting OpenRouter exploration for task id=%s (model=%s, language=%s)",
            task.id,
            self.model_name,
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
        prefetched = self._github.prefetch_relevant_files(prefetch_hint) or {}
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
                        res = (
                            full_reader(path)
                            if callable(full_reader)
                            else self._github.read_file(file_path=path)
                        )
                        if isinstance(res, dict) and "content" in res and not res.get("error"):
                            return path, res["content"]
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

        context_blocks: list[str] = []
        if plan_context:
            context_blocks.append(f"--- [Approved Architectural Plan Specification] ---\n{plan_context}\n--- [End of Approved Plan] ---")
        if missing_planned:
            context_blocks.append(format_missing_planned_files_notice(missing_planned))

        proj_ctx = self._github.read_project_context()
        if proj_ctx:
            logger.info("OpenRouter Task id=%s | Ingested project_context.md (%d chars)", task.id, len(proj_ctx))
            context_blocks.append(f"--- [Project Architecture Context (project_context.md)] ---\n{proj_ctx}\n--- [End of Project Context] ---")

        if prefetched and isinstance(prefetched, dict) and len(prefetched) > 0:
            logger.info("OpenRouter Task id=%s | Pre-fetched %d relevant file(s): %s", task.id, len(prefetched), list(prefetched.keys()))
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
                "Silakan telusuri repositori menggunakan tools untuk mengidentifikasi masalah, "
                "verifikasi kode yang relevan, dan hasilkan JSON PatchSet final dengan ringkasan (summary) "
                "dan penjelasan (explanation) dalam Bahasa Indonesia."
            )
        else:
            user_prompt = (
                f"Repository: {task.repo_full_name}\n"
                f"Task Title: {task.title}\n"
                f"Task Description:\n{task.description}"
                f"{context_str}\n\n"
                "Please explore the repository using tools to locate the issue, verify the relevant code, "
                "and output the final PatchSet JSON."
            )

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": sys_inst},
            {"role": "user", "content": user_prompt},
        ]

        cleaned_planned = [p.strip().lstrip("./") for p in (plan_affected_files or []) if p and p.strip()]
        missing_planned_set = set(missing_planned)
        existing_planned = [p for p in cleaned_planned if p not in missing_planned_set]
        all_planned_prefetched = bool(existing_planned) and all(p in prefetched for p in existing_planned)
        use_single_turn = max_tool_rounds == 1 or all_planned_prefetched
        tools = None if use_single_turn else self._get_tools_schema()
        step_counter = 1 if prefetched else 0
        round_counter = 0

        effective_max_rounds = 1 if use_single_turn else (
            max(1, max_tool_rounds) if max_tool_rounds is not None else self.MAX_TOOL_ROUNDS
        )

        while round_counter < effective_max_rounds:
            round_counter += 1
            logger.info("OpenRouter task id=%s | Round %d/%d calling model %s", task.id, round_counter, effective_max_rounds, self.model_name)

            round_msg = (
                f"Model AI sedang menganalisis kode (Putaran {round_counter}/{effective_max_rounds})..."
                if language == "id"
                else f"AI model analyzing codebase (Round {round_counter}/{effective_max_rounds})..."
            )
            round_log = TaskLogEntry(
                task_id=task.id,
                step_number=step_counter + 1,
                tool_name="llm_round",
                tool_input={"round": f"{round_counter}/{effective_max_rounds}", "model": self.model_name},
                tool_output=round_msg,
                created_at=datetime.now(timezone.utc),
            )
            await task_event_bus.publish(task.id, "log", round_log.model_dump(mode="json"))

            data = await self._call_openrouter(messages=messages, tools=tools)
            choices = data.get("choices", [])
            if not choices:
                raise RuntimeError("Empty response received from OpenRouter.")

            message = choices[0].get("message", {})
            messages.append(message)

            tool_calls = message.get("tool_calls", [])
            text_tool_calls: list[dict[str, Any]] = []

            if not tool_calls:
                content_text = self._extract_message_content(message)
                text_tool_calls = self._extract_text_tool_calls(content_text)
                if not text_tool_calls:
                    # Truly final synthesis response
                    return await self._resolve_and_verify(
                        content_text,
                        task,
                        messages,
                        plan_affected_files=plan_affected_files,
                    )

            # Handle standard OpenAI tool_calls in parallel
            if tool_calls:
                parsed_calls: list[tuple[Any, str, dict[str, Any]]] = []
                for tc in tool_calls:
                    fn = tc.get("function", {})
                    tool_name = fn.get("name", "")
                    try:
                        tool_args = json.loads(fn.get("arguments", "{}"))
                    except Exception:
                        tool_args = {}
                    parsed_calls.append((tc, tool_name, tool_args))

                tool_results = await asyncio.gather(
                    *(asyncio.to_thread(self._execute_tool, t_name, t_args) for _, t_name, t_args in parsed_calls)
                )

                for (tc, tool_name, tool_args), tool_result in zip(parsed_calls, tool_results):
                    step_counter += 1
                    logger.info("OpenRouter Step %d: tool '%s' args=%s", step_counter, tool_name, tool_args)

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

                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.get("id"),
                        "name": tool_name,
                        "content": json.dumps({"result": tool_result}),
                    })
            # Handle text/XML tool_calls in parallel
            elif text_tool_calls:
                text_results = await asyncio.gather(
                    *(asyncio.to_thread(self._execute_tool, pt["name"], pt["arguments"]) for pt in text_tool_calls)
                )

                for pt, tool_result in zip(text_tool_calls, text_results):
                    step_counter += 1
                    tool_name = pt["name"]
                    tool_args = pt["arguments"]

                    logger.info("OpenRouter Step %d (text-parsed): tool '%s' args=%s", step_counter, tool_name, tool_args)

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

                    messages.append({
                        "role": "user",
                        "content": (
                            f"Tool '{tool_name}' executed. Output:\n"
                            f"```json\n{json.dumps(tool_result, indent=2)}\n```\n"
                            "Continue your exploration using tools if needed, or output your final PatchSet JSON if you have enough information."
                        ),
                    })

        # Max tool rounds reached -> request final synthesis
        messages.append({
            "role": "user",
            "content": "You have reached the maximum allowed tool exploration rounds. Provide your final PatchSet JSON immediately.",
        })
        final_data = await self._call_openrouter(messages=messages, tools=None)
        final_choices = final_data.get("choices", [])
        final_text = self._extract_message_content(final_choices[0].get("message", {})) if final_choices else ""
        return await self._resolve_and_verify(
            final_text,
            task,
            messages,
            plan_affected_files=plan_affected_files,
        )

    async def _resolve_and_verify(
        self,
        response_text: str,
        task: TaskRecord,
        messages: list[dict[str, Any]],
        plan_affected_files: list[str] | None = None,
    ) -> PatchSet:
        current_text = response_text
        repair_attempt = 0

        while True:
            error_message: str | None = None
            candidate: PatchSet | None = None

            try:
                candidate = self._extract_patch_set(current_text, task.id)
                is_valid, verify_err = self.verify_patch_locally(
                    candidate,
                    repair_attempts_used=repair_attempt,
                    plan_affected_files=plan_affected_files,
                )
                if not is_valid:
                    error_message = verify_err
            except Exception as e:
                error_message = f"Invalid PatchSet format: {e}"

            if candidate is not None and error_message is None:
                logger.info("Task id=%s | OpenRouter PatchSet verified locally successfully.", task.id)
                return candidate

            if repair_attempt < self.MAX_REPAIR_ATTEMPTS:
                repair_attempt += 1
                logger.warning("Task id=%s | Verification failed: %s. Self-repair %d/%d", task.id, error_message, repair_attempt, self.MAX_REPAIR_ATTEMPTS)
                messages.append({
                    "role": "user",
                    "content": (
                        f"Your proposed patch failed local verification with error:\n{error_message}\n\n"
                        "Please output ONLY a corrected, valid PatchSet JSON matching the schema. "
                        "Keep `search_block` and `replace_block` minimal (only the changed lines + 2-3 lines context) "
                        "and ensure all quotes (\\\"), backslashes (\\\\), and newlines (\\n) inside JSON strings are properly escaped."
                    ),
                })
                data = await self._call_openrouter(messages=messages, tools=None)
                choices = data.get("choices", [])
                current_text = self._extract_message_content(choices[0].get("message", {})) if choices else ""
            else:
                if candidate is not None:
                    raise ValueError(f"PatchSet failed verification after {self.MAX_REPAIR_ATTEMPTS} repairs: {error_message}")
                raise ValueError(f"Failed to parse valid PatchSet JSON: {error_message}")
