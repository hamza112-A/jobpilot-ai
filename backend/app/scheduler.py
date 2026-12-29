"""Automated discovery scheduling (Phase 3).

Runs discovery on a fixed interval using APScheduler, in-process, with
no new infrastructure (no Redis, no separate worker) - consistent with
SYSTEM_ARCHITECTURE.md §3.2/§3.3's "single scheduler owner, in-process
APScheduler" decision.

Two layers keep this safe even if the backend is ever scaled to more
than one process (SYSTEM_ARCHITECTURE.md §3.2's amendment 1):

1. A Postgres advisory lock (acquire_scheduler_lock/release_scheduler_lock)
   decides, per process, whether *this* process is allowed to own and run
   the scheduler at all. Only one process can hold it at a time; every
   other process still serves the API normally, just without a scheduler.
2. The DiscoveryRun/SourceExecution partial unique indexes (see
   app.discovery.service) are the actual run-lock: even if two schedulers
   somehow both fired, only one discovery run - and one execution per
   source - can be `running` at once. The advisory lock in (1) is an
   optimization to avoid redundant work, not the safety mechanism itself.
"""

import logging
from datetime import datetime, timedelta, timezone

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, engine
from app.discovery.health import get_last_discovery_run
from app.discovery.service import run_discovery
from app.models import RunStatus, TriggeredBy

logger = logging.getLogger(__name__)

RECURRING_JOB_ID = "discovery_recurring"
INITIAL_JOB_ID = "discovery_initial"

# Arbitrary fixed key for this app's single named advisory lock. Only
# meaningful relative to itself - there is nothing else in this database
# that calls pg_advisory_lock.
SCHEDULER_LOCK_KEY = 827_341_955


def acquire_scheduler_lock() -> Connection | None:
    """Try to become the one process that owns the scheduler.

    Returns the open connection holding the lock (keep it open for as
    long as the lock should be held - Postgres advisory locks are
    session-scoped) or None if another process already holds it.
    """
    conn = engine.connect()
    acquired = conn.execute(
        text("SELECT pg_try_advisory_lock(:key)"), {"key": SCHEDULER_LOCK_KEY}
    ).scalar()
    if acquired:
        return conn
    conn.close()
    return None


def release_scheduler_lock(conn: Connection) -> None:
    try:
        conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": SCHEDULER_LOCK_KEY})
    finally:
        conn.close()


def should_run_initial_discovery(db: Session) -> bool:
    """Only run on startup if discovery hasn't run recently - prevents a
    redundant full discovery every time the backend restarts (e.g. during
    local development) within one interval of a previous run."""
    last_run = get_last_discovery_run(db)
    if last_run is None:
        return True
    if last_run.status == RunStatus.running:
        # Something (scheduler or manual) is already running right now.
        return False
    cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.discovery_interval_hours)
    return last_run.started_at < cutoff


async def _run_discovery_job(triggered_by: TriggeredBy) -> None:
    """The actual scheduled job body. Never raises - an uncaught exception
    here must not be able to stop the scheduler from firing its next
    occurrence, per requirement #8."""
    db = SessionLocal()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0)) as client:
            result = await run_discovery(db, client, triggered_by)
        logger.info("Scheduled discovery run finished: %s", result)
    except Exception:  # noqa: BLE001 - deliberately broad: see docstring
        logger.exception("Scheduled discovery job raised an unexpected error")
    finally:
        db.close()


async def _run_recurring_discovery() -> None:
    await _run_discovery_job(TriggeredBy.scheduler)


async def _run_initial_discovery_if_due() -> None:
    db = SessionLocal()
    try:
        due = should_run_initial_discovery(db)
    finally:
        db.close()

    if not due:
        logger.info("Skipping initial discovery on startup: a recent run already exists")
        return
    await _run_discovery_job(TriggeredBy.scheduler)


def start_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        _run_recurring_discovery,
        trigger=IntervalTrigger(hours=settings.discovery_interval_hours),
        id=RECURRING_JOB_ID,
        replace_existing=True,
        # Belt-and-suspenders on top of the DB-level run-lock: APScheduler
        # itself never fires a second overlapping instance of this job.
        max_instances=1,
        coalesce=True,
    )
    if settings.run_discovery_on_startup:
        scheduler.add_job(
            _run_initial_discovery_if_due,
            trigger=DateTrigger(run_date=datetime.now(timezone.utc) + timedelta(seconds=5)),
            id=INITIAL_JOB_ID,
            replace_existing=True,
        )
    scheduler.start()
    return scheduler


def shutdown_scheduler(scheduler: AsyncIOScheduler) -> None:
    scheduler.shutdown(wait=False)
