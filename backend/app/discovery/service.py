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

from app.discovery.duplicates import find_cross_source_duplicate
from app.discovery.filters import classify_posting, compute_priority_score
from app.discovery.retry import fetch_with_retry
from app.matching.requirements_service import compute_and_save_requirements
from app.notifications.service import notify_new_matches
from app.matching.service import compute_and_save_match, get_or_create_weights
from app.models import (
    CandidateProfile,
    DiscoveryRun,
    Job,
    JobSource,
    MatchingWeights,
    RunStatus,
    SourceExecution,
    SourceType,
    TriggeredBy,
)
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


def _save_or_touch_job(
    db: Session,
    source: JobSource,
    raw: RawJobPosting,
    profile: CandidateProfile | None,
    weights: MatchingWeights,
) -> tuple[str, bool]:
    """Persist raw as a new Job row, or update an existing one.

    Returns (outcome, is_cross_source_duplicate) where outcome is
    "created", "updated", or "skipped_duplicate_race". The existence
    check here is a fast path; the database's partial unique indexes
    (not this check) are what actually guarantee no duplicate ever
    lands in the table, including under concurrent runs.
    `is_cross_source_duplicate` is only ever True alongside "created" -
    see app.discovery.duplicates.find_cross_source_duplicate - and lets
    the caller report how many of this run's genuinely-new postings
    looked like ones already known from a different source (Part D's
    "Duplicates" diagnostic), without re-querying for it.

    The rule-based match is (re)computed for every job here, created
    or updated, per Part B.9: a job is never skipped just for scoring
    low, so the score always needs to exist in the first place.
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
        compute_and_save_requirements(db, existing)
        db.commit()
        if profile is not None:
            compute_and_save_match(db, profile, existing, weights)
            db.commit()
        return "updated", False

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
        return "skipped_duplicate_race", False

    # Checked only on first insert, not on every later "touch" of an
    # already-known job - the question "does this look like a job we
    # already have from another source" only needs answering once.
    duplicate = find_cross_source_duplicate(db, source_id=source.id, title=job.title, company=job.company)
    if duplicate is not None:
        job.possible_duplicate = True
        duplicate.possible_duplicate = True
        db.commit()

    compute_and_save_requirements(db, job)
    db.commit()

    if profile is not None:
        compute_and_save_match(db, profile, job, weights)
        db.commit()
    return "created", duplicate is not None


async def _run_source(
    db: Session,
    client: httpx.AsyncClient,
    discovery_run: DiscoveryRun,
    source: JobSource,
    profile: CandidateProfile | None,
    weights: MatchingWeights,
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
            "duplicates": 0,
            "rejected_role": 0,
            "rejected_level": 0,
            "rejected_location": 0,
        }

    result = {
        "source": source.name,
        "fetched": 0,
        "matched": 0,
        "created": 0,
        "updated": 0,
        "duplicates": 0,
        "rejected_role": 0,
        "rejected_level": 0,
        "rejected_location": 0,
    }
    breakdown = _new_breakdown()
    try:
        adapter = get_adapter(source.provider, source.identifier, source.name)
        raw_postings = await fetch_with_retry(lambda: adapter.fetch(client), source_name=source.name)
        result["fetched"] = len(raw_postings)

        for raw in raw_postings:
            classification = classify_posting(raw, source.provider)
            _record_classification(breakdown, raw, classification)

            reason = classification.rejection_reason
            if reason == "no_role_match":
                result["rejected_role"] += 1
                continue
            if reason == "no_level_match":
                result["rejected_level"] += 1
                continue
            if reason == "region_restricted":
                result["rejected_location"] += 1
                continue
            result["matched"] += 1
            outcome, is_duplicate = _save_or_touch_job(db, source, raw, profile, weights)
            if outcome == "created":
                result["created"] += 1
                if is_duplicate:
                    result["duplicates"] += 1
            elif outcome == "updated":
                result["updated"] += 1

        execution.status = RunStatus.succeeded
        execution.fetched_count = result["fetched"]
        execution.new_job_count = result["created"]
        execution.updated_job_count = result["updated"]
        execution.duplicate_count = result["duplicates"]
        execution.matched_count = result["matched"]
        execution.rejected_role_count = result["rejected_role"]
        execution.rejected_level_count = result["rejected_level"]
        execution.rejected_location_count = result["rejected_location"]
        execution.classification_breakdown = breakdown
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
        execution.duplicate_count = result["duplicates"]
        execution.matched_count = result["matched"]
        execution.rejected_role_count = result["rejected_role"]
        execution.rejected_level_count = result["rejected_level"]
        execution.rejected_location_count = result["rejected_location"]
        execution.classification_breakdown = breakdown
        execution.error_message = error_message[:2000]
        execution.finished_at = datetime.now(timezone.utc)
        db.commit()
        result["status"] = "failed"
        result["error"] = error_message
    return result


# How many representative rejected listings to keep per source, per
# run - enough to spot a false negative by eye, small enough to never
# turn this into a bulk data dump. Only title/location/reason are
# kept - the same fields a job's own public listing already shows.
_MAX_SAMPLE_REJECTED = 5


def _new_breakdown() -> dict:
    return {
        "role_matched": 0,
        "seniority": {},
        "location": {},
        # Separate from "location" above: that dict counts every
        # fetched posting's location category regardless of outcome
        # (so a rejected sales job in Lahore still counts toward
        # "onsite_pakistan" there, which is correct for "why were
        # things rejected" diagnostics but would misleadingly inflate
        # a "Pakistani opportunities found" count). This one only ever
        # counts postings that passed every filter and were actually
        # matched/saved - see app.discovery.health for how it turns
        # into the pakistani_opportunities/pakistan_eligible_remote
        # numbers Part D's reporting asked for.
        "matched_location": {},
        "sample_rejected": [],
    }


def _record_classification(breakdown: dict, raw: RawJobPosting, classification) -> None:
    if classification.role_matched:
        breakdown["role_matched"] += 1

    seniority_counts = breakdown["seniority"]
    seniority_counts[classification.seniority_bucket] = seniority_counts.get(classification.seniority_bucket, 0) + 1

    location_counts = breakdown["location"]
    location_counts[classification.location_category] = location_counts.get(classification.location_category, 0) + 1

    if classification.rejection_reason is None:
        matched_location_counts = breakdown["matched_location"]
        matched_location_counts[classification.location_category] = (
            matched_location_counts.get(classification.location_category, 0) + 1
        )

    if classification.rejection_reason is not None and len(breakdown["sample_rejected"]) < _MAX_SAMPLE_REJECTED:
        breakdown["sample_rejected"].append(
            {
                "title": raw.title,
                "location": raw.location,
                "reason": classification.rejection_reason,
            }
        )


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

    profile = db.query(CandidateProfile).order_by(CandidateProfile.id).first()
    weights = get_or_create_weights(db)

    source_results = []
    try:
        for source in enabled_sources:
            source_results.append(await _run_source(db, client, discovery_run, source, profile, weights))
        discovery_run.status = RunStatus.succeeded
    except Exception:  # noqa: BLE001 - orchestration-level safety net; per-source failures are already handled in _run_source
        db.rollback()
        logger.exception("Discovery run %s crashed outside of per-source handling", discovery_run.id)
        discovery_run.status = RunStatus.failed
    finally:
        discovery_run.finished_at = datetime.now(timezone.utc)
        db.commit()

    try:
        notify_new_matches(db)
    except Exception:  # noqa: BLE001 - a notification failure must never affect discovery's own result
        db.rollback()
        logger.exception("Notification digest failed after discovery run %s", discovery_run.id)

    return {
        "discovery_run_id": discovery_run.id,
        "triggered_by": discovery_run.triggered_by.value,
        "status": discovery_run.status.value,
        "sources": source_results,
    }
