from __future__ import annotations

"""
Deliberation Engine (Phase 3 + Role Skills & Brainstorm Upgrade).

Provides:
1. Multi-turn direct chat with a specific role (PM, Developer, QA) with
   conversation history, StandardPlan (Options A/B/C), and Episodic Memory.
2. Structured 3-round interactive brainstorm meeting (PM -> Dev -> QA -> PM synthesis)
   with optional custom Owner topic and dynamic, task-grounded fallback.
"""

import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional
from pydantic import BaseModel, Field

from google import genai
from google.genai import types

from app.domain.plan import StandardPlan
from app.infrastructure.ai.roles import TeamRole, get_role_instruction, get_role_skills

logger = logging.getLogger(__name__)


class RoleChatMessage(BaseModel):
    role: TeamRole
    message: str
    skills_used: List[str] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MeetingTurn(BaseModel):
    role: TeamRole
    speaker_name: str
    round_number: int
    statement: str


class MeetingSummary(BaseModel):
    task_id: str
    topic: str
    turns: List[MeetingTurn]
    consensus_summary: str
    recommended_action: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DeliberationEngine:
    """Manages skill-driven role chat and 3-round brainstorm meetings."""

    def __init__(self, model_name: str = "gemini-flash-latest") -> None:
        self.model_name = model_name

    @staticmethod
    def _format_plan_context(plan: Optional[StandardPlan], plan_summary: Optional[str]) -> str:
        if not plan:
            return f"Plan Summary: {plan_summary or 'Belum ada StandardPlan yang dibuat.'}"
        options_text = "\n".join(
            f"  - Option {opt.id} ({opt.title}) | Effort: {opt.estimated_effort} | "
            f"Files: {', '.join(opt.affected_files) or 'TBD'} | Risks: {opt.risks}"
            for opt in plan.options
        )
        return (
            f"Problem Summary: {plan.problem_summary}\n"
            f"Recommendation: {plan.recommendation} — {plan.recommendation_reason}\n"
            f"Options:\n{options_text}\n"
            f"QA Test Suggestions: {', '.join(plan.test_suggestions[:4]) or 'None'}"
        )

    @staticmethod
    def _format_history(history: Optional[List[Dict[str, str]]]) -> str:
        if not history:
            return ""
        recent = history[-8:]
        lines = [
            f"- {item.get('sender', 'user')}: {item.get('text', '').strip()}"
            for item in recent
            if item.get("text")
        ]
        return "\n".join(lines)

    async def chat_with_role(
        self,
        task_id: str,
        role: TeamRole | str,
        user_message: str,
        task_title: str,
        task_description: str,
        plan_summary: Optional[str],
        api_key: str,
        language: str = "id",
        history: Optional[List[Dict[str, str]]] = None,
        plan: Optional[StandardPlan] = None,
        episodic_memories: Optional[List[str]] = None,
    ) -> RoleChatMessage:
        """
        Multi-turn brainstorm chat with a specific virtual team role (PM, Developer, or QA),
        grounded in task details, StandardPlan options, conversation history, and Episodic Memory.
        """
        role_enum = TeamRole(role) if isinstance(role, str) else role
        sys_inst = get_role_instruction(role_enum)
        skills = get_role_skills(role_enum)

        lang_instruction = (
            "\n\nLanguage Directive: Respond in natural, collaborative Bahasa Indonesia. "
            "Brainstorm concretely with the owner: reference specific files, options, trade-offs, and prior turns."
            if language == "id"
            else "\n\nLanguage Directive: Respond in clear, collaborative English. "
            "Brainstorm concretely with the owner: reference specific files, options, trade-offs, and prior turns."
        )

        plan_ctx = self._format_plan_context(plan, plan_summary)
        history_ctx = self._format_history(history)
        memory_ctx = (
            "\nEpisodic Memory (Owner Preferences):\n" + "\n".join(f"- {m}" for m in episodic_memories)
            if episodic_memories
            else ""
        )

        context_prompt = (
            f"Task Context:\n"
            f"- Task Title: {task_title}\n"
            f"- Description: {task_description[:600]}\n"
            f"{plan_ctx}\n"
            f"{memory_ctx}\n"
        )
        if history_ctx:
            context_prompt += f"\nRecent Discussion History:\n{history_ctx}\n"

        context_prompt += (
            f"\nProject Owner's New Message:\n\"{user_message}\"\n\n"
            f"Apply your {role_enum.value.upper()} skills ({', '.join(skills)}) to brainstorm, "
            f"offer concrete ideas/trade-offs, and ask 1 sharp follow-up question if helpful."
        )

        try:
            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model=self.model_name,
                contents=[types.Content(role="user", parts=[types.Part.from_text(text=context_prompt)])],
                config=types.GenerateContentConfig(
                    temperature=0.4,
                    system_instruction=sys_inst + lang_instruction,
                ),
            )
            reply_text = (response.text or "").strip()
            if not reply_text:
                raise ValueError("Empty response from Gemini")
            return RoleChatMessage(role=role_enum, message=reply_text, skills_used=skills)
        except Exception as e:
            logger.warning("Gemini chat_with_role unavailable (%s). Trying OpenAI-compatible fallback.", e)
            try:
                from app.config import get_settings
                from app.infrastructure.ai.openrouter_engine import call_openai_compatible_chat

                s = get_settings()
                compat_key = getattr(s, "openai_compatible_api_key", None)
                if compat_key:
                    compat_text = await call_openai_compatible_chat(
                        api_key=compat_key,
                        base_url=getattr(s, "openai_compatible_base_url", None),
                        model=getattr(s, "openai_compatible_model", "deepseek-v4.1-flash"),
                        system_instruction=sys_inst + lang_instruction,
                        user_prompt=context_prompt,
                        temperature=0.4,
                        max_tokens=1500,
                        json_mode=False,
                    )
                    if compat_text and compat_text.strip():
                        return RoleChatMessage(role=role_enum, message=compat_text.strip(), skills_used=skills)
            except Exception as compat_err:
                logger.warning("OpenAI-compatible chat_with_role fallback also failed (%s).", compat_err)

            reply_text = self._fallback_chat_reply(
                role=role_enum,
                user_msg=user_message,
                task_title=task_title,
                task_description=task_description,
                plan=plan,
                history=history,
                language=language,
            )
            return RoleChatMessage(role=role_enum, message=reply_text.strip(), skills_used=skills)

    def _fallback_chat_reply(
        self,
        role: TeamRole,
        user_msg: str,
        task_title: str,
        task_description: str,
        plan: Optional[StandardPlan],
        history: Optional[List[Dict[str, str]]],
        language: str,
    ) -> str:
        """Dynamic, task-grounded brainstorm fallback (no hardcoded repo names)."""
        msg_lower = user_msg.lower()
        affected_files = []
        rec_option = plan.recommendation if plan else "Opsi B"
        opt_summary = ""
        if plan and plan.options:
            for opt in plan.options:
                affected_files.extend(opt.affected_files)
            opt_summary = "; ".join(f"Opsi {o.id}: {o.title} ({o.estimated_effort})" for o in plan.options)
        files_str = ", ".join(list(dict.fromkeys(affected_files))[:4]) or "modul terkait pada task"
        follow_up_note = (
            f"Melanjutkan diskusi kita sebelumnya ({len(history)} pesan), "
            if history
            else ""
        )

        if any(w in msg_lower for w in ["berapa lama", "kapan", "estimasi", "waktu", "effort", "durasi"]):
            if role == TeamRole.PM:
                return (
                    f"{follow_up_note}untuk '{task_title}', estimasi bergantung pada opsi yang dipilih"
                    f"{f' ({opt_summary})' if opt_summary else ''}. "
                    f"Rekomendasi saat ini adalah **{rec_option}** agar keseimbangan kecepatan dan kualitas terjaga. "
                    "Apakah ada tenggat rilis khusus yang perlu kita prioritaskan?"
                )
            if role == TeamRole.DEVELOPER:
                return (
                    f"{follow_up_note}cakupan teknis '{task_title}' menyentuh `{files_str}`. "
                    "Implementasi + validasi AST lokal diperkirakan membutuhkan 1 siklus kerja ringkas, "
                    "tergantung kompleksitas dependensi antar-modulnya. Bagian mana yang ingin kita sederhanakan dulu?"
                )
            return (
                f"{follow_up_note}dari sisi QA untuk '{task_title}', verifikasi regresi dan edge-case pada `{files_str}` "
                "membutuhkan pengujian unit + skenario batas input. Apakah ada alur kritis lain yang wajib masuk daftar uji?"
            )

        if any(w in msg_lower for w in ["risiko", "bahaya", "efek", "bug", "rusak", "aman", "regresi", "dampak"]):
            risk_hint = plan.impact.functionality if plan else task_description[:160]
            if role == TeamRole.PM:
                return (
                    f"{follow_up_note}dampak produk untuk '{task_title}': {risk_hint}. "
                    f"Dengan memilih **{rec_option}**, kita membatasi perubahan agar tidak melebar ke fitur lain. "
                    "Apakah ada perilaku pengguna yang tidak boleh berubah sama sekali?"
                )
            if role == TeamRole.DEVELOPER:
                return (
                    f"{follow_up_note}risiko teknis utama ada pada `{files_str}`. "
                    "Mitigasinya adalah menjaga perubahan tetap modular, memvalidasi input, dan memastikan *blast radius* minimal. "
                    "Mau kita bedah opsi implementasi yang paling aman?"
                )
            return (
                f"{follow_up_note}sebagai QA, saya mewaspadai regresi pada `{files_str}` serta kondisi batas (null/empty/error state). "
                + (f"Saran uji saat ini: {', '.join(plan.test_suggestions[:2])}. " if plan and plan.test_suggestions else "")
                + "Skenario kegagalan mana yang paling Anda khawatirkan?"
            )

        if any(w in msg_lower for w in ["opsi", "rekomendasi", "pilih", "saran", "banding", "trade", "opsi a", "opsi b", "opsi c"]):
            if role == TeamRole.PM:
                return (
                    f"{follow_up_note}perbandingan untuk '{task_title}': {opt_summary or 'Opsi A (cepat), Opsi B (seimbang), Opsi C (refactor menyeluruh)'}. "
                    f"Saya condong ke **{rec_option}** karena rasio nilai pengguna dan risikonya paling optimal. "
                    "Anda lebih condong ke kecepatan (Opsi A) atau ketahanan jangka panjang (Opsi B/C)?"
                )
            if role == TeamRole.DEVELOPER:
                return (
                    f"{follow_up_note}secara arsitektur di `{files_str}`, Opsi A paling sedikit menyentuh kode, "
                    "sedangkan Opsi B memberi struktur yang lebih bersih tanpa refactor besar. "
                    "Kalau ada batasan teknis tertentu di repo, beri tahu agar saya sesuaikan."
                )
            return (
                f"{follow_up_note}dari sudut pandang QA, Opsi A rawan menyisakan utang uji, sedangkan **{rec_option}** "
                "lebih mudah diverifikasi dengan unit test terisolasi. Apakah kita perlu menambah cakupan test khusus?"
            )

        # General brainstorm response grounded in task & role skills
        if role == TeamRole.PM:
            return (
                f"{follow_up_note}terkait ide/pertanyaan Anda (\"{user_msg}\") untuk '{task_title}': "
                "dari sisi prioritas produk dan pengalaman pengguna, kita perlu memastikan solusi langsung menjawab akar masalah "
                f"({task_description[:140]}...). Bagaimana menurut Anda jika kita kunci kriteria suksesnya dulu sebelum memilih opsi?"
            )
        if role == TeamRole.DEVELOPER:
            return (
                f"{follow_up_note}menanggapi \"{user_msg}\" untuk '{task_title}': "
                f"fokus teknis saya ada pada `{files_str}` agar perubahan tetap modular dan mudah diuji. "
                "Apakah ada pola kode atau library tertentu di repo yang ingin Anda pertahankan?"
            )
        return (
            f"{follow_up_note}menanggapi \"{user_msg}\" dari sisi QA untuk '{task_title}': "
            f"saya akan mengaudit edge-case, keamanan/sanitasi, dan potensi regresi di `{files_str}`. "
            "Apakah ada skenario pengguna spesifik yang sering gagal di lapangan?"
        )

    async def conduct_meeting(
        self,
        task_id: str,
        task_title: str,
        task_description: str,
        plan_summary: Optional[str],
        api_key: str,
        language: str = "id",
        topic: Optional[str] = None,
        plan: Optional[StandardPlan] = None,
        episodic_memories: Optional[List[str]] = None,
    ) -> MeetingSummary:
        """
        Conduct an interactive 3-round brainstorm meeting:
        Round 1: PM frames scope, user impact & compares Options A/B/C around the topic
        Round 2: Developer challenges/refines technical approach, files & blast radius
        Round 3: QA stress-tests edge cases, security & regression strategy
        Synthesis: PM compiles actionable consensus & open trade-offs for Owner
        """
        effective_topic = (topic or "").strip() or task_title
        plan_ctx = self._format_plan_context(plan, plan_summary)
        memory_ctx = (
            "\nEpisodic Memory:\n" + "\n".join(f"- {m}" for m in episodic_memories)
            if episodic_memories
            else ""
        )

        try:
            client = genai.Client(api_key=api_key)
            turns: List[MeetingTurn] = []
            conversation_context: List[str] = [
                f"Task: {task_title}\nFocus Topic: {effective_topic}\nDescription: {task_description[:700]}\n{plan_ctx}{memory_ctx}"
            ]

            lang_instruction = (
                "\nLanguage: Bahasa Indonesia. Maksimal 2 paragraf tajam, langsung berargumen & menyebut detail teknis/opsi nyata."
                if language == "id"
                else "\nLanguage: English. Max 2 sharp paragraphs, debating real options and technical details."
            )

            # Round 1: PM
            pm_prompt = (
                "\n\n".join(conversation_context)
                + f"\n\n[Round 1 - PM Brainstorm]: Frame the user/business impact for '{effective_topic}' and state which option (A/B/C) you favor and why."
            )
            pm_resp = client.models.generate_content(
                model=self.model_name,
                contents=[types.Content(role="user", parts=[types.Part.from_text(text=pm_prompt)])],
                config=types.GenerateContentConfig(
                    temperature=0.4,
                    system_instruction=get_role_instruction(TeamRole.PM) + lang_instruction,
                ),
            )
            pm_text = (pm_resp.text or "").strip()
            turns.append(MeetingTurn(role=TeamRole.PM, speaker_name="Product Manager (PM)", round_number=1, statement=pm_text))
            conversation_context.append(f"PM: {pm_text}")

            # Round 2: Developer
            dev_prompt = (
                "\n\n".join(conversation_context)
                + "\n\n[Round 2 - Developer Brainstorm]: Respond directly to the PM. Analyze affected files, architectural trade-offs, and push back or refine if needed."
            )
            dev_resp = client.models.generate_content(
                model=self.model_name,
                contents=[types.Content(role="user", parts=[types.Part.from_text(text=dev_prompt)])],
                config=types.GenerateContentConfig(
                    temperature=0.4,
                    system_instruction=get_role_instruction(TeamRole.DEVELOPER) + lang_instruction,
                ),
            )
            dev_text = (dev_resp.text or "").strip()
            turns.append(MeetingTurn(role=TeamRole.DEVELOPER, speaker_name="Lead Developer", round_number=2, statement=dev_text))
            conversation_context.append(f"Developer: {dev_text}")

            # Round 3: QA
            qa_prompt = (
                "\n\n".join(conversation_context)
                + "\n\n[Round 3 - QA Brainstorm]: Stress-test the Developer's proposal. Point out failure modes, edge cases, security checks, and concrete tests."
            )
            qa_resp = client.models.generate_content(
                model=self.model_name,
                contents=[types.Content(role="user", parts=[types.Part.from_text(text=qa_prompt)])],
                config=types.GenerateContentConfig(
                    temperature=0.4,
                    system_instruction=get_role_instruction(TeamRole.QA) + lang_instruction,
                ),
            )
            qa_text = (qa_resp.text or "").strip()
            turns.append(MeetingTurn(role=TeamRole.QA, speaker_name="QA Engineer", round_number=3, statement=qa_text))
            conversation_context.append(f"QA: {qa_text}")

            # Synthesis Round
            synth_prompt = (
                "\n\n".join(conversation_context)
                + "\n\n[Final Synthesis]: Summarize key agreements, remaining trade-offs, and 1 concrete next action for the Owner."
            )
            synth_resp = client.models.generate_content(
                model=self.model_name,
                contents=[types.Content(role="user", parts=[types.Part.from_text(text=synth_prompt)])],
                config=types.GenerateContentConfig(
                    temperature=0.3,
                    system_instruction=get_role_instruction(TeamRole.PM) + lang_instruction,
                ),
            )
            synth_text = (synth_resp.text or "").strip()

            return MeetingSummary(
                task_id=task_id,
                topic=effective_topic,
                turns=turns,
                consensus_summary=synth_text,
                recommended_action="Lanjutkan brainstorming di chat per role atau setujui opsi di Papan Kendali.",
            )
        except Exception as e:
            logger.warning("Gemini conduct_meeting unavailable (%s). Using task-grounded meeting fallback.", e)
            return self._fallback_meeting_summary(
                task_id=task_id,
                topic=effective_topic,
                task_title=task_title,
                description=task_description,
                plan_summary=plan_summary,
                plan=plan,
            )

    def _fallback_meeting_summary(
        self,
        task_id: str,
        topic: str,
        task_title: str,
        description: str,
        plan_summary: Optional[str],
        plan: Optional[StandardPlan],
    ) -> MeetingSummary:
        """Dynamic, task-grounded 3-round brainstorm fallback (zero hardcoded repo names)."""
        rec_opt = plan.recommendation if plan else "Opsi B"
        rec_reason = plan.recommendation_reason if plan else "menjaga keseimbangan antara kecepatan rilis dan kestabilan sistem."
        affected = []
        if plan and plan.options:
            for opt in plan.options:
                affected.extend(opt.affected_files)
        files_str = ", ".join(list(dict.fromkeys(affected))[:4]) or "modul terkait pada task"
        qa_tests = ", ".join(plan.test_suggestions[:3]) if plan and plan.test_suggestions else "unit test & regression check pada modul terdampak"

        turns = [
            MeetingTurn(
                role=TeamRole.PM,
                speaker_name="Product Manager (PM)",
                round_number=1,
                statement=(
                    f"Topik brainstorm: '{topic}' (Task: '{task_title}'). "
                    f"Akar masalahnya: {plan.problem_summary if plan else description[:180]}. "
                    f"Dari perspektif nilai pengguna dan RICE, saya mendorong **{rec_opt}** karena {rec_reason}"
                ),
            ),
            MeetingTurn(
                role=TeamRole.DEVELOPER,
                speaker_name="Lead Developer",
                round_number=2,
                statement=(
                    f"Menanggapi PM: secara teknis perubahan menyentuh `{files_str}`. "
                    "Kita perlu menjaga *blast radius* tetap kecil dengan fungsi modular dan tanpa mengubah kontrak API yang sudah berjalan. "
                    "Jika Owner ingin solusi lebih cepat, Opsi A bisa dipakai sementara, tetapi Opsi B jauh lebih bersih untuk pemeliharaan."
                ),
            ),
            MeetingTurn(
                role=TeamRole.QA,
                speaker_name="QA Engineer",
                round_number=3,
                statement=(
                    f"Catatan kritis QA untuk usulan Developer pada `{files_str}`: "
                    f"pastikan edge-case (input kosong, error handling, dan sanitasi data) tercakup. "
                    f"Rencana verifikasi wajib menjalankan: {qa_tests}."
                ),
            ),
        ]

        consensus = (
            f"Konsensus Tim untuk '{topic}': PM, Developer, dan QA menyarankan **{rec_opt}** pada `{files_str}` "
            f"dengan syarat cakupan uji ({qa_tests}) lolos sebelum patch diterapkan."
        )

        return MeetingSummary(
            task_id=task_id,
            topic=topic,
            turns=turns,
            consensus_summary=consensus,
            recommended_action="Gunakan tombol lanjutkan ke chat jika ingin membedah opsi lebih dalam, atau setujui opsi di Plan Viewer.",
        )


deliberation_engine = DeliberationEngine()
