from __future__ import annotations

"""
Plan Generator Use Case (Phase 2: Plan-First Workflow).

Orchestrates the AI planning workflow:
1. Validates task existence.
2. Transitions task status to 'exploring'.
3. Invokes Gemini to explore repo and formulate a 7-element StandardPlan (Options A, B, C, impacts, risks).
4. Persists the plan to Supabase.
5. Transitions task status to 'plan_ready'.
6. Waits for Human Owner decision before any patch code is created.
"""

import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Optional

from google import genai
from google.genai import types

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
from app.domain.task import AnalysisType, ExecutionMode, TaskRecord, TaskStatus
from app.domain.task_log import TaskLogEntry
from app.infrastructure.ai.gemini_engine import GeminiEngine, TokenMetrics
from app.infrastructure.ai.openrouter_engine import call_openai_compatible_chat
from app.infrastructure.events.event_bus import task_event_bus
from app.infrastructure.github.adapter import GitHubAdapter
from app.infrastructure.notifications.notifier import notifier

if TYPE_CHECKING:
    from app.config import Settings
    from app.infrastructure.database.supabase_client import SupabaseClient

logger = logging.getLogger(__name__)

PLAN_SYSTEM_INSTRUCTION = """You are an elite Software Architecture & Planning AI (Product Manager & Lead Architect).
Your mission is to analyze an issue/request in a GitHub repository, explore the codebase, and formulate a comprehensive 7-element STANDARD PLAN with 3 distinct solution options (Options A, B, and C).

You have access to 3 codebase exploration tools:
1. list_directory(path: str): List files and directories.
2. read_file(file_path: str, start_line: int | None = None, end_line: int | None = None): Read file or specific line ranges.
3. search_code(query: str): Search for code symbols or keywords.

Core Directives:
- Do NOT generate git diff patches in this step. Your sole deliverable is the Architectural Plan.
- Always explore the repository first using list_directory, search_code, or read_file (and the provided context) so every file path in `affected_files` is a REAL file path that exists in this repository (unless creating a brand-new file in Option C, which must be explicitly stated in `steps`).
- Never use placeholder paths (like `path/to/file.py`) or files from unrelated repositories.
- Always provide 3 distinct solution options with genuinely different scope, steps, and `affected_files`:
  - Option A: Minimal Quick Fix / Hotfix (Low effort, minimal file scope, immediate mitigation).
  - Option B: Standard / Recommended Solution (Balanced code quality, robust, standard best practices).
  - Option C: Comprehensive Architectural Refactor (Addresses root design, broader file scope, future-proof).
- Each option's `steps` MUST directly reference and operate on the exact files listed in that option's `affected_files`.
- Detail the impact assessment across functionality, data integrity, performance, and security.
- List test cases suggested by QA and 1-3 clarification questions for the human project owner.

Final Response Format:
Output MUST be a single, valid JSON object matching this exact schema:
```json
{
  "problem_summary": "Clear, concise description of the issue and root cause.",
  "knowns": ["Confirmed fact 1", "Confirmed fact 2"],
  "unknowns": ["Unconfirmed assumption 1 requiring owner input"],
  "options": [
    {
      "id": "A",
      "title": "Minimal Hotfix (Quick mitigation)",
      "steps": ["Step 1...", "Step 2..."],
      "affected_files": ["path/to/file.py"],
      "estimated_effort": "Low (15-30 mins)",
      "risks": "Potential risk of quick patch"
    },
    {
      "id": "B",
      "title": "Standard Recommended Fix",
      "steps": ["Step 1...", "Step 2..."],
      "affected_files": ["path/to/file.py"],
      "estimated_effort": "Medium (1-2 hours)",
      "risks": "Potential edge case regression"
    },
    {
      "id": "C",
      "title": "Comprehensive Refactor",
      "steps": ["Step 1...", "Step 2..."],
      "affected_files": ["path/to/file.py", "path/to/other.py"],
      "estimated_effort": "High (half day)",
      "risks": "Broader blast radius across dependent modules"
    }
  ],
  "impact": {
    "functionality": "Impact on user experience and connected features",
    "data_integrity": "Impact on databases, cache, or stored schemas",
    "performance": "Impact on latency, throughput, and CPU/memory",
    "security": "Impact on authentication, input validation, and data sanitization"
  },
  "recommendation": "Option B",
  "recommendation_reason": "Detailed justification why this option is best suited.",
  "test_suggestions": [
    "Unit test for null check edge cases",
    "Integration test for error response code"
  ],
  "questions_for_owner": [
    "Should we fallback to default placeholder or raise a custom 404?"
  ],
  "critical_questions": [
    {
      "category": "business_rule",
      "question": "Specific critical question to ask user/PM before saying yes",
      "why_it_matters": "Why answering this prevents rework or wrong assumptions",
      "if_ignored_risk": "What breaks or causes conflict if skipped"
    }
  ],
  "business_process_flow": [
    {
      "step_number": 1,
      "actor": "User / System / Admin",
      "action": "Plain-language business step grounded in repository code",
      "data_touched": "Table / API / State affected",
      "code_ref": "path/to/file.py:42"
    }
  ],
  "blast_radius": [
    {
      "component": "Affected module, screen, API, or DB table",
      "impact_type": "business_logic",
      "severity": "high",
      "reason": "Why this downstream component could break or change behavior",
      "code_ref": "path/to/file.py:42"
    }
  ],
  "gap_analysis": [
    {
      "area": "Feature or architectural area",
      "current_state": "As-Is state observed in repository",
      "target_state": "To-Be state required by stakeholder",
      "gap_description": "Concrete missing capability or mismatch",
      "severity": "high",
      "effort": "Medium",
      "evidence": "path/to/file.py:42"
    }
  ],
  "decision_matrix": {
    "criteria": [
      {"name": "Speed / Low Effort", "weight": 3},
      {"name": "Low Regression Risk", "weight": 5},
      {"name": "Maintainability", "weight": 4},
      {"name": "Scalability", "weight": 3},
      {"name": "Security & Data Safety", "weight": 5}
    ],
    "rows": [
      {"option_id": "A", "scores": {"Speed / Low Effort": 5, "Low Regression Risk": 3, "Maintainability": 2, "Scalability": 2, "Security & Data Safety": 3}, "pros": "Fast", "cons": "Tech debt"},
      {"option_id": "B", "scores": {"Speed / Low Effort": 4, "Low Regression Risk": 5, "Maintainability": 4, "Scalability": 4, "Security & Data Safety": 5}, "pros": "Balanced", "cons": "Moderate effort"},
      {"option_id": "C", "scores": {"Speed / Low Effort": 2, "Low Regression Risk": 3, "Maintainability": 5, "Scalability": 5, "Security & Data Safety": 5}, "pros": "Future-proof", "cons": "High effort"}
    ]
  }
}
```
"""


CRITICAL_ANALYSIS_DIRECTIVE = """
CRITICAL THINKING PARTNER MODE (MANDATORY):
Act as a sharp Senior Staff Engineer + Product Manager + QA Lead helping the developer think critically BEFORE saying "yes" to a stakeholder request.
1. `critical_questions`: Provide 4-6 sharp, non-obvious "Devil's Advocate" questions across categories (`business_rule`, `edge_case`, `data_migration`, `security_access`, `ux_fallback`). Each MUST explain `why_it_matters` and `if_ignored_risk`.
2. `business_process_flow`: Map 3-6 sequential steps of how the current business process actually works in the codebase, in plain human business language, citing real `file:line` in `code_ref`.
3. `blast_radius`: Identify 3-5 downstream components (`ui`, `api`, `database`, `business_logic`, `auth`) that could suffer ripple effects if this change is made.
4. `gap_analysis`: Compare As-Is (current codebase with `evidence` file path) vs To-Be (requested feature/target) with `severity` (`critical`/`high`/`medium`/`low`) and `effort`.
5. `decision_matrix`: Score Options A, B, and C (integer 1-5) against 4-5 weighted criteria (weight 1-5). Backend Python will compute exact weighted totals deterministically.
"""


SINGLE_TURN_JSON_DIRECTIVE = """
SINGLE-TURN JSON MODE (CRITICAL):
- You do NOT have access to tool calling in this request. All available repository files and context are already provided in the prompt.
- Do NOT output tool call objects (such as {"tool": ...} or {"action": "read_file", ...}) and do NOT wrap the output in {"plan": ...} or {"data": ...}.
- Output ONLY a single valid JSON object matching the StandardPlan schema with top-level keys "problem_summary", "knowns", "unknowns", "options", "impact", "recommendation", "recommendation_reason", "test_suggestions", "questions_for_owner", "critical_questions", "business_process_flow", "blast_radius", "gap_analysis", and "decision_matrix".
"""


class PlanGeneratorUseCase:
    """Orchestrates Phase 2 Plan-First generation."""

    def __init__(self, github_factory: type[GitHubAdapter] = GitHubAdapter) -> None:
        self._github_factory = github_factory

    async def execute(
        self,
        task_id: str,
        db: SupabaseClient,
        settings: Settings,
        language: str = "id",
        model_name: str | None = None,
        feedback: Optional[str] = None,
    ) -> tuple[TaskRecord, StandardPlan]:
        """Generate a 7-element StandardPlan for the specified task."""
        task = db.get_task(task_id)
        if not task:
            raise ValueError(f"Task with id='{task_id}' not found.")

        logger.info("PlanGenerator: Starting planning for task id=%s title='%s'", task.id, task.title)
        db.update_task_status(task.id, TaskStatus.EXPLORING)
        await task_event_bus.publish(task.id, "status", {"status": TaskStatus.EXPLORING.value})

        github = self._github_factory(
            token=settings.github_personal_access_token,
            repo_full_name=task.repo_full_name,
        )

        # $0-token pre-run revalidation for static scanner / Code Health tasks:
        # if the reported issue no longer exists on the full file, close immediately.
        from app.use_cases.task_revalidator import mark_task_stale_and_log, revalidate_static_task_issue

        is_valid_issue, stale_reason = await asyncio.to_thread(
            revalidate_static_task_issue, task, github, language
        )
        if not is_valid_issue and stale_reason:
            logger.info("PlanGenerator: Closing stale/false-positive task id=%s: %s", task.id, stale_reason)
            closed_task = mark_task_stale_and_log(db, task, stale_reason)
            await task_event_bus.publish(
                task.id,
                "status",
                {"status": TaskStatus.REJECTED.value, "summary": stale_reason},
            )
            noop_plan = StandardPlan(
                task_id=task.id,
                problem_summary=stale_reason,
                knowns=[stale_reason],
                unknowns=[],
                options=[
                    PlanOption(
                        id="A",
                        title="No Action Needed (Issue Resolved)",
                        steps=[stale_reason],
                        affected_files=[],
                        estimated_effort="0m",
                        risks="None",
                    )
                ],
                impact=ImpactAssessment(
                    functionality="None",
                    data_integrity="None",
                    performance="None",
                    security="None",
                ),
                recommendation="Option A",
                recommendation_reason=stale_reason,
                test_suggestions=[],
                questions_for_owner=[],
                is_fallback=True,
                fallback_reason=stale_reason,
                model_used="static-revalidator-0-token",
            )
            return closed_task, noop_plan

        # Build prompt and context
        context_blocks: list[str] = []
        proj_ctx = await asyncio.to_thread(github.read_project_context)
        if proj_ctx:
            context_blocks.append(f"--- [Project Context (project_context.md)] ---\n{proj_ctx}\n--- [End Context] ---")

        prefetched = await asyncio.to_thread(github.prefetch_relevant_files, f"{task.title}\n{task.description}")
        if prefetched:
            # Give the planner the whole file (old 3500-char cap cut files mid-way, so the
            # AI guessed at code it never saw). Large files are cut with an explicit marker.
            max_chars = 24000
            for p, c in list(prefetched.items())[:4]:
                if len(c) > max_chars:
                    total_lines = c.count("\n") + 1
                    shown_lines = c[:max_chars].count("\n") + 1
                    body = (
                        f"{c[:max_chars]}\n[TRUNCATED: file has {total_lines} lines, only lines 1-{shown_lines} "
                        f"shown. Use read_file with start_line/end_line before making claims about the rest.]"
                    )
                else:
                    body = c
                context_blocks.append(f"--- [File: {p}] ---\n{body}\n--- [End {p}] ---")

        # Multi-level repository tree discovery so single-turn & tool-calling models see real source files
        code_extensions = (".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".java", ".rb", ".rs", ".sql", ".vue", ".svelte")
        skip_dirs = {
            "node_modules", "venv", ".venv", ".git", "dist", "build",
            "__pycache__", ".next", ".pytest_cache", "coverage", "tests", "__tests__",
        }
        priority_dirs = {
            "src", "app", "backend", "frontend", "api", "use_cases", "infrastructure",
            "domain", "components", "hooks", "pages", "services", "database", "lib", "packages",
        }
        discovered_code_files: list[str] = [
            f for f in (prefetched.keys() if prefetched else []) if f.endswith(code_extensions)
        ]
        discovered_other_files: list[str] = [
            f for f in (prefetched.keys() if prefetched else []) if not f.endswith(code_extensions)
        ]
        try:
            tree_lines: list[str] = []
            queue: list[tuple[str, int]] = [("", 0)]
            visited_dirs: set[str] = set()
            dir_calls = 0
            max_dir_calls = 12

            while queue and dir_calls < max_dir_calls:
                current_dir, depth = queue.pop(0)
                if current_dir in visited_dirs:
                    continue
                visited_dirs.add(current_dir)
                dir_calls += 1
                entries = await asyncio.to_thread(github.list_directory, current_dir)
                if not isinstance(entries, list):
                    continue
                indent = "  " * depth
                for item in entries[:30]:
                    if not isinstance(item, dict):
                        continue
                    item_path = item.get("path") or item.get("name") or ""
                    item_name = item.get("name") or item_path.rsplit("/", 1)[-1]
                    item_type = item.get("type", "file")
                    if not item_path:
                        continue
                    tree_lines.append(f"{indent}- {item_path} ({item_type})")
                    if item_type == "file":
                        if item_path.endswith(code_extensions):
                            if item_path not in discovered_code_files:
                                discovered_code_files.append(item_path)
                        elif item_path not in discovered_other_files:
                            discovered_other_files.append(item_path)
                    elif item_type == "dir" and depth < 3 and item_name not in skip_dirs:
                        if depth == 0 or item_name in priority_dirs or depth < 2:
                            queue.append((item_path, depth + 1))

            if tree_lines:
                context_blocks.append("--- [Repository File Tree] ---\n" + "\n".join(tree_lines[:90]) + "\n--- [End File Tree] ---")
        except Exception as tree_err:
            logger.debug("PlanGenerator: Multi-level tree listing skipped: %s", tree_err)

        # If no explicit files were pre-fetched, fetch up to 3 relevant code files via keyword search or key entrypoints
        if not prefetched and discovered_code_files:
            candidate_paths: list[str] = []
            try:
                raw_tokens = re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{3,}", f"{task.title} {task.description}")
                stopwords = {
                    "hasil", "analisis", "hilang", "setelah", "halaman", "tidak", "dengan", "untuk",
                    "pada", "yang", "dari", "akan", "bisa", "saat", "sudah", "muncul", "malah",
                    "that", "this", "with", "from", "when", "after", "page", "error", "issue", "task",
                }
                keywords = []
                for tok in raw_tokens:
                    low = tok.lower()
                    if low not in stopwords and low not in keywords:
                        keywords.append(low)
                for kw in keywords[:2]:
                    matches = await asyncio.to_thread(github.search_code, kw)
                    if isinstance(matches, list):
                        for m in matches[:2]:
                            fp = m.get("path") if isinstance(m, dict) else None
                            if fp and fp.endswith(code_extensions) and fp not in candidate_paths:
                                candidate_paths.append(fp)
            except Exception as search_err:
                logger.debug("PlanGenerator: Keyword pre-fetch skipped: %s", search_err)

            for fallback_fp in discovered_code_files:
                if len(candidate_paths) >= 3:
                    break
                if fallback_fp not in candidate_paths:
                    candidate_paths.append(fallback_fp)

            for fp in candidate_paths[:3]:
                try:
                    file_res = await asyncio.to_thread(github.read_file, fp, 1, 140)
                    content = file_res.get("content") if isinstance(file_res, dict) else None
                    if content and not file_res.get("error"):
                        context_blocks.append(f"--- [File: {fp}] ---\n{str(content)[:3500]}\n--- [End {fp}] ---")
                        if fp not in discovered_code_files:
                            discovered_code_files.insert(0, fp)
                except Exception:
                    continue

        # Prioritize real code files over dotfiles/docs (e.g. .gitignore, AGENTS.md, README.md)
        repo_files: list[str] = discovered_code_files + [
            f for f in discovered_other_files if not f.startswith(".") and f not in ("AGENTS.md", "README.md")
        ]
        if not repo_files:
            repo_files = discovered_other_files

        context_str = "\n\n".join(context_blocks)
        lang_directive = (
            "\n\nLanguage Directive:\n"
            "Tuliskan seluruh narasi, problem_summary, steps, impact, dan pertanyaan dalam Bahasa Indonesia profesional. "
            "Kunci JSON dan nama berkas harus tetap dalam format aslinya."
            if language == "id"
            else "\n\nLanguage Directive:\n"
            "You MUST write all narrative text, problem_summary, steps, impact, and questions in clear, professional English, "
            "even if the task title or description is written in another language. "
            "JSON keys and file paths must remain in their original format."
        )

        target_model = model_name or "gemini-flash-latest"

        # Tools
        def list_directory(path: str = "") -> list[dict]:
            return github.list_directory(path=path)

        def read_file(file_path: str, start_line: Optional[int] = None, end_line: Optional[int] = None) -> dict:
            return github.read_file(file_path=file_path, start_line=start_line, end_line=end_line)

        def search_code(query: str) -> list[dict]:
            return github.search_code(query=query)

        analysis_type = getattr(task, "analysis_type", AnalysisType.BUG_RCA)
        execution_mode = getattr(task, "execution_mode", ExecutionMode.PLAN_THEN_PATCH)
        is_critical_mode = (
            execution_mode == ExecutionMode.ANALYSIS_ONLY
            or analysis_type in (
                AnalysisType.FEATURE_ANALYSIS,
                AnalysisType.GAP_ANALYSIS,
                AnalysisType.CODEBASE_ONBOARDING,
            )
        )
        mode_directive = CRITICAL_ANALYSIS_DIRECTIVE if is_critical_mode else ""
        full_system_instruction = PLAN_SYSTEM_INSTRUCTION + mode_directive + lang_directive

        tools = [list_directory, read_file, search_code]
        config = types.GenerateContentConfig(
            temperature=0.0,
            system_instruction=full_system_instruction,
            tools=tools,
        )

        memories = db.list_episodic_memories(repo_full_name=task.repo_full_name, limit=5)
        memory_section = ""
        if memories:
            memory_lines = "\n".join(
                f"- [{m.source}] {m.lesson}" for m in memories
            )
            memory_section = (
                "\n\nEpisodic Memory (Owner Preferences & Past Lessons — MUST respect):\n"
                f"{memory_lines}\n"
            )

        business_ctx = getattr(task, "business_context", None)
        business_section = (
            f"\n\nStakeholder / Business Requirement Context:\n{business_ctx}\n"
            if business_ctx and business_ctx.strip()
            else ""
        )
        feedback_section = (
            f"\n\nOwner Revision Feedback (MUST be addressed in the revised plan):\n{feedback}\n"
            if feedback
            else ""
        )
        user_content = (
            f"Repository: {task.repo_full_name}\n"
            f"Execution Mode: {execution_mode.value}\n"
            f"Analysis Focus: {analysis_type.value}\n"
            f"Task Title: {task.title}\n"
            f"Task Description:\n{task.description}\n"
            f"{business_section}\n"
            f"{context_str}{memory_section}{feedback_section}\n\n"
            "Silakan formulasikan Standard Plan lengkap (Opsi A, B, C, Pertanyaan Kritis, Alur Bisnis, Blast Radius, Gap Analysis, dan Decision Matrix) untuk permintaan ini."
        )

        contents = [types.Content(role="user", parts=[types.Part.from_text(text=user_content)])]

        # Execute agent tool loop (max 3 rounds) with resilient fallback & live logs
        round_count = 0
        step_counter = 0
        final_text = ""

        async def _emit_log(tool_name: str, tool_input: dict[str, Any], summary_text: str) -> None:
            nonlocal step_counter
            step_counter += 1
            entry = TaskLogEntry(
                task_id=task.id,
                step_number=step_counter,
                tool_name=tool_name,
                tool_input=tool_input,
                tool_output=summary_text[:500],
                created_at=datetime.now(timezone.utc),
            )
            db.append_log(entry)
            await task_event_bus.publish(
                task.id,
                "tool_call",
                {
                    "step": step_counter,
                    "tool": tool_name,
                    "input": tool_input,
                    "output_preview": summary_text[:200],
                },
            )

        await _emit_log(
            "detective_start",
            {"repo": task.repo_full_name, "revision": bool(feedback)},
            f"Detective & PM started repository investigation for '{task.title}'.",
        )

        compat_key = getattr(settings, "openai_compatible_api_key", None)
        compat_base_url = getattr(settings, "openai_compatible_base_url", "https://inference.freepi.ai/v1")
        compat_default_model = getattr(settings, "openai_compatible_model", "deepseek-v4.1-flash")
        is_compat_target = bool(
            target_model.startswith("deepseek-")
            or target_model.startswith("freepi/")
            or target_model == compat_default_model
        )

        token_usage: dict[str, int] = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        plan_model_used: str | None = None

        def _record_gemini_usage(resp: Any) -> None:
            usage = getattr(resp, "usage_metadata", None)
            if not usage:
                return
            p_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
            c_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
            t_tok = int(getattr(usage, "total_token_count", 0) or (p_tok + c_tok))
            token_usage["prompt_tokens"] += p_tok
            token_usage["completion_tokens"] += c_tok
            token_usage["total_tokens"] += t_tok

        try:
            if is_compat_target:
                if not compat_key:
                    raise ValueError("FREEPI_API_KEY / OPENAI_COMPATIBLE_API_KEY is not configured.")
                resolved_compat_model = (
                    target_model.split("/", 1)[1]
                    if target_model.startswith("freepi/")
                    else target_model
                )
                plan_model_used = resolved_compat_model
                compat_system_instruction = full_system_instruction + SINGLE_TURN_JSON_DIRECTIVE
                final_text = await call_openai_compatible_chat(
                    api_key=compat_key,
                    base_url=compat_base_url,
                    model=resolved_compat_model,
                    system_instruction=compat_system_instruction,
                    user_prompt=user_content,
                    temperature=0.0,
                    json_mode=True,
                    usage_out=token_usage,
                )
                try:
                    plan_dict = self._parse_json_plan(final_text, task.id)
                except ValueError as first_parse_err:
                    logger.warning(
                        "PlanGenerator: First compat response failed StandardPlan parse (%s); retrying once with strict JSON reminder.",
                        first_parse_err,
                    )
                    retry_prompt = (
                        f"{user_content}\n\n"
                        f"CORRECTION REQUIRED: Your previous output could not be parsed as StandardPlan ({first_parse_err}). "
                        "Do NOT output tool calls or wrapper objects. Return ONLY the complete StandardPlan JSON object with top-level keys "
                        "'problem_summary', 'options' (A, B, C), 'impact', 'recommendation', 'recommendation_reason', 'test_suggestions', "
                        "'questions_for_owner', 'critical_questions', 'business_process_flow', 'blast_radius', 'gap_analysis', and 'decision_matrix'."
                    )
                    final_text = await call_openai_compatible_chat(
                        api_key=compat_key,
                        base_url=compat_base_url,
                        model=resolved_compat_model,
                        system_instruction=compat_system_instruction,
                        user_prompt=retry_prompt,
                        temperature=0.0,
                        json_mode=True,
                        usage_out=token_usage,
                    )
                    plan_dict = self._parse_json_plan(final_text, task.id)
            else:
                client = genai.Client(api_key=settings.google_generative_ai_api_key)
                active_model = target_model
                while round_count < 3:
                    round_count += 1
                    response, active_model = await self._call_gemini_with_fallback(
                        client=client,
                        preferred_model=active_model,
                        contents=contents,
                        config=config,
                    )
                    plan_model_used = active_model
                    _record_gemini_usage(response)

                    if not response.candidates or not response.candidates[0].content:
                        break

                    candidate = response.candidates[0].content
                    contents.append(candidate)

                    if not response.function_calls:
                        final_text = response.text or ""
                        break

                    tool_responses: list[types.Part] = []
                    for fc in response.function_calls:
                        args = fc.args or {}
                        norm_name = fc.name.lower().replace("_", "")
                        if norm_name == "listdirectory":
                            res = await asyncio.to_thread(github.list_directory, path=args.get("path", ""))
                            await _emit_log("list_directory", {"path": args.get("path", "")}, f"Listed {len(res)} items")
                        elif norm_name == "readfile":
                            fp = args.get("file_path", "") or args.get("filePath", "")
                            res = await asyncio.to_thread(
                                github.read_file,
                                file_path=fp,
                                start_line=args.get("start_line") or args.get("startLine"),
                                end_line=args.get("end_line") or args.get("endLine"),
                            )
                            await _emit_log("read_file", {"file_path": fp}, f"Read {fp}")
                        elif norm_name == "searchcode":
                            q = args.get("query", "")
                            res = await asyncio.to_thread(github.search_code, query=q)
                            await _emit_log("search_code", {"query": q}, f"Found {len(res)} matches")
                        else:
                            res = {"error": f"Unknown tool: {fc.name}"}

                        tool_responses.append(
                            types.Part.from_function_response(name=fc.name, response={"result": res})
                        )
                    contents.append(types.Content(role="user", parts=tool_responses))

                if not final_text:
                    # Force synthesis round if rounds exhausted
                    synth_resp, active_model = await self._call_gemini_with_fallback(
                        client=client,
                        preferred_model=active_model,
                        contents=contents + [types.Content(role="user", parts=[types.Part.from_text(text="Formulasikan JSON Standard Plan sekarang.")])],
                        config=types.GenerateContentConfig(
                            temperature=0.0,
                            system_instruction=full_system_instruction + SINGLE_TURN_JSON_DIRECTIVE,
                            response_mime_type="application/json",
                        ),
                    )
                    plan_model_used = active_model
                    _record_gemini_usage(synth_resp)
                    final_text = synth_resp.text or ""

                plan_dict = self._parse_json_plan(final_text, task.id)

            plan = StandardPlan(**plan_dict)
            if plan.decision_matrix is not None:
                plan.decision_matrix = compute_decision_matrix(plan.decision_matrix)
        except Exception as e:
            plan = None
            secondary_err: Exception | None = None
            if is_compat_target and getattr(settings, "google_generative_ai_api_key", None):
                try:
                    logger.info("PlanGenerator: Falling back from OpenAI-compatible '%s' to Gemini", target_model)
                    fallback_client = genai.Client(api_key=settings.google_generative_ai_api_key)
                    synth_resp, fallback_model_used = await asyncio.wait_for(
                        self._call_gemini_with_fallback(
                            client=fallback_client,
                            preferred_model="gemini-flash-latest",
                            contents=contents,
                            config=types.GenerateContentConfig(
                                temperature=0.0,
                                system_instruction=full_system_instruction + SINGLE_TURN_JSON_DIRECTIVE,
                                response_mime_type="application/json",
                            ),
                        ),
                        timeout=45.0,
                    )
                    plan_model_used = fallback_model_used
                    _record_gemini_usage(synth_resp)
                    plan = StandardPlan(**self._parse_json_plan(synth_resp.text or "", task.id))
                    if plan.decision_matrix is not None:
                        plan.decision_matrix = compute_decision_matrix(plan.decision_matrix)
                except Exception as gemini_err:
                    secondary_err = gemini_err
                    logger.warning("Gemini plan fallback after OpenAI-compatible failure also failed: %s", gemini_err)
            elif not is_compat_target and compat_key:
                try:
                    logger.info("PlanGenerator: Falling back from Gemini to OpenAI-compatible '%s'", compat_default_model)
                    compat_text = await call_openai_compatible_chat(
                        api_key=compat_key,
                        base_url=compat_base_url,
                        model=compat_default_model,
                        system_instruction=full_system_instruction,
                        user_prompt=user_content,
                        temperature=0.0,
                        json_mode=True,
                        usage_out=token_usage,
                    )
                    plan_model_used = compat_default_model
                    plan = StandardPlan(**self._parse_json_plan(compat_text, task.id))
                    if plan.decision_matrix is not None:
                        plan.decision_matrix = compute_decision_matrix(plan.decision_matrix)
                except Exception as compat_err:
                    secondary_err = compat_err
                    logger.warning("OpenAI-compatible plan fallback also failed: %s", compat_err)

            if plan is None:
                diag_reason = f"Primary ({target_model}): {str(e)[:180]}"
                if secondary_err is not None:
                    diag_reason += f" | Secondary fallback: {str(secondary_err)[:180]}"
                logger.warning("AI Plan generation unavailable or failed (%s). Activating deterministic architectural plan fallback.", diag_reason)
                await _emit_log(
                    "gemini_fallback",
                    {"error": diag_reason[:350]},
                    f"AI Plan generation failed ({diag_reason[:350]}). Activated fallback plan.",
                )
                plan = self._generate_contextual_fallback_plan(
                    task,
                    language,
                    repo_files=repo_files,
                    fallback_reason=diag_reason,
                )

        # Attach token usage & model metadata to plan and emit KPI-compatible metric log
        plan.prompt_tokens = token_usage["prompt_tokens"]
        plan.completion_tokens = token_usage["completion_tokens"]
        plan.total_tokens = token_usage["total_tokens"]
        if plan_model_used and not plan.is_fallback:
            plan.model_used = plan_model_used

        if plan.total_tokens > 0:
            await _emit_log(
                "token_usage_metrics",
                {
                    "phase": "plan_generation",
                    "model": plan.model_used or target_model,
                    "prompt_tokens": plan.prompt_tokens,
                    "completion_tokens": plan.completion_tokens,
                    "total_tokens": plan.total_tokens,
                },
                (
                    f"Model: {plan.model_used or target_model} | "
                    f"Prompt Tokens: {plan.prompt_tokens}, "
                    f"Completion Tokens: {plan.completion_tokens}, "
                    f"Total Tokens: {plan.total_tokens}"
                ),
            )

        # Save to database
        db.save_plan(plan)
        await _emit_log(
            "pm_plan",
            {"recommendation": plan.recommendation, "options": [o.id for o in plan.options]},
            f"PM formulated 3-option Standard Plan (Recommended: {plan.recommendation}).",
        )
        updated_task = db.update_task_status(task.id, TaskStatus.PLAN_READY) or task
        await task_event_bus.publish(task.id, "status", {"status": TaskStatus.PLAN_READY.value})
        await task_event_bus.publish(task.id, "plan_ready", plan.model_dump(mode="json"))

        try:
            await notifier.send_plan_ready_alert(
                task_id=task.id,
                title=task.title,
                repo_full_name=task.repo_full_name,
                recommendation=plan.recommendation,
                options_count=len(plan.options),
            )
        except Exception as notify_err:
            logger.warning("PlanGenerator: Discord notification failed (non-blocking): %s", notify_err)

        logger.info("PlanGenerator: Successfully generated StandardPlan for task id=%s", task.id)
        return updated_task, plan

    async def _call_gemini_with_fallback(
        self,
        client: genai.Client,
        preferred_model: str,
        contents: list[types.Content],
        config: types.GenerateContentConfig,
    ) -> tuple[Any, str]:
        """Call Gemini generate_content with fallback models and brief retry on 429/503/404."""
        models_to_try = [preferred_model] + [
            m for m in GeminiEngine.FALLBACK_MODELS if m != preferred_model
        ]
        last_error: Exception | None = None

        for attempt in range(2):
            for candidate in models_to_try:
                try:
                    resp = await asyncio.to_thread(
                        client.models.generate_content,
                        model=candidate,
                        contents=contents,
                        config=config,
                    )
                    if candidate != preferred_model:
                        logger.info("PlanGenerator: Switched to fallback model '%s'", candidate)
                    return resp, candidate
                except Exception as err:
                    err_str = str(err)
                    if any(code in err_str for code in ["429", "RESOURCE_EXHAUSTED", "Quota exceeded", "503", "404", "NOT_FOUND"]):
                        logger.warning("PlanGenerator: Model '%s' failed (%s), trying next fallback...", candidate, err_str[:160])
                        last_error = err
                        continue
                    raise

            if attempt == 0 and last_error and any(x in str(last_error) for x in ["429", "RESOURCE_EXHAUSTED", "Quota exceeded"]):
                delay_match = re.search(r"retry in (\d+(?:\.\d+)?)s", str(last_error))
                retry_wait = min(float(delay_match.group(1)), 6.0) if delay_match else 3.0
                await asyncio.sleep(retry_wait)

        raise last_error or RuntimeError("All Gemini model candidates failed during planning.")

    def _generate_contextual_fallback_plan(
        self,
        task: TaskRecord,
        language: str = "id",
        repo_files: list[str] | None = None,
        fallback_reason: str | None = None,
    ) -> StandardPlan:
        """Generate high-quality contextual 7-element StandardPlan when LLM API is offline or key is invalid."""
        discovered = [f for f in (repo_files or []) if f]
        is_gopos_repo = "gopos" in task.repo_full_name.lower() or any("POSScreen.tsx" in f for f in discovered)
        is_font_or_ui = is_gopos_repo and any(kw in (task.title + " " + task.description).lower() for kw in ["font", "size", "tampilan", "ui", "lansia", "read", "teks"])

        if is_font_or_ui:
            return StandardPlan(
                task_id=task.id,
                problem_summary="Ukuran teks dan nominal pada antarmuka kasir gopos-app terlalu kecil sehingga menyulitkan pembacaan bagi pengguna lansia/operator senior.",
                knowns=[
                    "gopos-app menggunakan Tailwind CSS dan komponen React untuk antarmuka kasir.",
                    "Nominal harga dan label tombol saat ini menggunakan ukuran font standar (11px-14px) yang sulit dibaca di layar tablet atau pencahayaan terang.",
                    "Perubahan ukuran harus menjaga tata letak agar tombol bayar dan keranjang tidak terpotong (clipping)."
                ],
                unknowns=[
                    "Apakah pengguna menginginkan mode font besar secara permanen atau tombol toggle (Normal / Besar) di menu pengaturan kasir?",
                    "Berapa ukuran layar minimum perangkat kasir yang digunakan di operasional?"
                ],
                options=[
                    PlanOption(
                        id="A",
                        title="Opsi A: Penskalaan Global CSS Root (Cepat & Sederhana)",
                        steps=[
                            "Ubah base font-size di :root src/index.css dari 14px menjadi 16px.",
                            "Terapkan text-rendering: optimizeLegibility.",
                            "Uji cepat di layar kasir utama."
                        ],
                        affected_files=["src/index.css"],
                        estimated_effort="15 - 30 menit",
                        risks="Beberapa elemen dengan padding kaku mungkin sedikit tergeser pada layar beresolusi sangat kecil."
                    ),
                    PlanOption(
                        id="B",
                        title="Opsi B: Tipografi Terarah pada Layar POS (Rekomendasi Utama)",
                        steps=[
                            "Perbesar label harga dan nama produk di src/components/POSScreen.tsx (text-base -> text-lg).",
                            "Tingkatkan kontras dan ketebalan angka total belanja (text-lg -> text-2xl font-bold).",
                            "Perbesar tombol 'Bayar Sekarang' dengan padding yang lebih ramah sentuhan (touch-friendly min 48px).",
                            "Pertahankan struktur grid 3 kolom agar tetap rapi."
                        ],
                        affected_files=["src/components/POSScreen.tsx", "tailwind.config.js"],
                        estimated_effort="1 - 2 jam",
                        risks="Perlu memastikan nama produk yang sangat panjang (>30 karakter) terpotong dengan elipsis (...) yang rapi."
                    ),
                    PlanOption(
                        id="C",
                        title="Opsi C: Fitur Aksesibilitas Font Size Switcher (Komprehensif)",
                        steps=[
                            "Buat state AccessibilityContext dengan opsi ukuran: Standar (14px), Besar (18px), Ekstra Besar (22px).",
                            "Simpan preferensi kasir ke localStorage.",
                            "Sediakan tombol switch 'Mode Lansia / Teks Besar' di header kasir.",
                            "Terapkan variabel dinamis ke seluruh modul transaksi dan cetak struk."
                        ],
                        affected_files=["src/context/AccessibilityContext.tsx", "src/components/POSScreen.tsx", "src/components/Header.tsx"],
                        estimated_effort="3 - 4 jam",
                        risks="Waktu implementasi lebih lama dan membutuhkan pengujian regresi di seluruh alur transaksi."
                    )
                ],
                impact=ImpactAssessment(
                    functionality="Meningkatkan kecepatan entri kasir dan mengurangi kesalahan input nominal pembayaran oleh operator lansia.",
                    data_integrity="Aman 100%. Tidak ada perubahan pada skema database transaksi maupun API backend.",
                    performance="Beban render nol (0 impact). Hanya memodifikasi utility class CSS.",
                    security="Tidak menyentuh modul autentikasi atau token otorisasi pembayaran."
                ),
                recommendation="Option B",
                recommendation_reason="Opsi B memberikan perbaikan visual yang paling berdampak langsung pada titik-titik krusial kasir (harga, nama barang, total bayar) tanpa risiko merusak halaman lainnya.",
                test_suggestions=[
                    "Uji responsivitas pada layar tablet 10 inci dan layar kasir 14 inci.",
                    "Uji input nama produk panjang untuk memastikan teks otomatis melipat rapi (line wrap) atau elipsis.",
                    "Uji visibilitas total angka nominal hingga 9 digit (misal: Rp 150.000.000)."
                ],
                questions_for_owner=[
                    "Apakah Anda lebih menyukai Opsi B (langsung terapkan ukuran yang ramah) atau Opsi C (pengguna bisa memilih ukuran font sendiri di pengaturan)?",
                    "Apakah warna kontras teks nominal ingin diubah menjadi warna gelap pekat (#0f172a) untuk keterbacaan maksimal?"
                ],
                is_fallback=True,
                fallback_reason=fallback_reason,
            )

        # Generic repo-aware architectural fallback
        primary_file = discovered[0] if discovered else "src/App.tsx"
        secondary_file = discovered[1] if len(discovered) > 1 else primary_file
        tertiary_file = discovered[2] if len(discovered) > 2 else secondary_file

        opt_a_files = [primary_file]
        opt_b_files = list(dict.fromkeys([primary_file, secondary_file]))
        opt_c_files = list(dict.fromkeys([primary_file, secondary_file, tertiary_file]))

        return StandardPlan(
            task_id=task.id,
            problem_summary=f"Analisis arsitektur dan perbaikan untuk tugas: '{task.title}' pada repositori {task.repo_full_name}.",
            knowns=[
                f"Konteks tugas: {task.description[:120]}...",
                f"Berkas terdeteksi di repositori: {', '.join(opt_c_files)}."
            ],
            unknowns=["Konfirmasi pemilik terkait batas lingkup perubahan."],
            options=[
                PlanOption(
                    id="A",
                    title="Opsi A: Perbaikan Minimalis & Tertarget",
                    steps=[f"Terapkan perbaikan langsung pada {opt_a_files[0]}.", "Validasi fungsi utama."],
                    affected_files=opt_a_files,
                    estimated_effort="30 menit",
                    risks="Cakupan terbatas hanya pada kasus yang terdeteksi."
                ),
                PlanOption(
                    id="B",
                    title="Opsi B: Solusi Standar Terbaik (Rekomendasi)",
                    steps=[
                        f"Perbaiki logika utama pada {opt_b_files[0]}.",
                        f"Tambahkan validasi defensif dan sinkronisasi pada {', '.join(opt_b_files)}.",
                    ],
                    affected_files=opt_b_files,
                    estimated_effort="1 - 2 jam",
                    risks="Risiko minimal dengan uji coba terisolasi."
                ),
                PlanOption(
                    id="C",
                    title="Opsi C: Refaktor Menyeluruh",
                    steps=[f"Restrukturisasi {', '.join(opt_c_files)} agar modular dan mudah diuji di masa depan."],
                    affected_files=opt_c_files,
                    estimated_effort="3 - 4 jam",
                    risks="Memerlukan waktu pengujian lebih luas."
                )
            ],
            impact=ImpactAssessment(
                functionality="Meningkatkan kestabilan fungsionalitas inti sesuai kebutuhan tugas.",
                data_integrity="Aman, menjaga konsistensi state dan penyimpanan data.",
                performance="Optimal tanpa degradasi performa signifikan.",
                security="Mematuhi standar keamanan dan sanitasi aplikasi."
            ),
            recommendation="Option B",
            recommendation_reason="Solusi seimbang antara kecepatan pengerjaan dan ketahanan kode jangka panjang.",
            test_suggestions=["Uji fungsionalitas utama", "Uji regresi pada komponen terkait"],
            questions_for_owner=["Apakah ada dependensi pihak ketiga tambahan yang perlu diperhatikan?"],
            critical_questions=[
                CriticalQuestion(
                    category="business_rule",
                    question="Apakah perubahan ini berlaku untuk semua pengguna/role atau hanya segmen tertentu?",
                    why_it_matters="Menghindari perubahan perilaku pada alur pengguna lain yang tidak diminta.",
                    if_ignored_risk="Fitur eksisting bisa berubah bagi seluruh user dan memicu komplain operasional.",
                ),
                CriticalQuestion(
                    category="edge_case",
                    question="Bagaimana perilaku sistem jika data input kosong, duplikat, atau transaksi dibatalkan di tengah jalan?",
                    why_it_matters="Menentukan batas validasi dan fallback sebelum menulis kode.",
                    if_ignored_risk="Error runtime di produksi atau data tidak konsisten.",
                ),
                CriticalQuestion(
                    category="data_migration",
                    question="Apakah data lama di database perlu dimigrasi atau tetap kompatibel dengan skema sekarang?",
                    why_it_matters="Perubahan skema tanpa strategi migrasi bisa memutus riwayat transaksi lama.",
                    if_ignored_risk="Downtime atau kegagalan membaca data historis.",
                ),
            ],
            business_process_flow=[
                BusinessFlowStep(
                    step_number=1,
                    actor="Pengguna / Stakeholder",
                    action=f"Memicu alur utama terkait '{task.title}'.",
                    data_touched="Input permintaan & state antarmuka",
                    code_ref=primary_file,
                ),
                BusinessFlowStep(
                    step_number=2,
                    actor="Aplikasi / Service Layer",
                    action="Memproses validasi aturan bisnis dan menyinkronkan data.",
                    data_touched="Logika bisnis & penyimpanan data",
                    code_ref=secondary_file,
                ),
            ],
            blast_radius=[
                BlastRadiusItem(
                    component=primary_file,
                    impact_type="business_logic",
                    severity="high",
                    reason="Titik masuk utama perubahan yang berpotensi memengaruhi alur pengguna terkait.",
                    code_ref=primary_file,
                ),
                BlastRadiusItem(
                    component=secondary_file,
                    impact_type="api",
                    severity="medium",
                    reason="Komponen pendukung yang berinteraksi langsung dengan modul utama.",
                    code_ref=secondary_file,
                ),
            ],
            gap_analysis=[
                GapAnalysisItem(
                    area="Cakupan Fungsional",
                    current_state=f"Implementasi saat ini pada {primary_file} belum mengakomodasi kebutuhan baru secara penuh.",
                    target_state=task.description[:140],
                    gap_description="Diperlukan penyesuaian logika, validasi, dan pengujian regresi.",
                    severity="high",
                    effort="Medium",
                    evidence=primary_file,
                ),
            ],
            decision_matrix=compute_decision_matrix(
                DecisionMatrix(
                    criteria=[
                        DecisionCriterion(name="Kecepatan / Effort", weight=3),
                        DecisionCriterion(name="Risiko Regresi Rendah", weight=5),
                        DecisionCriterion(name="Maintainability", weight=4),
                        DecisionCriterion(name="Keamanan & Data", weight=5),
                    ],
                    rows=[
                        DecisionMatrixRow(
                            option_id="A",
                            scores={"Kecepatan / Effort": 5, "Risiko Regresi Rendah": 3, "Maintainability": 2, "Keamanan & Data": 3},
                            pros="Sangat cepat diterapkan",
                            cons="Rentan tech debt & cakupan terbatas",
                        ),
                        DecisionMatrixRow(
                            option_id="B",
                            scores={"Kecepatan / Effort": 4, "Risiko Regresi Rendah": 5, "Maintainability": 4, "Keamanan & Data": 5},
                            pros="Seimbang, aman, dan terstruktur",
                            cons="Butuh effort menengah",
                        ),
                        DecisionMatrixRow(
                            option_id="C",
                            scores={"Kecepatan / Effort": 2, "Risiko Regresi Rendah": 3, "Maintainability": 5, "Keamanan & Data": 5},
                            pros="Fondasi jangka panjang paling kuat",
                            cons="Effort tinggi dan blast radius lebih luas",
                        ),
                    ],
                )
            ),
            is_fallback=True,
            fallback_reason=fallback_reason,
        )

    @staticmethod
    def _unwrap_plan_dict(parsed: Any) -> dict[str, Any] | None:
        """Return a dict containing StandardPlan keys, unwrapping common wrapper objects."""
        if isinstance(parsed, dict):
            if "problem_summary" in parsed or "options" in parsed:
                return parsed
            for key in ("plan", "standard_plan", "StandardPlan", "data", "result", "response", "output"):
                inner = parsed.get(key)
                if isinstance(inner, dict) and ("problem_summary" in inner or "options" in inner):
                    return inner
        elif isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, dict) and ("problem_summary" in item or "options" in item):
                    return item
        return None

    def _parse_json_plan(self, text: str, task_id: str) -> dict[str, Any]:
        """Safely extract JSON object conforming to StandardPlan, stripping reasoning blocks."""
        # Strip reasoning/thought blocks emitted by models like DeepSeek R1/V4
        cleaned = re.sub(r"<think>[\s\S]*?</think>", "", text or "", flags=re.IGNORECASE).strip()

        candidates: list[str] = []
        # Prefer the last fenced JSON block if multiple exist
        fenced_matches = re.findall(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned)
        for m in reversed(fenced_matches):
            if m.strip():
                candidates.append(m.strip())

        # Extract balanced JSON objects using raw_decode from '{' positions
        decoder = json.JSONDecoder()
        brace_positions = [i for i, ch in enumerate(cleaned) if ch == "{"]
        for pos in brace_positions[:12]:
            try:
                obj, _ = decoder.raw_decode(cleaned[pos:])
                if isinstance(obj, dict):
                    unwrapped = self._unwrap_plan_dict(obj)
                    if unwrapped is not None:
                        unwrapped["task_id"] = task_id
                        return unwrapped
            except json.JSONDecodeError:
                pass

        # Fallback: outermost brace slice & full cleaned text
        brace_match = re.search(r"(\{[\s\S]*\})", cleaned)
        if brace_match:
            candidates.append(brace_match.group(1).strip())
        if cleaned:
            candidates.append(cleaned)

        data: dict[str, Any] | None = None
        last_err: Exception | None = None
        rejection_reason: str | None = None
        for cand in candidates:
            for attempt_str in (cand, re.sub(r",\s*([}\]])", r"\1", cand)):
                try:
                    parsed = json.loads(attempt_str)
                    unwrapped = self._unwrap_plan_dict(parsed)
                    if unwrapped is not None:
                        data = unwrapped
                        break
                    if isinstance(parsed, dict):
                        rejection_reason = f"JSON missing required keys 'problem_summary'/'options' (got keys: {list(parsed.keys())[:6]})"
                    else:
                        rejection_reason = f"expected JSON object, got {type(parsed).__name__}"
                except json.JSONDecodeError as err:
                    last_err = err
            if data is not None:
                break

        if data is None:
            if not cleaned:
                detail = "empty response"
            elif rejection_reason:
                detail = rejection_reason
            elif last_err is not None:
                detail = str(last_err)
            else:
                detail = "no JSON object found in response"
            logger.warning(
                "PlanGenerator: Failed to parse AI plan JSON (%s). Preview: %s",
                detail,
                cleaned[:240],
            )
            raise ValueError(f"AI returned invalid JSON for StandardPlan: {detail}")

        data["task_id"] = task_id
        return data


plan_generator_use_case = PlanGeneratorUseCase()

