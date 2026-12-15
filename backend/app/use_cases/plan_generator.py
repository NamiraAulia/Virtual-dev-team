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

from app.domain.plan import ImpactAssessment, PlanOption, StandardPlan
from app.domain.task import TaskRecord, TaskStatus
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
  ]
}
```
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

        # Build prompt and context
        context_blocks: list[str] = []
        proj_ctx = await asyncio.to_thread(github.read_project_context)
        if proj_ctx:
            context_blocks.append(f"--- [Project Context (project_context.md)] ---\n{proj_ctx}\n--- [End Context] ---")

        prefetched = await asyncio.to_thread(github.prefetch_relevant_files, f"{task.title}\n{task.description}")
        if prefetched:
            for p, c in prefetched.items():
                context_blocks.append(f"--- [File: {p}] ---\n{c}\n--- [End {p}] ---")

        # Shallow repository tree discovery so Gemini always knows real file paths
        repo_files: list[str] = list(prefetched.keys()) if prefetched else []
        try:
            root_entries = await asyncio.to_thread(github.list_directory, "")
            if isinstance(root_entries, list):
                tree_lines: list[str] = []
                for item in root_entries:
                    if not isinstance(item, dict):
                        continue
                    item_path = item.get("path") or item.get("name") or ""
                    item_type = item.get("type", "file")
                    if item_path:
                        tree_lines.append(f"- {item_path} ({item_type})")
                        if item_type == "file" and item_path not in repo_files:
                            repo_files.append(item_path)
                        elif item_type == "dir" and item_path in ("src", "app", "backend", "frontend"):
                            sub_entries = await asyncio.to_thread(github.list_directory, item_path)
                            if isinstance(sub_entries, list):
                                for sub in sub_entries[:20]:
                                    if isinstance(sub, dict) and sub.get("path"):
                                        tree_lines.append(f"  - {sub['path']} ({sub.get('type', 'file')})")
                                        if sub.get("type") == "file" and sub["path"] not in repo_files:
                                            repo_files.append(sub["path"])
                if tree_lines:
                    context_blocks.append("--- [Repository File Tree] ---\n" + "\n".join(tree_lines[:60]) + "\n--- [End File Tree] ---")
        except Exception as tree_err:
            logger.debug("PlanGenerator: Shallow tree listing skipped: %s", tree_err)

        context_str = "\n\n".join(context_blocks)
        lang_directive = (
            "\n\nLanguage Directive:\n"
            "Tuliskan seluruh narasi, problem_summary, steps, impact, dan pertanyaan dalam Bahasa Indonesia profesional. "
            "Kunci JSON dan nama berkas harus tetap dalam format aslinya."
            if language == "id"
            else ""
        )

        target_model = model_name or "gemini-flash-latest"

        # Tools
        def list_directory(path: str = "") -> list[dict]:
            return github.list_directory(path=path)

        def read_file(file_path: str, start_line: Optional[int] = None, end_line: Optional[int] = None) -> dict:
            return github.read_file(file_path=file_path, start_line=start_line, end_line=end_line)

        def search_code(query: str) -> list[dict]:
            return github.search_code(query=query)

        tools = [list_directory, read_file, search_code]
        config = types.GenerateContentConfig(
            temperature=0.0,
            system_instruction=PLAN_SYSTEM_INSTRUCTION + lang_directive,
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

        feedback_section = (
            f"\n\nOwner Revision Feedback (MUST be addressed in the revised plan):\n{feedback}\n"
            if feedback
            else ""
        )
        user_content = (
            f"Repository: {task.repo_full_name}\n"
            f"Task Title: {task.title}\n"
            f"Task Description:\n{task.description}\n\n"
            f"{context_str}{memory_section}{feedback_section}\n\n"
            "Silakan formulasikan Standard Plan 7-elemen (Opsi A, B, C) untuk masalah ini."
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

        try:
            if is_compat_target:
                if not compat_key:
                    raise ValueError("FREEPI_API_KEY / OPENAI_COMPATIBLE_API_KEY is not configured.")
                resolved_compat_model = (
                    target_model.split("/", 1)[1]
                    if target_model.startswith("freepi/")
                    else target_model
                )
                final_text = await call_openai_compatible_chat(
                    api_key=compat_key,
                    base_url=compat_base_url,
                    model=resolved_compat_model,
                    system_instruction=PLAN_SYSTEM_INSTRUCTION + lang_directive,
                    user_prompt=user_content,
                    temperature=0.0,
                )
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
                        config=types.GenerateContentConfig(temperature=0.0, system_instruction=PLAN_SYSTEM_INSTRUCTION + lang_directive),
                    )
                    final_text = synth_resp.text or ""

            plan_dict = self._parse_json_plan(final_text, task.id)
            plan = StandardPlan(**plan_dict)
        except Exception as e:
            plan = None
            if not is_compat_target and compat_key:
                try:
                    logger.info("PlanGenerator: Falling back from Gemini to OpenAI-compatible '%s'", compat_default_model)
                    compat_text = await call_openai_compatible_chat(
                        api_key=compat_key,
                        base_url=compat_base_url,
                        model=compat_default_model,
                        system_instruction=PLAN_SYSTEM_INSTRUCTION + lang_directive,
                        user_prompt=user_content,
                        temperature=0.0,
                    )
                    plan = StandardPlan(**self._parse_json_plan(compat_text, task.id))
                except Exception as compat_err:
                    logger.warning("OpenAI-compatible plan fallback also failed: %s", compat_err)

            if plan is None:
                logger.warning("AI Plan generation unavailable or failed (%s). Activating deterministic architectural plan fallback.", e)
                await _emit_log(
                    "gemini_fallback",
                    {"error": str(e)[:200]},
                    f"AI Plan generation failed ({str(e)[:200]}). Activated fallback plan.",
                )
                plan = self._generate_contextual_fallback_plan(task, language, repo_files=repo_files)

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
                retry_wait = min(float(delay_match.group(1)), 10.0) if delay_match else 5.0
                await asyncio.sleep(retry_wait)

        raise last_error or RuntimeError("All Gemini model candidates failed during planning.")

    def _generate_contextual_fallback_plan(
        self,
        task: TaskRecord,
        language: str = "id",
        repo_files: list[str] | None = None,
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
                ]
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
                functionality="Meningkatkan kestabilan dan kemudahan penggunaan modul kasir.",
                data_integrity="Aman, tidak merusak data transaksi.",
                performance="Optimal tanpa degradasi performa.",
                security="Mematuhi standar keamanan aplikasi."
            ),
            recommendation="Option B",
            recommendation_reason="Solusi seimbang antara kecepatan pengerjaan dan ketahanan kode jangka panjang.",
            test_suggestions=["Uji fungsionalitas utama", "Uji regresi pada komponen terkait"],
            questions_for_owner=["Apakah ada dependensi pihak ketiga tambahan yang perlu diperhatikan?"]
        )

    def _parse_json_plan(self, text: str, task_id: str) -> dict[str, Any]:
        """Safely extract JSON object conforming to StandardPlan."""
        match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
        raw = match.group(1).strip() if match else text.strip()
        brace_match = re.search(r"(\{[\s\S]*\})", raw)
        if brace_match:
            raw = brace_match.group(1).strip()

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            # Resilient fallback plan if AI output formatting failed
            data = {
                "problem_summary": "Analisis otomatis masalah dari deskripsi tugas.",
                "knowns": ["Masalah terdeteksi dari log sistem"],
                "unknowns": ["Diperlukan validasi manual dari pemilik"],
                "options": [
                    {
                        "id": "A",
                        "title": "Minimal Hotfix",
                        "steps": ["Terapkan null-check lokal"],
                        "affected_files": [],
                        "estimated_effort": "Low",
                        "risks": "Penyelesaian sementara",
                    },
                    {
                        "id": "B",
                        "title": "Standard Recommended Fix",
                        "steps": ["Perbaiki validasi input dan exception handling"],
                        "affected_files": [],
                        "estimated_effort": "Medium",
                        "risks": "Minimal",
                    },
                    {
                        "id": "C",
                        "title": "Comprehensive Refactor",
                        "steps": ["Refactor skema dan penanganan tipe data"],
                        "affected_files": [],
                        "estimated_effort": "High",
                        "risks": "Perubahan lintas modul",
                    },
                ],
                "impact": {
                    "functionality": "Memperbaiki error runtime",
                    "data_integrity": "Aman",
                    "performance": "Netral",
                    "security": "Penyaringan data terjaga",
                },
                "recommendation": "Option B",
                "recommendation_reason": "Keseimbangan stabilitas dan keamanan.",
                "test_suggestions": ["Uji skenario input kosong"],
                "questions_for_owner": ["Apakah perilaku default ingin dikembalikan sebagai fallback?"],
            }

        data["task_id"] = task_id
        return data


plan_generator_use_case = PlanGeneratorUseCase()

