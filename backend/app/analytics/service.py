"""Analytics aggregation (Phase 8 Part B) - every number here is a
live query over real rows, never a fabricated or estimated figure, and
an empty database simply produces zeros/empty lists rather than
placeholder data.
"""

from datetime import date, datetime, timezone

from sqlalchemy import cast, Date, func, select
from sqlalchemy.orm import Session

from app.applications.service import dashboard_stats
from app.models import ApplicationStatus, Job, JobApplication, JobSource

SCORE_BUCKETS = [(0, 25, "0-25"), (25, 50, "25-50"), (50, 75, "50-75"), (75, 100.01, "75-100")]


def _date_filtered_jobs_query(date_from: date | None, date_to: date | None):
    query = select(Job)
    if date_from is not None:
        query = query.where(Job.discovered_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc))
    if date_to is not None:
        query = query.where(Job.discovered_at <= datetime.combine(date_to, datetime.max.time(), tzinfo=timezone.utc))
    return query


def _jobs_by_source(db: Session, date_from: date | None, date_to: date | None) -> list[dict]:
    query = (
        select(JobSource.name, func.count(Job.id))
        .join(Job, Job.source_id == JobSource.id)
        .group_by(JobSource.name)
        .order_by(func.count(Job.id).desc())
    )
    if date_from is not None:
        query = query.where(Job.discovered_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc))
    if date_to is not None:
        query = query.where(Job.discovered_at <= datetime.combine(date_to, datetime.max.time(), tzinfo=timezone.utc))
    return [{"source": name, "count": count} for name, count in db.execute(query).all()]


def _jobs_by_remote_eligibility(db: Session, date_from: date | None, date_to: date | None) -> list[dict]:
    query = select(Job.remote_eligibility, func.count(Job.id)).group_by(Job.remote_eligibility)
    if date_from is not None:
        query = query.where(Job.discovered_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc))
    if date_to is not None:
        query = query.where(Job.discovered_at <= datetime.combine(date_to, datetime.max.time(), tzinfo=timezone.utc))
    return [{"eligibility": eligibility.value, "count": count} for eligibility, count in db.execute(query).all()]


def _jobs_by_score_bucket(db: Session, date_from: date | None, date_to: date | None) -> list[dict]:
    jobs = db.execute(_date_filtered_jobs_query(date_from, date_to)).scalars().all()
    buckets = {label: 0 for _, _, label in SCORE_BUCKETS}
    buckets["unscored"] = 0
    for job in jobs:
        if job.raw_score is None:
            buckets["unscored"] += 1
            continue
        for low, high, label in SCORE_BUCKETS:
            if low <= job.raw_score < high:
                buckets[label] += 1
                break
    return [{"bucket": label, "count": count} for label, count in buckets.items()]


def _jobs_discovered_over_time(db: Session, date_from: date | None, date_to: date | None) -> list[dict]:
    day = cast(Job.discovered_at, Date)
    query = select(day, func.count(Job.id)).group_by(day).order_by(day)
    if date_from is not None:
        query = query.where(Job.discovered_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc))
    if date_to is not None:
        query = query.where(Job.discovered_at <= datetime.combine(date_to, datetime.max.time(), tzinfo=timezone.utc))
    return [{"date": str(d), "count": count} for d, count in db.execute(query).all()]


def _conversion_rate(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return round(numerator / denominator, 3)


def compute_overview(db: Session, date_from: date | None = None, date_to: date | None = None) -> dict:
    total_jobs = db.execute(
        select(func.count()).select_from(_date_filtered_jobs_query(date_from, date_to).subquery())
    ).scalar_one()

    application_counts = dict(
        db.execute(select(JobApplication.status, func.count()).group_by(JobApplication.status)).all()
    )
    applications = dashboard_stats(db)

    return {
        "total_jobs_discovered": total_jobs,
        "jobs_by_source": _jobs_by_source(db, date_from, date_to),
        "jobs_by_remote_eligibility": _jobs_by_remote_eligibility(db, date_from, date_to),
        "jobs_by_score_bucket": _jobs_by_score_bucket(db, date_from, date_to),
        "jobs_discovered_over_time": _jobs_discovered_over_time(db, date_from, date_to),
        "applications": applications,
        "conversion_rates": {
            # Never fabricated/assumed - None when there's no denominator
            # to compute a real rate from (see Phase 7's "never assume
            # rejected = bad match" principle extended to analytics:
            # these are simple funnel ratios, not a quality judgment).
            "saved_to_applied": _conversion_rate(applications["total_applied"], applications["total_saved"]),
            "applied_to_interview": _conversion_rate(
                application_counts.get(ApplicationStatus.interview, 0)
                + application_counts.get(ApplicationStatus.offer, 0),
                applications["total_applied"],
            ),
            "interview_to_offer": _conversion_rate(
                application_counts.get(ApplicationStatus.offer, 0),
                application_counts.get(ApplicationStatus.interview, 0) + application_counts.get(ApplicationStatus.offer, 0),
            ),
        },
    }
