import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db import check_db_connection
from app.routers.analytics import router as analytics_router
from app.routers.applications import router as applications_router
from app.routers.discovery import router as discovery_router
from app.routers.imports import router as imports_router
from app.routers.jobs import router as jobs_router
from app.routers.matching import router as matching_router
from app.routers.profile import router as profile_router
from app.routers.scheduler import router as scheduler_router
from app.scheduler import acquire_scheduler_lock, release_scheduler_lock, shutdown_scheduler, start_scheduler

# Without this, app-level logger.info/.exception calls (scheduler
# lifecycle, discovery run outcomes, source failures) are silently
# dropped - uvicorn configures its own loggers but leaves the root
# logger with no handler at all.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.owns_scheduler = False
    app.state.scheduler = None
    lock_conn = None

    if settings.scheduler_enabled:
        lock_conn = acquire_scheduler_lock()
        if lock_conn is not None:
            app.state.owns_scheduler = True
            app.state.scheduler = start_scheduler()
            logger.info("This process acquired the scheduler lock and started APScheduler")
        else:
            logger.info("Another process already owns the scheduler; running API-only")

    yield

    if app.state.owns_scheduler and app.state.scheduler is not None:
        shutdown_scheduler(app.state.scheduler)
    if lock_conn is not None:
        release_scheduler_lock(lock_conn)


app = FastAPI(title="JobPilot AI Backend", lifespan=lifespan)
app.state.owns_scheduler = False
app.state.scheduler = None

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_allowed_origins.split(",") if origin.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(jobs_router)
app.include_router(imports_router)
app.include_router(discovery_router)
app.include_router(scheduler_router)
app.include_router(profile_router)
app.include_router(matching_router)
app.include_router(applications_router)
app.include_router(analytics_router)


@app.get("/health")
def health():
    try:
        check_db_connection()
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        return {"status": "error", "database": "unreachable", "detail": str(exc)}
