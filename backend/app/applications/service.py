"""Application tracking (Phase 5): a thin logging/kanban layer over an
existing discovered Job - never an automation feature. Nothing here
ever submits anything to a real job site; it only records what the
user tells it about their own, manually-taken actions.
"""

import csv
import io
import math

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import ApplicationNote, ApplicationStatus, ApplicationStatusHistory, Job, JobApplication, utcnow


class JobNotFoundError(Exception):
    """Raised when creating an application for a job_id that doesn't exist."""


class DuplicateApplicationError(Exception):
    """Raised when a job already has an application - at most one per
    job, per Part A's "avoid duplicate records" requirement."""


def _with_relations(query):
    return query.options(
        selectinload(JobApplication.job).selectinload(Job.source),
        selectinload(JobApplication.job).selectinload(Job.match),
        selectinload(JobApplication.job).selectinload(Job.ai_evaluation),
        selectinload(JobApplication.notes),
        selectinload(JobApplication.status_history),
    )


def get_application(db: Session, application_id: int) -> JobApplication | None:
    return db.execute(
        _with_relations(select(JobApplication)).where(JobApplication.id == application_id)
    ).scalar_one_or_none()


def create_application(db: Session, job_id: int, status: ApplicationStatus) -> JobApplication:
    job = db.get(Job, job_id)
    if job is None:
        raise JobNotFoundError(f"No job with id {job_id}")

    existing = db.query(JobApplication).filter(JobApplication.job_id == job_id).one_or_none()
    if existing is not None:
        raise DuplicateApplicationError(f"Job {job_id} already has an application")

    application = JobApplication(job_id=job_id, status=status, job_url=job.url)
    db.add(application)
    db.flush()  # assigns application.id for the history row below

    db.add(ApplicationStatusHistory(application_id=application.id, from_status=None, to_status=status))
    db.commit()

    return get_application(db, application.id)  # reload with relations


def update_application(
    db: Session,
    application: JobApplication,
    *,
    status: ApplicationStatus | None,
    status_note: str | None,
    job_url: str | None,
    applied_at,
    deadline,
    interview_at,
    assessment_at,
) -> JobApplication:
    if status is not None and status != application.status:
        db.add(
            ApplicationStatusHistory(
                application_id=application.id,
                from_status=application.status,
                to_status=status,
                note=status_note,
            )
        )
        application.status = status
        # A convenience default, never an invented date: only fills
        # applied_at automatically on the real transition into
        # "applied", and only if the user hasn't already supplied or
        # previously recorded one.
        if status == ApplicationStatus.applied and application.applied_at is None and applied_at is None:
            application.applied_at = utcnow()

    if job_url is not None:
        application.job_url = job_url
    if applied_at is not None:
        application.applied_at = applied_at
    if deadline is not None:
        application.deadline = deadline
    if interview_at is not None:
        application.interview_at = interview_at
    if assessment_at is not None:
        application.assessment_at = assessment_at

    db.commit()
    return get_application(db, application.id)


def delete_application(db: Session, application: JobApplication) -> None:
    db.delete(application)
    db.commit()


def add_note(db: Session, application: JobApplication, content: str) -> ApplicationNote:
    note = ApplicationNote(application_id=application.id, content=content)
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


def get_note(db: Session, application_id: int, note_id: int) -> ApplicationNote | None:
    return (
        db.query(ApplicationNote)
        .filter(ApplicationNote.id == note_id, ApplicationNote.application_id == application_id)
        .one_or_none()
    )


def update_note(db: Session, note: ApplicationNote, content: str) -> ApplicationNote:
    note.content = content
    db.commit()
    db.refresh(note)
    return note


def list_applications(
    db: Session,
    *,
    status: ApplicationStatus | None,
    search: str | None,
    page: int,
    page_size: int,
):
    query = select(JobApplication)
    count_query = select(func.count()).select_from(JobApplication)

    if status is not None:
        query = query.where(JobApplication.status == status)
        count_query = count_query.where(JobApplication.status == status)

    if search:
        pattern = f"%{search.lower()}%"
        query = query.join(Job, Job.id == JobApplication.job_id).where(
            or_(func.lower(Job.title).like(pattern), func.lower(Job.company).like(pattern))
        )
        count_query = count_query.join(Job, Job.id == JobApplication.job_id).where(
            or_(func.lower(Job.title).like(pattern), func.lower(Job.company).like(pattern))
        )

    total = db.scalar(count_query) or 0
    total_pages = math.ceil(total / page_size) if total else 0

    items = (
        db.execute(
            _with_relations(query)
            .order_by(JobApplication.updated_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return items, total, total_pages


def dashboard_stats(db: Session) -> dict:
    """Pulled live from the database every time, not cached or
    denormalized - with the small row counts expected for a
    single-user MVP, a direct count query is simplest and always
    exactly matches the underlying records (Part D)."""
    counts = dict(
        db.execute(
            select(JobApplication.status, func.count()).group_by(JobApplication.status)
        ).all()
    )
    total_saved = sum(counts.values())
    total_applied = sum(
        counts.get(s, 0)
        for s in (
            ApplicationStatus.applied,
            ApplicationStatus.assessment,
            ApplicationStatus.interview,
            ApplicationStatus.offer,
            ApplicationStatus.rejected,
        )
    )
    return {
        "total_saved": total_saved,
        "total_applied": total_applied,
        "active_interviews": counts.get(ApplicationStatus.interview, 0),
        "active_assessments": counts.get(ApplicationStatus.assessment, 0),
        "offers": counts.get(ApplicationStatus.offer, 0),
        "rejections": counts.get(ApplicationStatus.rejected, 0),
    }


CSV_COLUMNS = [
    "title",
    "company",
    "location",
    "source",
    "url",
    "status",
    "applied_at",
    "last_updated",
    "notes",
]


def export_applications_csv(db: Session) -> str:
    """Every tracked application, one row per application - real,
    stored data only, never fabricated for a missing field (a job with
    no recorded location/applied_at exports as an empty cell)."""
    applications = (
        db.execute(_with_relations(select(JobApplication).order_by(JobApplication.created_at)))
        .scalars()
        .all()
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    for application in applications:
        job = application.job
        notes_combined = " | ".join(n.content for n in application.notes)
        writer.writerow(
            [
                job.title,
                job.company or "",
                job.location or "",
                job.source.name,
                job.url or "",
                application.status.value,
                application.applied_at.isoformat() if application.applied_at else "",
                application.updated_at.isoformat(),
                notes_combined,
            ]
        )
    return buffer.getvalue()
