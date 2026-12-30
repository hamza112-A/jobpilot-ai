"""Manual job-URL import endpoints (Part B.3) - see app.imports for
why this exists (none of the Pakistani job platforms investigated for
this project have a permitted API or feed)."""

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import select

from app.db import get_db
from app.dependencies import get_http_client
from app.imports.fetcher import fetch_job_preview
from app.imports.service import DuplicateImportError, save_imported_job
from app.models import Job
from app.routers.jobs import _to_job_out
from app.schemas import JobImportConfirmRequest, JobImportPreviewOut, JobImportPreviewRequest, JobOut

router = APIRouter(prefix="/jobs/import", tags=["jobs"])


@router.post("/preview", response_model=JobImportPreviewOut)
async def preview_import(
    request: JobImportPreviewRequest,
    client: httpx.AsyncClient = Depends(get_http_client),
) -> JobImportPreviewOut:
    """Best-effort extraction only - never raises for a page that can't
    be fetched or parsed; the response's `fetch_succeeded`/
    `blocked_reason`/`extraction_method` tell the frontend whether to
    fall back to manual entry for some or all fields."""
    preview = await fetch_job_preview(client, request.url)
    return JobImportPreviewOut(
        fetch_succeeded=preview.fetch_succeeded,
        blocked_reason=preview.blocked_reason,
        extraction_method=preview.extraction_method,
        title=preview.title,
        company=preview.company,
        description=preview.description,
        location=preview.location,
        employment_type=preview.employment_type,
        posted_at=preview.posted_at,
        application_url=preview.application_url,
    )


@router.post("/confirm", response_model=JobOut)
def confirm_import(request: JobImportConfirmRequest, db: Session = Depends(get_db)) -> JobOut:
    """Saves exactly the fields the user reviewed and confirmed - never
    re-fetches the URL itself. Rejects an already-imported URL (409)
    rather than silently creating a duplicate Job row."""
    try:
        job = save_imported_job(
            db,
            url=request.url,
            title=request.title.strip(),
            company=request.company,
            location=request.location,
            description=request.description,
            posted_at=request.posted_at,
        )
    except DuplicateImportError as exc:
        raise HTTPException(
            status_code=409,
            detail={"message": str(exc), "existing_job_id": exc.existing_job_id},
        ) from exc

    job = db.execute(
        select(Job)
        .options(selectinload(Job.source), selectinload(Job.match), selectinload(Job.ai_evaluation), selectinload(Job.requirements), selectinload(Job.application))
        .where(Job.id == job.id)
    ).scalar_one()
    return _to_job_out(job)
