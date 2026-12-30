"""Read-only reporting over discovery history, for the scheduler status
endpoint (see app.routers.scheduler). Separate from service.py, which
owns fetching/persisting - this module only ever reads.
"""

from sqlalchemy.orm import Session

from app.models import DiscoveryRun, JobSource, RunStatus, SourceExecution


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
                "jobs_rejected_role": latest.rejected_role_count if latest else None,
                "jobs_rejected_level": latest.rejected_level_count if latest else None,
                "jobs_rejected_location": latest.rejected_location_count if latest else None,
                "last_error": latest.error_message if latest and latest.status == RunStatus.failed else None,
                "classification_breakdown": latest.classification_breakdown if latest else None,
            }
        )
    return health
