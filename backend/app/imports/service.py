"""Persistence for manually-imported jobs (Part B.3).

Mirrors app.discovery.service's save path (eligibility classification,
priority score, requirements extraction, rule-based matching) so a
manually-imported job is scored and displayed exactly like a
discovered one - the only difference is how it entered the database.
The one JobSource row every manually-imported Job points at (see
get_or_create_manual_import_source) is what lets the dashboard tell
discovered and manually-imported jobs apart (via a dedicated
`is_manual_import` flag on JobOut - see app.routers.jobs), without a
new column on Job itself.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from app.discovery.eligibility import eligibility_from_free_text
from app.discovery.filters import compute_priority_score
from app.matching.requirements_service import compute_and_save_requirements
from app.matching.service import compute_and_save_match, get_or_create_weights
from app.models import CandidateProfile, Job, JobSource, SourceType

MANUAL_IMPORT_PROVIDER = "manual"
MANUAL_IMPORT_SOURCE_NAME = "Manual Import"


class DuplicateImportError(Exception):
    """Raised when the given URL was already imported - the existing
    job's id is attached so the caller/UI can link straight to it
    rather than silently creating a second copy."""

    def __init__(self, existing_job_id: int):
        self.existing_job_id = existing_job_id
        super().__init__(f"A job with this URL has already been imported (job id {existing_job_id}).")


def get_or_create_manual_import_source(db: Session) -> JobSource:
    source = db.query(JobSource).filter(JobSource.provider == MANUAL_IMPORT_PROVIDER).one_or_none()
    if source is None:
        source = JobSource(
            name=MANUAL_IMPORT_SOURCE_NAME,
            source_type=SourceType.manual_import,
            provider=MANUAL_IMPORT_PROVIDER,
            identifier="manual",
            enabled=True,
        )
        db.add(source)
        db.commit()
        db.refresh(source)
    return source


def save_imported_job(
    db: Session,
    *,
    url: str,
    title: str,
    company: str | None,
    location: str | None,
    description: str | None,
    posted_at: datetime | None,
) -> Job:
    """Saves one user-reviewed job. Deduplicated on the URL itself
    (every manually-imported job's `external_id` is its URL) - the
    same partial-unique-index mechanism app.discovery.service relies
    on for its sources, just keyed by URL instead of a source's own
    external id, since a pasted URL IS this source's stable identity."""
    source = get_or_create_manual_import_source(db)

    existing = db.query(Job).filter(Job.source_id == source.id, Job.external_id == url).one_or_none()
    if existing is not None:
        raise DuplicateImportError(existing.id)

    eligibility = eligibility_from_free_text(location)
    priority_score = compute_priority_score(eligibility, location)

    job = Job(
        source_id=source.id,
        external_id=url,
        url=url,
        title=title,
        company=company,
        location=location,
        description=description,
        posted_at=posted_at,
        remote_eligibility=eligibility,
        priority_score=priority_score,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    compute_and_save_requirements(db, job)
    db.commit()

    profile = db.query(CandidateProfile).order_by(CandidateProfile.id).first()
    if profile is not None:
        weights = get_or_create_weights(db)
        compute_and_save_match(db, profile, job, weights)
        db.commit()

    db.refresh(job)
    return job
