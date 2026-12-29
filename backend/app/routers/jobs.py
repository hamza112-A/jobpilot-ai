import math

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Job
from app.schemas import JobOut, PaginatedJobs

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _to_job_out(job: Job) -> JobOut:
    return JobOut(
        id=job.id,
        source_id=job.source_id,
        source_name=job.source.name,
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
        raw_score=job.raw_score,
        ai_summary=job.ai_summary,
        ai_fit_rationale=job.ai_fit_rationale,
    )


@router.get("", response_model=PaginatedJobs)
def list_jobs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PaginatedJobs:
    total = db.scalar(select(func.count()).select_from(Job)) or 0
    total_pages = math.ceil(total / page_size) if total else 0

    jobs = (
        db.execute(
            select(Job)
            .options(selectinload(Job.source))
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


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)) -> JobOut:
    job = db.execute(
        select(Job).options(selectinload(Job.source)).where(Job.id == job_id)
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return _to_job_out(job)
