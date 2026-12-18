from __future__ import annotations

"""
Discord Interactions Webhook & Slash Command Registration (2-Way Discord Integration).

Supports:
- Ed25519 signature verification (`X-Signature-Ed25519` + `X-Signature-Timestamp`)
- PING (type 1) -> PONG (type 1)
- Slash Commands (type 2): /chat, /meeting, /approve, /revisi
- Message Component Buttons (type 3): approve:<task_id>:<option>, reject:<task_id>
- Deferred responses (type 5) + async Discord Follow-up Webhook for long-running AI tasks.
"""

import json
import logging
from typing import Any, Optional

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request

from app.config import Settings, get_settings
from app.domain.task import TaskStatus
from app.infrastructure.ai.roles import TeamRole
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.github.adapter import GitHubAdapter
from app.infrastructure.security.auth import verify_api_key
from app.infrastructure.security.sanitizer import DataSanitizer
from app.use_cases.deliberation import deliberation_engine
from app.use_cases.patch_generator import PatchGeneratorUseCase
from app.use_cases.plan_generator import plan_generator_use_case
from app.use_cases.repo_scanner import repo_scanner_use_case

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])
admin_router = APIRouter(prefix="/api/v1/discord", tags=["discord"], dependencies=[Depends(verify_api_key)])

_patch_use_case = PatchGeneratorUseCase()

DISCORD_SLASH_COMMANDS: list[dict[str, Any]] = [
    {
        "name": "chat",
        "description": "Chat dengan role AI (PM, Developer, atau QA) untuk sebuah task",
        "options": [
            {
                "name": "role",
                "description": "Role agen yang ditanya",
                "type": 3,
                "required": True,
                "choices": [
                    {"name": "PM (Product Manager)", "value": "pm"},
                    {"name": "Developer", "value": "developer"},
                    {"name": "QA Reviewer", "value": "qa"},
                ],
            },
            {"name": "task_id", "description": "ID task (full UUID atau 8 karakter awal)", "type": 3, "required": True},
            {"name": "message", "description": "Pertanyaan atau instruksi Anda", "type": 3, "required": True},
        ],
    },
    {
        "name": "meeting",
        "description": "Jalankan rapat 3-putaran (PM -> Dev -> QA -> Tech Lead) untuk sebuah task",
        "options": [
            {"name": "task_id", "description": "ID task", "type": 3, "required": True},
            {"name": "topic", "description": "Topik khusus rapat (opsional)", "type": 3, "required": False},
        ],
    },
    {
        "name": "approve",
        "description": "Setujui opsi rencana (A/B/C) dan mulai generate patch",
        "options": [
            {"name": "task_id", "description": "ID task", "type": 3, "required": True},
            {
                "name": "option",
                "description": "Opsi rencana (A, B, atau C)",
                "type": 3,
                "required": False,
                "choices": [
                    {"name": "Opsi A", "value": "A"},
                    {"name": "Opsi B (Rekomendasi)", "value": "B"},
                    {"name": "Opsi C", "value": "C"},
                ],
            },
        ],
    },
    {
        "name": "revisi",
        "description": "Kirim catatan revisi owner agar AI menyusun ulang rencana",
        "options": [
            {"name": "task_id", "description": "ID task", "type": 3, "required": True},
            {"name": "note", "description": "Catatan revisi untuk AI", "type": 3, "required": True},
        ],
    },
    {
        "name": "tanya",
        "description": "Tanya bebas ke tim AI (PM/Dev/QA) tentang project atau repo tanpa perlu task_id",
        "options": [
            {"name": "message", "description": "Pertanyaan bebas Anda", "type": 3, "required": True},
            {
                "name": "role",
                "description": "Role agen (default: pm)",
                "type": 3,
                "required": False,
                "choices": [
                    {"name": "PM (Product Manager)", "value": "pm"},
                    {"name": "Developer", "value": "developer"},
                    {"name": "QA Reviewer", "value": "qa"},
                ],
            },
            {"name": "repo", "description": "Nama repo (opsional, default: target_repo)", "type": 3, "required": False},
        ],
    },
    {
        "name": "scan",
        "description": "Scan repository untuk mendeteksi potensi bug/masalah dan mengusulkan task",
        "options": [
            {"name": "repo", "description": "Nama repo atau project (opsional, default: target_repo)", "type": 3, "required": False},
        ],
    },
]


def get_db(settings: Settings = Depends(get_settings)) -> SupabaseClient:
    return SupabaseClient(url=settings.supabase_url, key=settings.supabase_service_role_key)


def verify_discord_signature(
    public_key_hex: Optional[str],
    signature_hex: Optional[str],
    timestamp: Optional[str],
    raw_body: bytes,
) -> bool:
    """Verify Discord Ed25519 signature over `timestamp + raw_body`."""
    if not public_key_hex or not signature_hex or not timestamp:
        return False
    try:
        public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex.strip()))
        signature = bytes.fromhex(signature_hex.strip())
        message = timestamp.encode("utf-8") + raw_body
        public_key.verify(signature, message)
        return True
    except (ValueError, InvalidSignature):
        return False


def _resolve_task_by_prefix(db: SupabaseClient, task_ref: str):
    """Find task by exact UUID or short prefix (e.g. first 8 chars)."""
    clean = task_ref.strip().lstrip("#").lower()
    exact = db.get_task(clean)
    if exact:
        return exact
    for t in db.list_tasks():
        if t.id.lower().startswith(clean):
            return t
    return None


async def _send_followup(application_id: str, interaction_token: str, content: str) -> None:
    """Post a follow-up message to a deferred Discord interaction."""
    if not application_id or not interaction_token:
        return
    url = f"https://discord.com/api/v10/webhooks/{application_id}/{interaction_token}"
    safe_content = DataSanitizer.sanitize_text(content)[:1950]
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json={"content": safe_content})
            resp.raise_for_status()
    except Exception as err:
        logger.error("Discord follow-up dispatch failed: %s", err)


async def _run_chat_followup(
    *,
    application_id: str,
    interaction_token: str,
    task_ref: str,
    role_str: str,
    message: str,
    db: SupabaseClient,
    settings: Settings,
) -> None:
    task = _resolve_task_by_prefix(db, task_ref)
    if not task:
        await _send_followup(application_id, interaction_token, f"Task `{task_ref}` tidak ditemukan.")
        return

    plan = db.get_plan(task.id)
    memories = [m.lesson for m in db.list_episodic_memories(repo_full_name=task.repo_full_name, limit=5)]
    reply = await deliberation_engine.chat_with_role(
        task_id=task.id,
        role=role_str,
        user_message=message,
        task_title=task.title,
        task_description=task.description,
        plan_summary=plan.problem_summary if plan else None,
        api_key=settings.google_generative_ai_api_key,
        language="id",
        plan=plan,
        episodic_memories=memories,
    )
    role_label = reply.role.value.upper() if isinstance(reply.role, TeamRole) else str(reply.role).upper()
    await _send_followup(
        application_id,
        interaction_token,
        f"> **Pertanyaan:** {message}\n\n**[{role_label}]** (`#{task.id[:8]}` — {task.title})\n{reply.message}",
    )


async def _run_meeting_followup(
    *,
    application_id: str,
    interaction_token: str,
    task_ref: str,
    topic: Optional[str],
    db: SupabaseClient,
    settings: Settings,
) -> None:
    task = _resolve_task_by_prefix(db, task_ref)
    if not task:
        await _send_followup(application_id, interaction_token, f"Task `{task_ref}` tidak ditemukan.")
        return

    plan = db.get_plan(task.id)
    memories = [m.lesson for m in db.list_episodic_memories(repo_full_name=task.repo_full_name, limit=5)]
    summary = await deliberation_engine.conduct_meeting(
        task_id=task.id,
        task_title=task.title,
        task_description=task.description,
        plan_summary=plan.problem_summary if plan else None,
        api_key=settings.google_generative_ai_api_key,
        language="id",
        topic=topic,
        plan=plan,
        episodic_memories=memories,
    )
    turns_text = "\n".join(
        f"• **{t.speaker_name}**: {t.statement[:280]}" for t in summary.turns
    )
    await _send_followup(
        application_id,
        interaction_token,
        f"**Rapat Tim 3-Putaran (`#{task.id[:8]}`)**\n{turns_text}\n\n**Konsensus:** {summary.consensus_summary}",
    )


async def _run_approve_followup(
    *,
    application_id: str,
    interaction_token: str,
    task_ref: str,
    option_id: str,
    db: SupabaseClient,
    settings: Settings,
) -> None:
    task = _resolve_task_by_prefix(db, task_ref)
    if not task:
        await _send_followup(application_id, interaction_token, f"Task `{task_ref}` tidak ditemukan.")
        return

    plan = db.get_plan(task.id)
    if plan:
        plan.selected_option = option_id.upper()
        db.save_plan(plan)

    try:
        updated_task, patch_set = await _patch_use_case.execute(
            task_id=task.id,
            db=db,
            settings=settings,
            language="id",
        )
        status_val = updated_task.status.value if updated_task else "patch_ready"
        await _send_followup(
            application_id,
            interaction_token,
            f"Opsi **{option_id.upper()}** disetujui untuk `#{task.id[:8]}` ({status_val}).\nRingkasan patch: {patch_set.summary[:400]}",
        )
    except Exception as err:
        await _send_followup(application_id, interaction_token, f"Gagal membuat patch untuk `#{task.id[:8]}`: {err}")


async def _run_revisi_followup(
    *,
    application_id: str,
    interaction_token: str,
    task_ref: str,
    note: str,
    db: SupabaseClient,
    settings: Settings,
) -> None:
    task = _resolve_task_by_prefix(db, task_ref)
    if not task:
        await _send_followup(application_id, interaction_token, f"Task `{task_ref}` tidak ditemukan.")
        return

    try:
        _, plan = await plan_generator_use_case.execute(
            task_id=task.id,
            db=db,
            settings=settings,
            language="id",
            # pyrefly: ignore[unexpected-keyword]
            owner_revision=note,
        )
        await _send_followup(
            application_id,
            interaction_token,
            f"Rencana `#{task.id[:8]}` diperbarui berdasarkan revisi Anda.\n**Rekomendasi:** {plan.recommendation}\n{plan.problem_summary[:400]}",
        )
    except Exception as err:
        await _send_followup(application_id, interaction_token, f"Gagal merevisi rencana `#{task.id[:8]}`: {err}")


async def _run_tanya_followup(
    *,
    application_id: str,
    interaction_token: str,
    message: str,
    role_str: str,
    repo_hint: Optional[str],
    db: SupabaseClient,
    settings: Settings,
) -> None:
    projects = db.list_projects() if hasattr(db, "list_projects") else []
    default_repo = projects[0].repo_full_name if projects else (settings.target_repo or "Virtual-dev-team")
    repo_name = (repo_hint or default_repo).strip()
    if repo_hint and projects:
        matched = next(
            (p.repo_full_name for p in projects if repo_hint.lower() in p.repo_full_name.lower() or p.name.lower() == repo_hint.lower()),
            None,
        )
        if matched:
            repo_name = matched

    memories = [m.lesson for m in db.list_episodic_memories(repo_full_name=repo_name, limit=5)]
    context_parts: list[str] = []
    try:
        gh = GitHubAdapter(token=settings.github_personal_access_token, repo_full_name=repo_name)
        proj_ctx = gh.read_project_context()
        if proj_ctx:
            context_parts.append(f"Project Context:\n{proj_ctx[:1500]}")
    except Exception:
        pass
    try:
        recent_tasks = [t for t in db.list_tasks() if t.repo_full_name.lower() == repo_name.lower()][:5]
        if recent_tasks:
            tasks_str = "\n".join(f"- #{t.id[:8]} [{t.status.value}] {t.title}" for t in recent_tasks)
            context_parts.append(f"Recent Tasks:\n{tasks_str}")
    except Exception:
        pass

    reply = await deliberation_engine.chat_with_role(
        task_id="general-inquiry",
        role=role_str,
        user_message=message,
        task_title=f"Diskusi Bebas ({repo_name})",
        task_description=f"Pertanyaan umum dari Owner terkait repository {repo_name}.",
        plan_summary="\n\n".join(context_parts) if context_parts else None,
        api_key=settings.google_generative_ai_api_key,
        language="id",
        episodic_memories=memories,
    )
    role_label = reply.role.value.upper() if isinstance(reply.role, TeamRole) else str(reply.role).upper()
    await _send_followup(
        application_id,
        interaction_token,
        f"> **Pertanyaan:** {message}\n\n**[{role_label}]** (`{repo_name}`)\n{reply.message}",
    )


async def _run_scan_followup(
    *,
    application_id: str,
    interaction_token: str,
    repo_hint: Optional[str],
    db: SupabaseClient,
    settings: Settings,
) -> None:
    target = (repo_hint or settings.target_repo or "").strip().lower()
    projects = db.list_projects() if hasattr(db, "list_projects") else []
    project = next(
        (
            p for p in projects
            if not target
            or p.repo_full_name.lower() == target
            or p.name.lower() == target
            or target in p.repo_full_name.lower()
        ),
        None,
    )
    if not project:
        available = ", ".join(f"`{p.repo_full_name}`" for p in projects) or "belum ada project terdaftar"
        await _send_followup(
            application_id,
            interaction_token,
            f"Project `{repo_hint or settings.target_repo}` tidak ditemukan. Project terdaftar: {available}.",
        )
        return

    result = await repo_scanner_use_case.execute(
        project_id=project.id,
        db=db,
        settings=settings,
        language="id",
        force=True,
    )
    if result.proposed_task_ids:
        item_lines = []
        for tid in result.proposed_task_ids[:5]:
            t_obj = db.get_task(tid) if hasattr(db, "get_task") else None
            title_txt = f" — {t_obj.title}" if t_obj and getattr(t_obj, "title", None) else ""
            item_lines.append(f"• `#{tid[:8]}`{title_txt}")
        items = "\n".join(item_lines)
        first_id = result.proposed_task_ids[0][:8]
        text = (
            f"**Hasil Scan `{project.repo_full_name}`** ({result.files_scanned} file diperiksa):\n"
            f"{items}\n\n{result.message}\n\n"
            f"*Tip: jalankan `/approve task_id:{first_id}` untuk langsung membuat patch.*"
        )
    else:
        text = f"**Hasil Scan `{project.repo_full_name}`** ({result.files_scanned} file diperiksa):\n{result.message}"
    await _send_followup(application_id, interaction_token, text)


@router.post("/discord")
async def discord_interactions_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Handle 2-way Discord Interactions (PING, Slash Commands, and Button clicks)."""
    raw_body = await request.body()
    sig = request.headers.get("X-Signature-Ed25519")
    ts = request.headers.get("X-Signature-Timestamp")

    if not settings.discord_public_key:
        logger.warning("Discord webhook rejected: DISCORD_PUBLIC_KEY is not loaded in settings (restart uvicorn after editing .env).")
        raise HTTPException(status_code=401, detail="Invalid Discord request signature")

    if not verify_discord_signature(settings.discord_public_key, sig, ts, raw_body):
        logger.warning("Discord webhook rejected: Ed25519 signature mismatch (check DISCORD_PUBLIC_KEY in backend/.env).")
        raise HTTPException(status_code=401, detail="Invalid Discord request signature")

    payload = json.loads(raw_body.decode("utf-8"))
    interaction_type = payload.get("type")

    # Type 1: Discord PING handshake
    if interaction_type == 1:
        return {"type": 1}

    app_id = str(payload.get("application_id") or settings.discord_application_id or "")
    token = str(payload.get("token") or "")

    # Type 2: Slash Command
    if interaction_type == 2:
        data = payload.get("data") or {}
        cmd_name = (data.get("name") or "").lower()
        opts = {o["name"]: o.get("value") for o in (data.get("options") or []) if "name" in o}

        if cmd_name == "chat":
            background_tasks.add_task(
                _run_chat_followup,
                application_id=app_id,
                interaction_token=token,
                task_ref=str(opts.get("task_id", "")),
                role_str=str(opts.get("role", "pm")),
                message=str(opts.get("message", "")),
                db=db,
                settings=settings,
            )
            return {"type": 5}

        if cmd_name == "meeting":
            background_tasks.add_task(
                _run_meeting_followup,
                application_id=app_id,
                interaction_token=token,
                task_ref=str(opts.get("task_id", "")),
                topic=opts.get("topic"),
                db=db,
                settings=settings,
            )
            return {"type": 5}

        if cmd_name == "approve":
            background_tasks.add_task(
                _run_approve_followup,
                application_id=app_id,
                interaction_token=token,
                task_ref=str(opts.get("task_id", "")),
                option_id=str(opts.get("option", "B")),
                db=db,
                settings=settings,
            )
            return {"type": 5}

        if cmd_name == "revisi":
            background_tasks.add_task(
                _run_revisi_followup,
                application_id=app_id,
                interaction_token=token,
                task_ref=str(opts.get("task_id", "")),
                note=str(opts.get("note", "")),
                db=db,
                settings=settings,
            )
            return {"type": 5}

        if cmd_name == "tanya":
            background_tasks.add_task(
                _run_tanya_followup,
                application_id=app_id,
                interaction_token=token,
                message=str(opts.get("message", "")),
                role_str=str(opts.get("role", "pm")),
                repo_hint=opts.get("repo"),
                db=db,
                settings=settings,
            )
            return {"type": 5}

        if cmd_name == "scan":
            background_tasks.add_task(
                _run_scan_followup,
                application_id=app_id,
                interaction_token=token,
                repo_hint=opts.get("repo"),
                db=db,
                settings=settings,
            )
            return {"type": 5}

        return {"type": 4, "data": {"content": f"Command `/{cmd_name}` belum dikenali."}}

    # Type 3: Button click (custom_id format: "approve:<task_id>:<option>" or "reject:<task_id>")
    if interaction_type == 3:
        custom_id = str((payload.get("data") or {}).get("custom_id") or "")
        parts = custom_id.split(":")
        action = parts[0] if parts else ""
        task_ref = parts[1] if len(parts) > 1 else ""

        if action == "approve" and task_ref:
            option_id = parts[2] if len(parts) > 2 else "B"
            background_tasks.add_task(
                _run_approve_followup,
                application_id=app_id,
                interaction_token=token,
                task_ref=task_ref,
                option_id=option_id,
                db=db,
                settings=settings,
            )
            return {"type": 5}

        if action == "reject" and task_ref:
            task = _resolve_task_by_prefix(db, task_ref)
            if task:
                db.update_task_status(task.id, TaskStatus.REJECTED)
                return {"type": 4, "data": {"content": f"Task `#{task.id[:8]}` ditolak."}}
            return {"type": 4, "data": {"content": f"Task `{task_ref}` tidak ditemukan."}}

    return {"type": 4, "data": {"content": "Interaksi tidak didukung."}}


@admin_router.post("/register-commands")
async def register_discord_slash_commands(
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Register `/chat`, `/meeting`, `/approve`, and `/revisi` slash commands on Discord."""
    if not settings.discord_application_id or not settings.discord_bot_token:
        raise HTTPException(
            status_code=400,
            detail="DISCORD_APPLICATION_ID and DISCORD_BOT_TOKEN must be configured in backend/.env",
        )
    url = f"https://discord.com/api/v10/applications/{settings.discord_application_id}/commands"
    headers = {"Authorization": f"Bot {settings.discord_bot_token}"}
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.put(url, headers=headers, json=DISCORD_SLASH_COMMANDS)
        if resp.status_code not in (200, 201):
            raise HTTPException(status_code=502, detail=f"Discord API error {resp.status_code}: {resp.text[:300]}")
        commands = resp.json()
    return {"status": "registered", "count": len(commands), "commands": [c.get("name") for c in commands]}
