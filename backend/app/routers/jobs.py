import math
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.ai.service import GroqNotConfiguredError, evaluate_job_with_cache
from app.config import settings
from app.db import get_db
from app.dependencies import get_http_client
from app.discovery.eligibility import RemoteEligibility
from app.discovery.filters import FRESHNESS_TIER_MAX_DAYS, posting_age_days
from app.discovery.experience import EXPERIENCE_BUCKETS
from app.models import CandidateProfile, Job, JobApplication, JobMatch, JobRequirements, JobSource, SourceType
from app.schemas import JobAIEvaluationOut, JobMatchOut, JobOut, JobRequirementsOut, PaginatedJobs

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _to_job_out(job: Job) -> JobOut:
    return JobOut(
        id=job.id,
        source_id=job.source_id,
        source_name=job.source.name,
        is_manual_import=job.source.source_type == SourceType.manual_import,
        external_id=job.external_id,
        url=job.url,
        title=job.title,
        company=job.company,
        location=job.location,
        description=job.description,
        posted_at=job.posted_at,
        discovered_at=job.discovered_at,
        last_seen_at=job.last_seen_at,
        remote_eligibility=job.remote_eligibility,
        priority_score=job.priority_score,
        possible_duplicate=job.possible_duplicate,
        posting_age_days=posting_age_days(job.posted_at),
        raw_score=job.raw_score,
        ai_summary=job.ai_summary,
        ai_fit_rationale=job.ai_fit_rationale,
        match=JobMatchOut.model_validate(job.match) if job.match else None,
        ai_evaluation=JobAIEvaluationOut.model_validate(job.ai_evaluation) if job.ai_evaluation else None,
        requirements=JobRequirementsOut.model_validate(job.requirements) if job.requirements else None,
        application_status=job.application.status if job.application else None,
    )


@router.get("", response_model=PaginatedJobs)
def list_jobs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    min_score: float | None = Query(
        None, ge=0, le=100, description="Only return jobs whose rule-based overall match score is at least this."
    ),
    freshness: str = Query(
        "recent",
        pattern="^(recent|extended|all)$",
        description="recent (<=7 days, the existing default), extended (<=30 days), or all (every retained job).",
    ),
    source_id: int | None = Query(None),
    location: str | None = Query(None, min_length=1, description="Case-insensitive substring match on location."),
    remote_eligibility: RemoteEligibility | None = Query(None),
    experience_bucket: str | None = Query(
        None,
        description="Filter by the job's extracted required-experience bucket "
        f"({', '.join(EXPERIENCE_BUCKETS)}). Omit for all experience levels.",
    ),
    db: Session = Depends(get_db),
) -> PaginatedJobs:
    if experience_bucket is not None and experience_bucket not in EXPERIENCE_BUCKETS:
        raise HTTPException(status_code=422, detail=f"experience_bucket must be one of {EXPERIENCE_BUCKETS}")
    base_query = select(Job)
    count_query = select(func.count()).select_from(Job)
    if min_score is not None:
        base_query = base_query.join(JobMatch, JobMatch.job_id == Job.id).where(JobMatch.overall_score >= min_score)
        count_query = count_query.join(JobMatch, JobMatch.job_id == Job.id).where(
            JobMatch.overall_score >= min_score
        )

    max_days = FRESHNESS_TIER_MAX_DAYS.get(freshness, FRESHNESS_TIER_MAX_DAYS["recent"])
    if max_days is not None:
        # A job with an unknown posted_at is never excluded by a
        # freshness tier (see passes_freshness_tier) - there's no
        # fabricated age to judge it by, not even in "recent".
        cutoff = datetime.now(timezone.utc) - timedelta(days=max_days)
        base_query = base_query.where((Job.posted_at >= cutoff) | (Job.posted_at.is_(None)))
        count_query = count_query.where((Job.posted_at >= cutoff) | (Job.posted_at.is_(None)))

    if source_id is not None:
        base_query = base_query.where(Job.source_id == source_id)
        count_query = count_query.where(Job.source_id == source_id)

    if location is not None:
        base_query = base_query.where(Job.location.ilike(f"%{location}%"))
        count_query = count_query.where(Job.location.ilike(f"%{location}%"))

    if remote_eligibility is not None:
        base_query = base_query.where(Job.remote_eligibility == remote_eligibility)
        count_query = count_query.where(Job.remote_eligibility == remote_eligibility)

    if experience_bucket is not None:
        base_query = base_query.join(JobRequirements, JobRequirements.job_id == Job.id).where(
            JobRequirements.years_experience_bucket == experience_bucket
        )
        count_query = count_query.join(JobRequirements, JobRequirements.job_id == Job.id).where(
            JobRequirements.years_experience_bucket == experience_bucket
        )

    total = db.scalar(count_query) or 0
    total_pages = math.ceil(total / page_size) if total else 0

    jobs = (
        db.execute(
            base_query.options(selectinload(Job.source), selectinload(Job.match), selectinload(Job.ai_evaluation), selectinload(Job.requirements), selectinload(Job.application))
            .order_by(Job.priority_score.desc(), Job.discovered_at.desc(), Job.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )

    return PaginatedJobs(
        items=[_to_job_out(job) for job in jobs],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/summary")
def jobs_summary(db: Session = Depends(get_db)) -> dict:
    """Compact counts for the main dashboard's stat strip - the fuller
    breakdown (by source/score/time, conversion rates) lives at
    /analytics/overview; this is just the four headline numbers."""
    total_jobs = db.scalar(select(func.count()).select_from(Job)) or 0

    recent_cutoff = datetime.now(timezone.utc) - timedelta(days=FRESHNESS_TIER_MAX_DAYS["recent"])
    recent_jobs = (
        db.scalar(
            select(func.count())
            .select_from(Job)
            .where((Job.posted_at >= recent_cutoff) | (Job.posted_at.is_(None)))
        )
        or 0
    )

    high_match_jobs = (
        db.scalar(
            select(func.count())
            .select_from(Job)
            .join(JobMatch, JobMatch.job_id == Job.id)
            .where(JobMatch.overall_score >= settings.notification_score_threshold)
        )
        or 0
    )

    saved_jobs = db.scalar(select(func.count()).select_from(JobApplication)) or 0

    return {
        "total_jobs": total_jobs,
        "recent_jobs": recent_jobs,
        "high_match_jobs": high_match_jobs,
        "high_match_threshold": settings.notification_score_threshold,
        "saved_jobs": saved_jobs,
    }


@router.get("/sources")
def list_job_sources(db: Session = Depends(get_db)) -> list[dict]:
    """For the frontend's source filter dropdown - id/name only, no
    provider/identifier internals."""
    sources = db.query(JobSource).order_by(JobSource.name).all()
    return [{"id": s.id, "name": s.name} for s in sources]


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)) -> JobOut:
    job = db.execute(
        select(Job)
        .options(selectinload(Job.source), selectinload(Job.match), selectinload(Job.ai_evaluation), selectinload(Job.requirements), selectinload(Job.application))
        .where(Job.id == job_id)
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return _to_job_out(job)


@router.post("/{job_id}/evaluate", response_model=JobOut)
async def evaluate_job_endpoint(
    job_id: int,
    db: Session = Depends(get_db),
    client: httpx.AsyncClient = Depends(get_http_client),
) -> JobOut:
    """Triggers on-demand Groq AI evaluation for one job (Part C).

    Rule-based matching always runs at discovery time regardless; this
    endpoint is purely for the optional, explicitly-requested AI layer,
    and is cached so re-requesting an unchanged job/profile does not
    re-call Groq.
    """
    job = db.execute(
        select(Job)
        .options(selectinload(Job.source), selectinload(Job.match), selectinload(Job.ai_evaluation), selectinload(Job.requirements), selectinload(Job.application))
        .where(Job.id == job_id)
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    profile = db.query(CandidateProfile).order_by(CandidateProfile.id).first()
    if profile is None:
        raise HTTPException(status_code=400, detail="No candidate profile exists yet")

    try:
        await evaluate_job_with_cache(db, client, job, profile)
    except GroqNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    db.refresh(job)
    return _to_job_out(job)
