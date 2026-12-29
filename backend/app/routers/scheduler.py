from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.discovery.health import get_last_discovery_run, get_source_health
from app.scheduler import RECURRING_JOB_ID
from app.schemas import LastDiscoveryRunOut, SchedulerStatusOut, SourceHealthOut

router = APIRouter(prefix="/scheduler", tags=["scheduler"])


@router.get("/status", response_model=SchedulerStatusOut)
def scheduler_status(request: Request, db: Session = Depends(get_db)) -> SchedulerStatusOut:
    scheduler = request.app.state.scheduler
    owns_scheduler = bool(getattr(request.app.state, "owns_scheduler", False))

    next_run_at = None
    if scheduler is not None:
        job = scheduler.get_job(RECURRING_JOB_ID)
        if job is not None:
            next_run_at = job.next_run_time

    last_run = get_last_discovery_run(db)
    last_run_out = LastDiscoveryRunOut.model_validate(last_run) if last_run is not None else None

    return SchedulerStatusOut(
        scheduler_active=owns_scheduler and scheduler is not None,
        next_run_at=next_run_at,
        interval_hours=settings.discovery_interval_hours,
        last_discovery_run=last_run_out,
        sources=[SourceHealthOut(**h) for h in get_source_health(db)],
    )
