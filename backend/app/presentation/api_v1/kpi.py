from __future__ import annotations

"""
Phase 5 KPI & Episodic Memory API Endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException

from app.config import Settings, get_settings
from app.domain.episodic_memory import EpisodicMemoryCreate, EpisodicMemoryRecord
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.security.auth import verify_api_key
from app.infrastructure.security.sanitizer import DataSanitizer
from app.use_cases.kpi_service import KPISummaryResponse, kpi_service

router = APIRouter(prefix="/api/v1/kpi", tags=["kpi"], dependencies=[Depends(verify_api_key)])


def get_db(settings: Settings = Depends(get_settings)) -> SupabaseClient:
    return SupabaseClient(url=settings.supabase_url, key=settings.supabase_service_role_key)


@router.get("/summary", response_model=KPISummaryResponse)
def get_kpi_summary(
    db: SupabaseClient = Depends(get_db),
) -> KPISummaryResponse:
    """Return Phase 5 KPI metrics and recent Episodic Memory entries."""
    return kpi_service.compute_summary(db)


@router.post("/memories", response_model=EpisodicMemoryRecord, status_code=201)
def create_episodic_memory(
    body: EpisodicMemoryCreate,
    db: SupabaseClient = Depends(get_db),
    _authorized: bool = Depends(verify_api_key),
) -> EpisodicMemoryRecord:
    """Manually store a sanitized Episodic Memory lesson or owner preference."""
    sanitized = body.model_copy(
        update={"lesson": DataSanitizer.sanitize_text(body.lesson.strip())}
    )
    return db.save_episodic_memory(sanitized)


@router.delete("/memories/{memory_id}")
def delete_episodic_memory(
    memory_id: str,
    db: SupabaseClient = Depends(get_db),
    _authorized: bool = Depends(verify_api_key),
) -> dict[str, str]:
    """Delete an Episodic Memory entry by ID."""
    deleted = db.delete_episodic_memory(memory_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Memory '{memory_id}' not found")
    return {"status": "deleted", "id": memory_id}
