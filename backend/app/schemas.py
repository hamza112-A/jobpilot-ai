from datetime import datetime

from pydantic import BaseModel, ConfigDict, model_validator

from app.discovery.eligibility import RemoteEligibility
from app.models import (
    AIEvaluationStatus,
    ApplicationRecommendation,
    ApplicationStatus,
    CandidateExperienceLevel,
    EmploymentType,
    RemotePreference,
    SeniorityLevel,
)


class JobMatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    overall_score: float
    skill_score: float
    role_seniority_score: float
    location_score: float
    suitability_score: float
    matching_skills: list[str]
    missing_skills: list[str]
    explanation: str
    computed_at: datetime


class JobAIEvaluationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: AIEvaluationStatus
    model_used: str
    overall_assessment: str | None = None
    matching_skills: list[str] = []
    missing_skills: list[str] = []
    experience_compatibility: str | None = None
    location_eligibility: str | None = None
    application_recommendation: ApplicationRecommendation | None = None
    explanation: str | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class JobRequirementsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    years_experience_min: float | None = None
    years_experience_max: float | None = None
    years_experience_text: str | None = None
    years_experience_bucket: str = "unknown"
    education_requirement: str | None = None
    employment_type: EmploymentType | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    sponsorship_note: str | None = None
    application_deadline_text: str | None = None
    quality_warnings: list[str] = []


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_id: int
    source_name: str
    # True only for jobs saved through the manual URL-import workflow
    # (see app.imports) - lets the dashboard clearly distinguish those
    # from automatically discovered jobs without the user having to
    # infer it from source_name.
    is_manual_import: bool = False
    external_id: str | None = None
    url: str | None = None
    title: str
    company: str | None = None
    location: str | None = None
    description: str | None = None
    posted_at: datetime | None = None
    discovered_at: datetime
    last_seen_at: datetime
    remote_eligibility: RemoteEligibility
    priority_score: float
    possible_duplicate: bool
    # Computed from posted_at only - None whenever posted_at itself is
    # unknown, never derived from discovered_at/last_seen_at.
    posting_age_days: int | None = None
    raw_score: float | None = None
    ai_summary: str | None = None
    ai_fit_rationale: str | None = None
    match: JobMatchOut | None = None
    ai_evaluation: JobAIEvaluationOut | None = None
    requirements: JobRequirementsOut | None = None
    # Lightweight status flag only - the full application record (notes,
    # history, dates) is fetched separately via /applications, so the
    # plain jobs list stays cheap even once many jobs are tracked.
    application_status: ApplicationStatus | None = None


class PaginatedJobs(BaseModel):
    items: list[JobOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class JobImportPreviewRequest(BaseModel):
    url: str


class JobImportPreviewOut(BaseModel):
    """What app.imports.fetcher could extract from the given URL, for
    the user to review before saving - see Part B.3's "review before
    saving" requirement. `fetch_succeeded=False` (or
    `extraction_method=None`) means the UI should fall back to fully
    manual entry for whichever fields came back None, never invent
    a plausible-looking value for them."""

    fetch_succeeded: bool
    blocked_reason: str | None = None
    extraction_method: str | None = None
    title: str | None = None
    company: str | None = None
    description: str | None = None
    location: str | None = None
    employment_type: EmploymentType | None = None
    posted_at: datetime | None = None
    application_url: str | None = None


class JobImportConfirmRequest(BaseModel):
    """The user-reviewed (and possibly hand-edited/hand-filled) final
    fields to save - always sent explicitly, never re-fetched, so what
    gets saved is exactly what the user confirmed, not a second,
    possibly-different live fetch of the same URL."""

    url: str
    title: str
    company: str | None = None
    location: str | None = None
    description: str | None = None
    posted_at: datetime | None = None

    @model_validator(mode="after")
    def _title_required(self) -> "JobImportConfirmRequest":
        if not self.title or not self.title.strip():
            raise ValueError("title is required")
        return self


class EmailExtractUrlsRequest(BaseModel):
    """Raw email content (HTML or plain text) pasted or uploaded by the
    user - see app.imports.email_parser for why this only extracts
    candidate URLs rather than parsing fields directly out of the
    email body."""

    content: str


class EmailExtractUrlsOut(BaseModel):
    urls: list[str]


class EmailPollResultOut(BaseModel):
    """One entry per recent email that contained at least one
    recognized job-posting URL. Always [] (never an error) when IMAP
    ingestion isn't configured - see app.imports.email_poller.is_configured."""

    configured: bool
    messages: list[dict]


class LastDiscoveryRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    triggered_by: str
    status: str
    started_at: datetime
    finished_at: datetime | None = None


class SourceHealthOut(BaseModel):
    source_name: str
    enabled: bool
    last_attempted_at: datetime | None = None
    last_successful_at: datetime | None = None
    last_status: str | None = None
    jobs_fetched: int | None = None
    jobs_matched: int | None = None
    jobs_created: int | None = None
    jobs_updated: int | None = None
    # Of jobs_created, how many were flagged as a likely duplicate of
    # a job already known from a different source.
    jobs_duplicates: int | None = None
    # A breakdown of why fetched postings were *not* saved, from the
    # most recent run - never shown as "the problem" in isolation,
    # since a healthy run can legitimately reject everything (e.g. no
    # current posting happens to match this profile's role/level).
    jobs_rejected_role: int | None = None
    jobs_rejected_level: int | None = None
    jobs_rejected_location: int | None = None
    # Of this run's matched/saved postings only (never counting a
    # posting that was itself rejected) - how many are a real,
    # physical or remote-eligible opportunity for a Pakistan-based
    # candidate. See app.discovery.health for exactly which location
    # categories make up each number.
    pakistani_opportunities: int = 0
    pakistan_eligible_remote: int = 0
    # Only ever the plain exception text/type already stored for this
    # execution (see app.discovery.service) - never a traceback, never
    # request headers or any configured secret, since no adapter sends
    # one in the first place.
    last_error: str | None = None
    # Role/seniority/location classification counts plus a handful of
    # representative rejected titles (see
    # app.discovery.service._record_classification) - only ever job
    # titles and free-text locations, the same fields a job's own
    # public listing already shows. None before any run has happened.
    classification_breakdown: dict | None = None


class SchedulerStatusOut(BaseModel):
    scheduler_active: bool
    next_run_at: datetime | None = None
    interval_hours: int
    last_discovery_run: LastDiscoveryRunOut | None = None
    sources: list[SourceHealthOut]


class EducationEntry(BaseModel):
    degree: str
    institution: str
    field_of_study: str | None = None
    start_year: int | None = None
    end_year: int | None = None


class ExperienceEntry(BaseModel):
    title: str
    company: str
    start_date: str | None = None
    end_date: str | None = None
    description: str | None = None


class ProjectEntry(BaseModel):
    name: str
    description: str | None = None
    technologies: list[str] = []
    url: str | None = None


class CandidateProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    education: list[EducationEntry]
    skills: list[str]
    experience: list[ExperienceEntry]
    projects: list[ProjectEntry]
    preferred_roles: list[str]
    preferred_locations: list[str]
    seniority: SeniorityLevel | None
    experience_level: CandidateExperienceLevel | None
    remote_preference: RemotePreference
    salary_expectation_min: float | None
    salary_expectation_max: float | None
    salary_currency: str | None
    created_at: datetime
    updated_at: datetime


class CandidateProfileUpdate(BaseModel):
    """Full replace - the profile editor always sends the complete,
    current state of every field, per the "never invent" constraint:
    nothing here is ever defaulted to fabricated content, only to an
    empty/unset value."""

    education: list[EducationEntry] = []
    skills: list[str] = []
    experience: list[ExperienceEntry] = []
    projects: list[ProjectEntry] = []
    preferred_roles: list[str] = []
    preferred_locations: list[str] = []
    seniority: SeniorityLevel | None = None
    experience_level: CandidateExperienceLevel | None = None
    remote_preference: RemotePreference = RemotePreference.no_preference
    salary_expectation_min: float | None = None
    salary_expectation_max: float | None = None
    salary_currency: str | None = None


class MatchingWeightsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    skill_weight: float
    role_seniority_weight: float
    location_weight: float
    suitability_weight: float
    updated_at: datetime


class MatchingWeightsUpdate(BaseModel):
    skill_weight: float
    role_seniority_weight: float
    location_weight: float
    suitability_weight: float

    @model_validator(mode="after")
    def _weights_must_sum_to_one(self) -> "MatchingWeightsUpdate":
        total = (
            self.skill_weight
            + self.role_seniority_weight
            + self.location_weight
            + self.suitability_weight
        )
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"Weights must sum to 1.0, got {total}")
        return self


class ApplicationNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    content: str
    created_at: datetime
    updated_at: datetime


class ApplicationNoteCreate(BaseModel):
    content: str


class ApplicationNoteUpdate(BaseModel):
    content: str


class ApplicationStatusHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus
    note: str | None
    changed_at: datetime


class JobApplicationOut(BaseModel):
    id: int
    job_id: int
    job: JobOut
    status: ApplicationStatus
    job_url: str | None
    applied_at: datetime | None
    deadline: datetime | None
    interview_at: datetime | None
    assessment_at: datetime | None
    notes: list[ApplicationNoteOut]
    status_history: list[ApplicationStatusHistoryOut]
    created_at: datetime
    updated_at: datetime


class JobApplicationCreate(BaseModel):
    job_id: int
    status: ApplicationStatus = ApplicationStatus.interested


class JobApplicationUpdate(BaseModel):
    """Partial update - only fields actually sent are changed. A
    `status` change is recorded in status_history automatically; an
    optional `status_note` is attached to that one history entry, not
    stored anywhere else."""

    status: ApplicationStatus | None = None
    status_note: str | None = None
    job_url: str | None = None
    applied_at: datetime | None = None
    deadline: datetime | None = None
    interview_at: datetime | None = None
    assessment_at: datetime | None = None


class PaginatedApplications(BaseModel):
    items: list[JobApplicationOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class ApplicationDashboardOut(BaseModel):
    total_saved: int
    total_applied: int
    active_interviews: int
    active_assessments: int
    offers: int
    rejections: int
