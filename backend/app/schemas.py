from datetime import datetime

from pydantic import BaseModel, ConfigDict


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_id: int
    external_id: str | None = None
    url: str | None = None
    title: str
    company: str | None = None
    location: str | None = None
    description: str | None = None
    posted_at: datetime | None = None
    discovered_at: datetime
    last_seen_at: datetime
    raw_score: float | None = None
    ai_summary: str | None = None
    ai_fit_rationale: str | None = None


class PaginatedJobs(BaseModel):
    items: list[JobOut]
    total: int
    page: int
    page_size: int
    total_pages: int
