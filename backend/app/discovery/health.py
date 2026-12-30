"""Read-only reporting over discovery history, for the scheduler status
endpoint (see app.routers.scheduler). Separate from service.py, which
owns fetching/persisting - this module only ever reads.
"""

from sqlalchemy.orm import Session

from app.discovery.eligibility import (
    LOCATION_CATEGORY_HYBRID_PAKISTAN,
    LOCATION_CATEGORY_ONSITE_PAKISTAN,
    LOCATION_CATEGORY_REMOTE_PAKISTAN_ACCEPTED,
)
from app.models import DiscoveryRun, JobSource, RunStatus, SourceExecution

# The three location categories (see app.discovery.eligibility) that
# represent a real, matched/saved opportunity physically or remotely
# open to a Pakistan-based candidate - summed for the
# "pakistani_opportunities" diagnostic. Worldwide-remote postings are
# deliberately NOT included here even though they're also open to a
# Pakistan-based candidate: that number is already visible as
# "pakistan_eligible_remote" + the rest of `matched` minus these three,
# and conflating "accepts Pakistan" with "any remote job" would make
# this count meaningless as a measure of Pakistan-specific coverage.
_PAKISTANI_OPPORTUNITY_CATEGORIES = {
    LOCATION_CATEGORY_ONSITE_PAKISTAN,
    LOCATION_CATEGORY_HYBRID_PAKISTAN,
    LOCATION_CATEGORY_REMOTE_PAKISTAN_ACCEPTED,
}


def _pakistani_opportunity_counts(classification_breakdown: dict | None) -> tuple[int, int]:
    """Returns (pakistani_opportunities, pakistan_eligible_remote) from
    a SourceExecution's classification_breakdown - (0, 0) if there is
    none yet (no run has happened) or it predates this field (an older
    run's breakdown simply has an empty "matched_location", not an
    error)."""
    if not classification_breakdown:
        return 0, 0
    matched_location = classification_breakdown.get("matched_location", {})
    pakistani_opportunities = sum(
        count for category, count in matched_location.items() if category in _PAKISTANI_OPPORTUNITY_CATEGORIES
    )
    pakistan_eligible_remote = matched_location.get(LOCATION_CATEGORY_REMOTE_PAKISTAN_ACCEPTED, 0)
    return pakistani_opportunities, pakistan_eligible_remote


def get_last_discovery_run(db: Session) -> DiscoveryRun | None:
    return db.query(DiscoveryRun).order_by(DiscoveryRun.started_at.desc(), DiscoveryRun.id.desc()).first()


def get_source_health(db: Session) -> list[dict]:
    """One entry per configured source, describing its most recent
    attempt and most recent success - not lifetime totals."""
    sources = db.query(JobSource).order_by(JobSource.name).all()
    health = []
    for source in sources:
        latest = (
            db.query(SourceExecution)
            .filter(SourceExecution.source_id == source.id)
            .order_by(SourceExecution.started_at.desc(), SourceExecution.id.desc())
            .first()
        )
        latest_success = (
            db.query(SourceExecution)
            .filter(SourceExecution.source_id == source.id, SourceExecution.status == RunStatus.succeeded)
            .order_by(SourceExecution.started_at.desc(), SourceExecution.id.desc())
            .first()
        )
        pakistani_opportunities, pakistan_eligible_remote = _pakistani_opportunity_counts(
            latest.classification_breakdown if latest else None
        )
        health.append(
            {
                "source_name": source.name,
                "enabled": source.enabled,
                "last_attempted_at": latest.started_at if latest else None,
                "last_successful_at": latest_success.finished_at if latest_success else None,
                "last_status": latest.status.value if latest else None,
                "jobs_fetched": latest.fetched_count if latest else None,
                "jobs_matched": latest.matched_count if latest else None,
                "jobs_created": latest.new_job_count if latest else None,
                "jobs_updated": latest.updated_job_count if latest else None,
                "jobs_duplicates": latest.duplicate_count if latest else None,
                "jobs_rejected_role": latest.rejected_role_count if latest else None,
                "jobs_rejected_level": latest.rejected_level_count if latest else None,
                "jobs_rejected_location": latest.rejected_location_count if latest else None,
                "pakistani_opportunities": pakistani_opportunities,
                "pakistan_eligible_remote": pakistan_eligible_remote,
                "last_error": latest.error_message if latest and latest.status == RunStatus.failed else None,
                "classification_breakdown": latest.classification_breakdown if latest else None,
            }
        )
    return health
