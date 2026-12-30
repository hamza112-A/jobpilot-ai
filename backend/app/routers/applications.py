from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.applications.service import (
    DuplicateApplicationError,
    JobNotFoundError,
    add_note,
    create_application,
    dashboard_stats,
    delete_application,
    export_applications_csv,
    get_application,
    get_note,
    list_applications,
    update_application,
    update_note,
)
from app.db import get_db
from app.models import ApplicationStatus, JobApplication
from app.routers.jobs import _to_job_out
from app.schemas import (
    ApplicationDashboardOut,
    ApplicationNoteCreate,
    ApplicationNoteOut,
    ApplicationNoteUpdate,
    ApplicationStatusHistoryOut,
    JobApplicationCreate,
    JobApplicationOut,
    JobApplicationUpdate,
    PaginatedApplications,
)

router = APIRouter(prefix="/applications", tags=["applications"])


def _to_application_out(application: JobApplication) -> JobApplicationOut:
    return JobApplicationOut(
        id=application.id,
        job_id=application.job_id,
        job=_to_job_out(application.job),
        status=application.status,
        job_url=application.job_url,
        applied_at=application.applied_at,
        deadline=application.deadline,
        interview_at=application.interview_at,
        assessment_at=application.assessment_at,
        notes=[ApplicationNoteOut.model_validate(n) for n in application.notes],
        status_history=[ApplicationStatusHistoryOut.model_validate(h) for h in application.status_history],
        created_at=application.created_at,
        updated_at=application.updated_at,
    )


def _get_or_404(db: Session, application_id: int) -> JobApplication:
    application = get_application(db, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return application


@router.get("/dashboard", response_model=ApplicationDashboardOut)
def get_dashboard(db: Session = Depends(get_db)) -> ApplicationDashboardOut:
    return ApplicationDashboardOut(**dashboard_stats(db))


@router.get("/export.csv")
def export_applications_endpoint(db: Session = Depends(get_db)) -> PlainTextResponse:
    csv_content = export_applications_csv(db)
    return PlainTextResponse(
        csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=jobpilot_applications.csv"},
    )


@router.get("", response_model=PaginatedApplications)
def list_applications_endpoint(
    status: ApplicationStatus | None = Query(None),
    search: str | None = Query(None, min_length=1),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PaginatedApplications:
    items, total, total_pages = list_applications(db, status=status, search=search, page=page, page_size=page_size)
    return PaginatedApplications(
        items=[_to_application_out(a) for a in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post("", response_model=JobApplicationOut, status_code=201)
def create_application_endpoint(data: JobApplicationCreate, db: Session = Depends(get_db)) -> JobApplicationOut:
    try:
        application = create_application(db, data.job_id, data.status)
    except JobNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DuplicateApplicationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _to_application_out(application)


@router.get("/{application_id}", response_model=JobApplicationOut)
def get_application_endpoint(application_id: int, db: Session = Depends(get_db)) -> JobApplicationOut:
    return _to_application_out(_get_or_404(db, application_id))


@router.patch("/{application_id}", response_model=JobApplicationOut)
def update_application_endpoint(
    application_id: int, data: JobApplicationUpdate, db: Session = Depends(get_db)
) -> JobApplicationOut:
    application = _get_or_404(db, application_id)
    application = update_application(
        db,
        application,
        status=data.status,
        status_note=data.status_note,
        job_url=data.job_url,
        applied_at=data.applied_at,
        deadline=data.deadline,
        interview_at=data.interview_at,
        assessment_at=data.assessment_at,
    )
    return _to_application_out(application)


@router.delete("/{application_id}", status_code=204)
def delete_application_endpoint(application_id: int, db: Session = Depends(get_db)) -> None:
    application = _get_or_404(db, application_id)
    delete_application(db, application)


@router.get("/{application_id}/history", response_model=list[ApplicationStatusHistoryOut])
def get_history_endpoint(application_id: int, db: Session = Depends(get_db)) -> list[ApplicationStatusHistoryOut]:
    application = _get_or_404(db, application_id)
    return [ApplicationStatusHistoryOut.model_validate(h) for h in application.status_history]


@router.post("/{application_id}/notes", response_model=ApplicationNoteOut, status_code=201)
def add_note_endpoint(
    application_id: int, data: ApplicationNoteCreate, db: Session = Depends(get_db)
) -> ApplicationNoteOut:
    application = _get_or_404(db, application_id)
    note = add_note(db, application, data.content)
    return ApplicationNoteOut.model_validate(note)


@router.patch("/{application_id}/notes/{note_id}", response_model=ApplicationNoteOut)
def update_note_endpoint(
    application_id: int, note_id: int, data: ApplicationNoteUpdate, db: Session = Depends(get_db)
) -> ApplicationNoteOut:
    _get_or_404(db, application_id)
    note = get_note(db, application_id, note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found")
    note = update_note(db, note, data.content)
    return ApplicationNoteOut.model_validate(note)
