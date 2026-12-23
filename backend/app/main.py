from __future__ import annotations

"""
Autonomous AI Virtual Dev Team — Backend Entry Point.

FastAPI application with CORS, API routes, Sentry error monitoring, and health check.
"""

import asyncio
from contextlib import asynccontextmanager
import logging
import os

# pyrefly: ignore [missing-import]
import sentry_sdk
# pyrefly: ignore [missing-import]
from fastapi import FastAPI, Request
# pyrefly: ignore [missing-import]
from fastapi.middleware.cors import CORSMiddleware
# pyrefly: ignore [missing-import]
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.infrastructure.database.supabase_client import SupabaseClient
from app.infrastructure.queue.task_queue import task_queue
from app.presentation.api_v1.auth import router as auth_router
from app.presentation.api_v1.digest import router as digest_router
from app.presentation.api_v1.kpi import router as kpi_router
from app.presentation.api_v1.projects import router as projects_router
from app.presentation.api_v1.safety import router as safety_router
from app.presentation.api_v1.tasks import plan_generator_use_case, router as tasks_router
from app.use_cases.autonomous_decision import autonomous_decision_service
from app.use_cases.post_deploy_watchdog import post_deploy_watchdog
from app.presentation.api_v1.webhooks.github import router as github_router
from app.presentation.api_v1.webhooks.sentry import router as sentry_router
from app.presentation.api_v1.webhooks.discord import (
    admin_router as discord_admin_router,
    router as discord_router,
)

# Initialize Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

settings = get_settings()

if settings.sentry_dsn:
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        send_default_pii=False,
        traces_sample_rate=0.2,
        debug=False,
    )
    logger.info("Sentry monitoring initialized with PII sanitization enabled.")
else:
    logger.info("Sentry DSN not configured; error monitoring running in local/disabled mode.")

async def _process_queued_task(task_id: str) -> None:
    """Process a queued task via PlanGeneratorUseCase (Detective & PM first)."""
    cfg = get_settings()
    db = SupabaseClient(url=cfg.supabase_url, key=cfg.supabase_service_role_key)
    updated_task, plan = await plan_generator_use_case.execute(
        task_id=task_id,
        db=db,
        settings=cfg,
        language="id",
    )
    await autonomous_decision_service.maybe_auto_decide(
        task=updated_task,
        plan=plan,
        db=db,
        settings=cfg,
        language="id",
    )


async def _watchdog_sweep_loop() -> None:
    """Periodically promote MERGED_DEPLOYING tasks whose watch window elapsed cleanly."""
    while True:
        try:
            await asyncio.sleep(60)
            cfg = get_settings()
            db = SupabaseClient(url=cfg.supabase_url, key=cfg.supabase_service_role_key)
            await post_deploy_watchdog.sweep_expired_windows(db=db, settings=cfg)
        except asyncio.CancelledError:
            break
        except Exception as err:
            logger.warning("PostDeployWatchdog sweep loop error: %s", err)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Register background TaskQueue processor and PostDeployWatchdog sweep on startup."""
    task_queue.set_processor(_process_queued_task)
    sweep_task = asyncio.create_task(_watchdog_sweep_loop())
    try:
        yield
    finally:
        sweep_task.cancel()
        try:
            await sweep_task
        except asyncio.CancelledError:
            pass


# FastAPI Application
app = FastAPI(
    title="Virtual Dev Team Engine",
    description="Virtual Dev Team: AI mengusulkan, manusia memutuskan.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def _unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Return structured JSON 500 inside CORSMiddleware so browser doesn't mask it as Network Error."""
    logger.error("Unhandled backend exception: %s", exc, exc_info=True)
    return JSONResponse(status_code=500, content={"detail": str(exc) or "Internal Server Error"})

# API Routes
app.include_router(auth_router)
app.include_router(projects_router)
app.include_router(tasks_router)
app.include_router(sentry_router)
app.include_router(github_router)
app.include_router(discord_router)
app.include_router(discord_admin_router)
app.include_router(digest_router)
app.include_router(kpi_router)
app.include_router(safety_router)



@app.get("/health")
@app.get("/api/v1/health")
def health_check():
    """Health check endpoint."""
    return {"status": "ok", "message": "Backend engine is running"}


@app.get("/sentry-debug")
async def trigger_error():
    """Debug endpoint to test Sentry error tracking."""
    # pyrefly: ignore [division-by-zero]
    division_by_zero = 1 / 0
    return {"result": division_by_zero}


@app.get("/api/v1/trigger-sample-error")
async def trigger_sample_error():
    """
    Simulasi error realistis: KeyError pada data transaksi belanja.
    Error ini akan otomatis tertangkap oleh Sentry dan diproses oleh AI.
    """
    # Simulasi data keranjang belanja pembeli
    user_cart = {
        "item_name": "Keyboard Mechanical",
        "price": 500000,
        "user_email": "customer@example.com",
    }
    
    # BUG: Mencoba mengakses key 'discount' yang tidak ada di dictionary
    # Ini akan memicu KeyError: 'discount'
    final_price = user_cart["price"] - user_cart["discount"]
    
    return {"status": "success", "final_price": final_price}