from __future__ import annotations

"""
Proactive Repo Scanner Use Case.

Implements the token-efficient autonomous loop:
  1. Project budget & anti-queue-bloat guardrails
  2. Incremental commit diff (or cold-start capped baseline)
  3. Zero-token StaticPreFilter + compact Repo Map
  4. Single-Pass Triage (Dev + QA + PM in 1 cheap LLM call or offline fallback)
  5. Fingerprint deduplication -> creates Task(status='proposed') for human approval
"""

import asyncio
import logging
from typing import Optional

# pyrefly: ignore [missing-import]
from google import genai
from google.genai import types
# pyrefly: ignore [missing-import]
from pydantic import BaseModel, Field

from app.config import Settings
from app.domain.project import ProjectUpdate
from app.domain.task import TaskCreate, TaskStatus
from app.infrastructure.ai.business_logic_extractor import (
    BusinessLogicExtractor,
    BusinessLogicReport,
)
from app.infrastructure.ai.gemini_engine import GeminiEngine
from app.infrastructure.ai.repo_scanner import (
    CodeHealthReport,
    ScanFinding,
    SinglePassTriageResult,
    StaticPreFilter,
    StaticSignal,
)
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.github.adapter import GitHubAdapter
from app.infrastructure.security.sanitizer import DataSanitizer

logger = logging.getLogger(__name__)


class ScanResult(BaseModel):
    """Structured summary returned after scanning a project repository."""

    project_id: str
    status: str
    head_commit_sha: Optional[str] = None
    files_scanned: int = 0
    static_signals_found: int = 0
    tasks_proposed: int = 0
    tokens_used: int = 0
    proposed_task_ids: list[str] = Field(default_factory=list)
    message: str = ""
    health_report: Optional[CodeHealthReport] = None


class RepoScannerUseCase:
    """Proactive, budget-aware repository scanner that proposes tasks for human approval."""

    def __init__(self, model_name: str = "gemini-flash-latest") -> None:
        self.model_name = model_name

    async def execute(
        self,
        project_id: str,
        db: SupabaseClient,
        settings: Settings,
        gh: Optional[GitHubAdapter] = None,
        max_files: int = 20,
        language: str = "id",
        force: bool = False,
    ) -> ScanResult:
        project = db.get_project(project_id)
        if not project:
            return ScanResult(
                project_id=project_id,
                status="project_not_found",
                message="Project not found.",
            )
        if not project.is_active:
            return ScanResult(
                project_id=project_id,
                status="project_inactive",
                message="Project scanning is paused.",
            )

        # 1. Hard budget guardrail
        if project.tokens_used_today >= project.daily_token_limit:
            return ScanResult(
                project_id=project_id,
                status="budget_exceeded",
                message=f"Daily token limit reached ({project.tokens_used_today}/{project.daily_token_limit}).",
            )

        # 2. Anti-queue-bloat cap
        current_proposed = db.count_proposed_tasks(project_id)
        remaining_slots = project.max_proposed_tasks - current_proposed
        if remaining_slots <= 0:
            return ScanResult(
                project_id=project_id,
                status="proposed_queue_full",
                message=f"Proposed task queue full ({current_proposed}/{project.max_proposed_tasks}).",
            )

        gh_adapter = gh or GitHubAdapter(
            token=settings.github_personal_access_token,
            repo_full_name=project.repo_full_name,
        )

        # 3. Incremental diff check (bypassed when force=True for manual full rescan)
        head_sha = gh_adapter.get_head_commit_sha(project.default_branch)
        if not force and project.last_scanned_commit_sha and project.last_scanned_commit_sha == head_sha:
            return ScanResult(
                project_id=project_id,
                status="no_new_commits",
                head_commit_sha=head_sha,
                message="No new commits since last scan ($0 token cost).",
            )

        db.upsert_agent_state(
            project_id=project_id,
            role="Developer",
            status="scanning",
            message=f"Scanning {'full repo' if force else 'changed files'} up to {head_sha[:8]}",
        )

        changed_paths = gh_adapter.get_changed_files_since(
            base_sha=None if force else project.last_scanned_commit_sha,
            head_sha=head_sha,
            max_cold_start_files=max_files,
        )
        scannable_paths = [
            p for p in changed_paths if StaticPreFilter.is_scannable_path(p)
        ][:max_files]

        file_contents: dict[str, str] = {}
        full_reader = getattr(gh_adapter, "read_full_file", None)
        for path in scannable_paths:
            raw = full_reader(path) if callable(full_reader) else gh_adapter.read_file(path)
            if isinstance(raw, dict):
                if "error" not in raw and isinstance(raw.get("content"), str):
                    file_contents[path] = raw["content"]
            elif isinstance(raw, str) and not raw.startswith("Error:"):
                file_contents[path] = raw

        # 4. Zero-token StaticPreFilter + Code Health Report
        signals = StaticPreFilter.scan_files(file_contents)
        health_report = StaticPreFilter.compute_health_report(file_contents, signals)
        if not signals and not (force and file_contents):
            db.update_project(
                project_id,
                ProjectUpdate(last_scanned_commit_sha=head_sha),
            )
            db.upsert_agent_state(project_id=project_id, role="Developer", status="idle")
            return ScanResult(
                project_id=project_id,
                status="clean_no_llm_needed",
                head_commit_sha=head_sha,
                files_scanned=len(file_contents),
                static_signals_found=0,
                health_report=health_report,
                message=(
                    f"Static pre-filter scanned {len(file_contents)} file(s) and found no suspicious signals ($0 token cost)."
                ),
            )

        # 5. Single-Pass Triage (1 cheap LLM call or deterministic fallback)
        db.upsert_agent_state(
            project_id=project_id,
            role="QA",
            status="discussing",
            message=(
                f"Triaging {len(signals)} static signals"
                if signals
                else f"Running AI Deep Audit across {len(file_contents)} core files"
            ),
        )
        repo_map = StaticPreFilter.build_repo_map(file_contents)
        memories = db.list_episodic_memories(project_id=project_id, limit=8)
        triage, tokens_used = await self._run_single_pass_triage(
            repo_full_name=project.repo_full_name,
            repo_map=repo_map,
            signals=signals,
            memories=[m.lesson for m in memories],
            settings=settings,
            language=language,
            file_contents=file_contents if not signals else None,
        )

        # 6. Deduplicate & create 'proposed' tasks within remaining_slots
        proposed_ids: list[str] = []
        for finding in triage.findings:
            if len(proposed_ids) >= remaining_slots:
                break
            if finding.pm_decision != "accept" or finding.severity == "low":
                continue

            fingerprint = f"{finding.file_path}:{finding.bug_category}"
            if db.find_active_task_by_fingerprint(project_id, fingerprint):
                continue

            description = (
                f"{finding.description}\n\n"
                f"**File:** `{finding.file_path}:{finding.line_number}`\n"
                f"**Severity:** {finding.severity}\n"
                f"**Dev Note:** {finding.dev_note}\n"
                f"**QA Note:** {finding.qa_note}"
            )
            created = db.create_task(
                TaskCreate(
                    title=DataSanitizer.sanitize_text(finding.title),
                    description=DataSanitizer.sanitize_text(description),
                    repo_full_name=project.repo_full_name,
                    project_id=project_id,
                    source="scanner",
                    fingerprint=fingerprint,
                    initial_status=TaskStatus.PROPOSED,
                )
            )
            proposed_ids.append(created.id)

        db.update_project(
            project_id,
            ProjectUpdate(
                last_scanned_commit_sha=head_sha,
                tokens_used_today=project.tokens_used_today + tokens_used,
            ),
        )
        db.upsert_agent_state(project_id=project_id, role="Developer", status="idle")
        db.upsert_agent_state(project_id=project_id, role="QA", status="idle")

        return ScanResult(
            project_id=project_id,
            status="completed",
            head_commit_sha=head_sha,
            files_scanned=len(file_contents),
            static_signals_found=len(signals),
            tasks_proposed=len(proposed_ids),
            tokens_used=tokens_used,
            proposed_task_ids=proposed_ids,
            health_report=health_report,
            message=triage.summary or f"Proposed {len(proposed_ids)} task(s) for human review.",
        )

    def _fetch_repo_files(
        self,
        gh_adapter: GitHubAdapter,
        default_branch: str,
        max_files: int,
        path_filter,
    ) -> dict[str, str]:
        """Fetch scannable/extractable repository file contents from GitHub."""
        head_sha = gh_adapter.get_head_commit_sha(default_branch)
        candidate_paths = gh_adapter.get_changed_files_since(
            base_sha=None,
            head_sha=head_sha,
            max_cold_start_files=max_files,
        )
        selected_paths = [p for p in candidate_paths if path_filter(p)][:max_files]

        file_contents: dict[str, str] = {}
        full_reader = getattr(gh_adapter, "read_full_file", None)
        for path in selected_paths:
            raw = full_reader(path) if callable(full_reader) else gh_adapter.read_file(path)
            if isinstance(raw, dict):
                if "error" not in raw and isinstance(raw.get("content"), str):
                    file_contents[path] = raw["content"]
            elif isinstance(raw, str) and not raw.startswith("Error:"):
                file_contents[path] = raw
        return file_contents

    def analyze_health_only(
        self,
        project_id: str,
        db: SupabaseClient,
        settings: Settings,
        gh: Optional[GitHubAdapter] = None,
        max_files: int = 25,
    ) -> CodeHealthReport:
        """Run $0-token static health & architecture analysis on core repository files."""
        project = db.get_project(project_id)
        if not project:
            return CodeHealthReport()

        gh_adapter = gh or GitHubAdapter(
            token=settings.github_personal_access_token,
            repo_full_name=project.repo_full_name,
        )
        file_contents = self._fetch_repo_files(
            gh_adapter=gh_adapter,
            default_branch=project.default_branch,
            max_files=max_files,
            path_filter=StaticPreFilter.is_scannable_path,
        )
        return StaticPreFilter.compute_health_report(
            file_contents,
            is_partial_scan=len(file_contents) >= max_files,
        )

    def extract_business_logic(
        self,
        project_id: str,
        db: SupabaseClient,
        settings: Settings,
        gh: Optional[GitHubAdapter] = None,
        max_files: int = 60,
        language: str = "id",
    ) -> BusinessLogicReport:
        """Extract $0-token structured Markdown business logic for Web/Backend or UiPath repos."""
        project = db.get_project(project_id)
        if not project:
            return BusinessLogicReport()

        gh_adapter = gh or GitHubAdapter(
            token=settings.github_personal_access_token,
            repo_full_name=project.repo_full_name,
        )
        file_contents = self._fetch_repo_files(
            gh_adapter=gh_adapter,
            default_branch=project.default_branch,
            max_files=max_files,
            path_filter=BusinessLogicExtractor.is_extractable_path,
        )
        return BusinessLogicExtractor.extract(
            repo_full_name=project.repo_full_name,
            file_contents=file_contents,
            language=language,
        )

    async def _run_single_pass_triage(
        self,
        repo_full_name: str,
        repo_map: str,
        signals: list[StaticSignal],
        memories: list[str],
        settings: Settings,
        language: str,
        file_contents: Optional[dict[str, str]] = None,
    ) -> tuple[SinglePassTriageResult, int]:
        """Run a single compact LLM triage/audit call, falling back deterministically offline."""
        api_key = settings.google_generative_ai_api_key
        if not api_key or api_key.startswith(("test-", "mock-")):
            return self._fallback_triage(signals, language), 0

        memory_text = "\n".join(f"- {m}" for m in memories) if memories else "None"
        if signals:
            signals_text = "\n".join(
                f"- [{s.severity}] {s.file_path}:{s.line_number} ({s.category}): {s.message}\n{s.snippet}"
                for s in signals[:8]
            )
            prompt = (
                f"Repository: {repo_full_name}\n"
                f"Language: {language}\n"
                f"Repo Map:\n{repo_map}\n\n"
                f"Episodic Memory (avoid rejected patterns):\n{memory_text}\n\n"
                f"Static Pre-Filter Signals:\n{DataSanitizer.sanitize_text(signals_text)}\n\n"
                "Act as Dev + QA + PM in a single pass. Filter false positives, keep only real "
                "medium/high/critical bugs or security risks, and provide concise dev_note & qa_note."
            )
        else:
            # Compact AI Deep Audit mode: send Repo Map + capped excerpts of top 5 core files (~8KB max)
            excerpts: list[str] = []
            for path, content in list((file_contents or {}).items())[:5]:
                excerpts.append(f"=== FILE: {path} ===\n{content[:1600]}")
            code_block = DataSanitizer.sanitize_text("\n\n".join(excerpts))
            prompt = (
                f"Repository: {repo_full_name}\n"
                f"Language: {language}\n"
                f"Repo Map:\n{repo_map}\n\n"
                f"Episodic Memory (avoid rejected patterns):\n{memory_text}\n\n"
                f"Core Source Excerpts (Deep Audit):\n{code_block}\n\n"
                "Act as Senior Dev + QA + PM in a single pass. Inspect the Go/Next.js/Python/TS code above "
                "for concrete bugs, missing input validation, error-handling flaws, race conditions, or security risks. "
                "Return up to 3 high-signal medium/high/critical findings with exact file_path, line_number, "
                "concise dev_note & qa_note, and pm_decision='accept'. Do NOT invent issues if the code is solid."
            )

        last_err: Exception | None = None
        client = genai.Client(api_key=api_key)
        models_to_try = [self.model_name] + [
            m for m in GeminiEngine.FALLBACK_MODELS if m != self.model_name
        ]
        for candidate_model in models_to_try:
            try:
                resp = await asyncio.to_thread(
                    client.models.generate_content,
                    model=candidate_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        max_output_tokens=4096,
                        response_mime_type="application/json",
                        response_schema=SinglePassTriageResult,
                    ),
                )
                tokens = 0
                if getattr(resp, "usage_metadata", None):
                    tokens = int(getattr(resp.usage_metadata, "total_token_count", 0) or 0)
                raw_text = (resp.text or "").strip()
                if raw_text:
                    if raw_text.startswith("```"):
                        raw_text = raw_text.strip("`").lstrip("json").strip()
                    return SinglePassTriageResult.model_validate_json(raw_text), tokens
            except Exception as e:
                last_err = e
                logger.warning(
                    "RepoScannerUseCase: LLM triage failed on model '%s': %s",
                    candidate_model,
                    e,
                )
                continue

        return self._fallback_triage(
            signals,
            language,
            files_scanned=len(file_contents or {}),
            error_reason=str(last_err)[:180] if last_err else None,
        ), 0

    @staticmethod
    def _fallback_triage(
        signals: list[StaticSignal],
        language: str,
        files_scanned: int = 0,
        error_reason: Optional[str] = None,
    ) -> SinglePassTriageResult:
        findings: list[ScanFinding] = []
        for s in signals:
            if s.severity == "low":
                continue
            findings.append(
                ScanFinding(
                    title=f"[{s.severity.upper()}] Fix {s.category} in {s.file_path}",
                    description=s.message,
                    file_path=s.file_path,
                    line_number=s.line_number,
                    severity=s.severity,
                    bug_category=s.category,
                    dev_note="Detected by StaticPreFilter; requires targeted fix.",
                    qa_note="Verify syntax/security check passes after patch.",
                    pm_decision="accept",
                )
            )
        summary = (
            f"Triaged {len(signals)} static signals ({files_scanned} files) -> {len(findings)} accepted."
            if language == "en"
            else f"Triase {len(signals)} sinyal statis ({files_scanned} file) -> {len(findings)} temuan valid."
        )
        if error_reason:
            summary += f" [AI fallback: {error_reason}]"
        return SinglePassTriageResult(findings=findings, summary=summary)


repo_scanner_use_case = RepoScannerUseCase()
