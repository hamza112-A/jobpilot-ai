from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.discovery.eligibility import RemoteEligibility


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_id: int
    source_name: str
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
    raw_score: float | None = None
    ai_summary: str | None = None
    ai_fit_rationale: str | None = None


class PaginatedJobs(BaseModel):
    items: list[JobOut]
    total: int
    page: int
    page_size: int
    total_pages: int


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
    jobs_created: int | None = None
    jobs_updated: int | None = None


class SchedulerStatusOut(BaseModel):
    scheduler_active: bool
    next_run_at: datetime | None = None
    interval_hours: int
    last_discovery_run: LastDiscoveryRunOut | None = None
    sources: list[SourceHealthOut]
