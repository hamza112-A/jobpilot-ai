"""Discovery orchestration: fetch every configured source, filter, and
persist, while recording a DiscoveryRun / SourceExecution per the
approved architecture amendments.

Design intent per requirement #11: a single source's timeout, rate
limit, invalid response, or any other failure must never abort the
whole run. Each source is wrapped in its own try/except that records
the failure on its SourceExecution row and moves on; the outer
orchestration has its own safety net for anything unexpected.
"""

import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.discovery.filters import compute_priority_score, passes_filters
from app.models import DiscoveryRun, Job, JobSource, RunStatus, SourceExecution, SourceType, TriggeredBy
from app.sources.base import RawJobPosting
from app.sources.config import CONFIGURED_SOURCES
from app.sources.registry import get_adapter

logger = logging.getLogger(__name__)


def ensure_configured_sources(db: Session) -> list[JobSource]:
    """Create the JobSource row for each configured board if missing.

    Existing rows are left alone (in particular, `enabled` is never
    reset), so disabling a source via the DB sticks across runs.
    """
    sources: list[JobSource] = []
    for cfg in CONFIGURED_SOURCES:
        source = (
            db.query(JobSource)
            .filter(JobSource.provider == cfg["provider"], JobSource.identifier == cfg["identifier"])
            .one_or_none()
        )
        if source is None:
            source = JobSource(
                name=cfg["name"],
                source_type=SourceType.api,
                provider=cfg["provider"],
                identifier=cfg["identifier"],
                enabled=True,
            )
            db.add(source)
            db.commit()
            db.refresh(source)
        sources.append(source)
    return sources


def _save_or_touch_job(db: Session, source: JobSource, raw: RawJobPosting) -> str:
    """Persist raw as a new Job row, or update an existing one.

    Returns "created", "updated", or "skipped_duplicate_race". The
    existence check here is a fast path; the database's partial unique
    indexes (not this check) are what actually guarantee no duplicate
    ever lands in the table, including under concurrent runs.
    """
    existing = (
        db.query(Job)
        .filter(Job.source_id == source.id, Job.external_id == raw.external_id)
        .one_or_none()
    )
    priority_score = compute_priority_score(raw.eligibility, raw.location)

    if existing is not None:
        existing.last_seen_at = datetime.now(timezone.utc)
        # The original posting date is preserved once known; a later
        # fetch is only allowed to *fill in* a previously-unknown date,
        # never to overwrite one we already have.
        if existing.posted_at is None and raw.posted_at is not None:
            existing.posted_at = raw.posted_at
        existing.title = raw.title
        existing.location = raw.location
        existing.description = raw.description
        existing.url = raw.url
        existing.remote_eligibility = raw.eligibility
        existing.priority_score = priority_score
        db.commit()
        return "updated"

    job = Job(
        source_id=source.id,
        external_id=raw.external_id,
        url=raw.url,
        title=raw.title,
        company=raw.company,
        location=raw.location,
        description=raw.description,
        posted_at=raw.posted_at,
        remote_eligibility=raw.eligibility,
        priority_score=priority_score,
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        # Lost a race against another insert of the same job between
        # our lookup and our commit; the DB constraint is the real
        # guard, this is just a graceful fallback.
        db.rollback()
        return "skipped_duplicate_race"
    return "created"


async def _run_source(
    db: Session, client: httpx.AsyncClient, discovery_run: DiscoveryRun, source: JobSource
) -> dict:
    execution = SourceExecution(
        discovery_run_id=discovery_run.id,
        source_id=source.id,
        status=RunStatus.running,
    )
    db.add(execution)
    try:
        db.commit()
    except IntegrityError:
        # The partial unique index on (source_id) WHERE status='running'
        # is the database-level run-lock: another execution for this
        # source is already in progress, so skip it for this run.
        db.rollback()
        return {
            "source": source.name,
            "status": "skipped_already_running",
            "fetched": 0,
            "matched": 0,
            "created": 0,
            "updated": 0,
        }

    result = {"source": source.name, "fetched": 0, "matched": 0, "created": 0, "updated": 0}
    try:
        adapter = get_adapter(source.provider, source.identifier, source.name)
        raw_postings = await adapter.fetch(client)
        result["fetched"] = len(raw_postings)

        for raw in raw_postings:
            if not passes_filters(raw):
                continue
            result["matched"] += 1
            outcome = _save_or_touch_job(db, source, raw)
            if outcome == "created":
                result["created"] += 1
            elif outcome == "updated":
                result["updated"] += 1

        execution.status = RunStatus.succeeded
        execution.fetched_count = result["fetched"]
        execution.new_job_count = result["created"]
        execution.updated_job_count = result["updated"]
        execution.finished_at = datetime.now(timezone.utc)
        db.commit()
        result["status"] = "succeeded"
    except Exception as exc:  # noqa: BLE001 - deliberately broad: one source's failure must never abort the run
        db.rollback()
        # Some exceptions (notably httpx timeouts) have an empty str(),
        # so fall back to the exception's type name for a useful record.
        error_message = str(exc) or type(exc).__name__
        logger.warning("Source %s failed during discovery: %s", source.name, error_message)
        execution.status = RunStatus.failed
        execution.fetched_count = result["fetched"]
        execution.new_job_count = result["created"]
        execution.updated_job_count = result["updated"]
        execution.error_message = error_message[:2000]
        execution.finished_at = datetime.now(timezone.utc)
        db.commit()
        result["status"] = "failed"
        result["error"] = error_message
    return result


async def run_discovery(db: Session, client: httpx.AsyncClient, triggered_by: TriggeredBy) -> dict:
    discovery_run = DiscoveryRun(triggered_by=triggered_by, status=RunStatus.running)
    db.add(discovery_run)
    try:
        db.commit()
    except IntegrityError:
        # The partial unique index on `status` WHERE status='running' is the
        # database-level run-lock for the whole discovery cycle: another
        # run (scheduled or manual) is already in progress, so this one
        # never starts rather than racing it source-by-source.
        db.rollback()
        return {
            "discovery_run_id": None,
            "triggered_by": triggered_by.value,
            "status": "skipped_already_running",
            "sources": [],
        }
    db.refresh(discovery_run)

    sources = ensure_configured_sources(db)
    enabled_sources = [s for s in sources if s.enabled]

    source_results = []
    try:
        for source in enabled_sources:
            source_results.append(await _run_source(db, client, discovery_run, source))
        discovery_run.status = RunStatus.succeeded
    except Exception:  # noqa: BLE001 - orchestration-level safety net; per-source failures are already handled in _run_source
        db.rollback()
        logger.exception("Discovery run %s crashed outside of per-source handling", discovery_run.id)
        discovery_run.status = RunStatus.failed
    finally:
        discovery_run.finished_at = datetime.now(timezone.utc)
        db.commit()

    return {
        "discovery_run_id": discovery_run.id,
        "triggered_by": discovery_run.triggered_by.value,
        "status": discovery_run.status.value,
        "sources": source_results,
    }
