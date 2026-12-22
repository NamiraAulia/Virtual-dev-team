from __future__ import annotations

"""
Project API routes (v1).

REST endpoints for managing isolated project workspaces, token budget limits,
and querying per-project Office 2D realtime agent desk states.
"""

from typing import List, Optional

# pyrefly: ignore [missing-import]
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.domain.project import AgentStateRecord, ProjectCreate, ProjectRecord, ProjectUpdate
from app.infrastructure.ai.business_logic_extractor import (
    BusinessLogicExtractor,
    BusinessLogicReport,
)
from app.infrastructure.ai.repo_scanner import CodeHealthReport
from app.infrastructure.database.supabase_client import DatabasePersistenceError, SupabaseClient
from app.infrastructure.security.auth import verify_api_key
from app.use_cases.repo_scanner import ScanResult, repo_scanner_use_case

router = APIRouter(prefix="/api/v1/projects", tags=["projects"], dependencies=[Depends(verify_api_key)])


def get_db(settings: Settings = Depends(get_settings)) -> SupabaseClient:
    """Provide a SupabaseClient instance."""
    return SupabaseClient(url=settings.supabase_url, key=settings.supabase_service_role_key)


@router.get("", response_model=List[ProjectRecord])
def list_projects(db: SupabaseClient = Depends(get_db)) -> List[ProjectRecord]:
    """List all registered isolated projects."""
    return db.list_projects()


@router.post("", response_model=ProjectRecord, status_code=201)
def create_project(
    payload: ProjectCreate,
    db: SupabaseClient = Depends(get_db),
    _: None = Depends(verify_api_key),
) -> ProjectRecord:
    """Register a new isolated project workspace."""
    existing = db.get_project_by_repo(payload.repo_full_name)
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Project for repository '{payload.repo_full_name}' already exists (id={existing.id}).",
        )
    try:
        return db.create_project(payload)
    except DatabasePersistenceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/{project_id}", response_model=ProjectRecord)
def get_project(
    project_id: str,
    db: SupabaseClient = Depends(get_db),
) -> ProjectRecord:
    """Fetch a single project by ID."""
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.patch("/{project_id}", response_model=ProjectRecord)
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    db: SupabaseClient = Depends(get_db),
    _: None = Depends(verify_api_key),
) -> ProjectRecord:
    """Update project configuration, scan checkpoint, or daily token cap."""
    try:
        updated = db.update_project(project_id, payload)
    except DatabasePersistenceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Project not found")
    return updated


@router.get("/{project_id}/agent-states", response_model=List[AgentStateRecord])
def get_project_agent_states(
    project_id: str,
    db: SupabaseClient = Depends(get_db),
) -> List[AgentStateRecord]:
    """Return realtime agent desk states (PM, Developer, QA) for a specific project."""
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return db.get_agent_states(project_id)


class ScanTriggerRequest(BaseModel):
    """Optional parameters for triggering a proactive repository scan."""

    max_files: int = 20
    language: str = "id"
    force: bool = False


@router.get("/{project_id}/health", response_model=CodeHealthReport)
def get_project_code_health(
    project_id: str,
    max_files: int = 60,
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CodeHealthReport:
    """Run $0-token static code health & architecture analysis for a project."""
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    bounded_files = max(1, min(max_files, 100))
    report = repo_scanner_use_case.analyze_health_only(
        project_id=project_id,
        db=db,
        settings=settings,
        max_files=bounded_files,
    )
    try:
        db.update_project(project_id, ProjectUpdate(last_health_report=report.model_dump(mode="json")))
    except Exception:
        pass
    return report


@router.get("/{project_id}/business-logic", response_model=BusinessLogicReport)
def get_project_business_logic(
    project_id: str,
    max_files: int = 60,
    language: str = "id",
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BusinessLogicReport:
    """Extract $0-token structured Markdown business logic (Web/Backend & UiPath .xaml)."""
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    bounded_files = max(1, min(max_files, 100))
    report = repo_scanner_use_case.extract_business_logic(
        project_id=project_id,
        db=db,
        settings=settings,
        max_files=bounded_files,
        language=language,
    )
    try:
        db.update_project(project_id, ProjectUpdate(last_business_logic=report.model_dump(mode="json")))
    except Exception:
        pass
    return report


class LocalBusinessLogicRequest(BaseModel):
    files: dict[str, str]
    repo_name: Optional[str] = None
    language: str = "id"


@router.post("/{project_id}/business-logic/local", response_model=BusinessLogicReport)
def extract_local_business_logic(
    project_id: str,
    payload: LocalBusinessLogicRequest,
    db: SupabaseClient = Depends(get_db),
) -> BusinessLogicReport:
    """Extract $0-token structured Markdown business logic from local uploaded files."""
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    filtered: dict[str, str] = {}
    for path, content in payload.files.items():
        if len(filtered) >= 100:
            break
        if isinstance(content, str) and BusinessLogicExtractor.is_extractable_path(path):
            filtered[path] = content

    report = BusinessLogicExtractor.extract(
        repo_full_name=payload.repo_name or project.name,
        file_contents=filtered,
        language=payload.language,
        source="local",
    )
    try:
        db.update_project(project_id, ProjectUpdate(last_business_logic=report.model_dump(mode="json")))
    except Exception:
        pass
    return report


@router.post("/{project_id}/scan", response_model=ScanResult)
async def scan_project_repository(
    project_id: str,
    payload: Optional[ScanTriggerRequest] = None,
    db: SupabaseClient = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _: None = Depends(verify_api_key),
) -> ScanResult:
    """Run incremental static pre-filter + single-pass triage to propose tasks."""
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    req = payload or ScanTriggerRequest()
    try:
        return await repo_scanner_use_case.execute(
            project_id=project_id,
            db=db,
            settings=settings,
            max_files=req.max_files,
            language=req.language,
            force=req.force,
        )
    except DatabasePersistenceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
