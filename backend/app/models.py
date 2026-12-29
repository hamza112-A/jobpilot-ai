import enum
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.discovery.eligibility import RemoteEligibility


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SourceType(str, enum.Enum):
    api = "api"
    rss = "rss"
    playwright = "playwright"


class TriggeredBy(str, enum.Enum):
    scheduler = "scheduler"
    manual = "manual"


class RunStatus(str, enum.Enum):
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


class JobSource(Base):
    """A configured job source (API, RSS feed, or Playwright-scraped page)."""

    __tablename__ = "job_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    source_type: Mapped[SourceType] = mapped_column(
        SAEnum(SourceType, name="source_type", native_enum=False, create_constraint=True), nullable=False
    )
    # Which adapter class handles this source (e.g. "greenhouse", "lever"),
    # and the board token / company slug that adapter needs to build its
    # request. Kept separate from source_type, which only describes the
    # fetch *mechanism* (api/rss/playwright).
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    poll_interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=360)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    jobs: Mapped[list["Job"]] = relationship(back_populates="source")
    executions: Mapped[list["SourceExecution"]] = relationship(back_populates="source")

    __table_args__ = (Index("uq_job_sources_provider_identifier", "provider", "identifier", unique=True),)


class Job(Base):
    """A single job posting, normalized from a source.

    Deduplication is enforced at the database level via two partial unique
    indexes (see __table_args__): one on (source_id, external_id) for
    sources that provide a stable external ID, and one on
    (source_id, url_hash) as a fallback for sources that don't. A NULL in
    either column is excluded from its index, so rows with no external_id
    are not deduplicated by that index (and likewise for url_hash) -
    matching Postgres's standard "NULL != NULL" semantics.
    """

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("job_sources.id", ondelete="CASCADE"), nullable=False
    )

    external_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    url_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    title: Mapped[str] = mapped_column(String(512), nullable=False)
    company: Mapped[str | None] = mapped_column(String(255), nullable=True)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # When the employer published it (if known from source data).
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # When JobPilot AI first inserted this row.
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    # Updated every time a later fetch encounters this same job again.
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    raw_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_fit_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Structured remote-work eligibility (see app.discovery.eligibility) -
    # distinct from `location`'s free text, since "Remote" alone never
    # implies worldwide eligibility.
    remote_eligibility: Mapped[RemoteEligibility] = mapped_column(
        SAEnum(RemoteEligibility, name="remote_eligibility", native_enum=False, create_constraint=True),
        nullable=False,
        default=RemoteEligibility.unknown,
    )
    # Ranking weight only (see discovery.filters.compute_priority_score) -
    # never used to exclude a job from being saved.
    priority_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    source: Mapped["JobSource"] = relationship(back_populates="jobs")

    __table_args__ = (
        Index(
            "uq_jobs_source_external_id",
            "source_id",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
        Index(
            "uq_jobs_source_url_hash",
            "source_id",
            "url_hash",
            unique=True,
            postgresql_where=text("url_hash IS NOT NULL"),
        ),
        Index("ix_jobs_discovered_at", "discovered_at"),
    )


class DiscoveryRun(Base):
    """One overall discovery cycle, which may fan out to multiple sources."""

    __tablename__ = "discovery_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    triggered_by: Mapped[TriggeredBy] = mapped_column(
        SAEnum(TriggeredBy, name="triggered_by", native_enum=False, create_constraint=True), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[RunStatus] = mapped_column(
        SAEnum(RunStatus, name="discovery_run_status", native_enum=False, create_constraint=True),
        nullable=False,
        default=RunStatus.running,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    executions: Mapped[list["SourceExecution"]] = relationship(back_populates="discovery_run")

    __table_args__ = (
        # Mirrors the SourceExecution run-lock below: 'running' is the only
        # value every such row shares, so uniqueness on `status` restricted
        # to that value means at most one DiscoveryRun can be in progress at
        # a time, whether it was triggered by the scheduler or manually.
        Index(
            "uq_discovery_runs_single_running",
            "status",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )


class SourceExecution(Base):
    """One source's fetch attempt within a DiscoveryRun.

    A partial unique index on source_id, scoped to status = 'running',
    is the database-level run-lock described in the architecture doc: it
    makes it impossible for two executions of the same source to be
    'running' at once, regardless of whether they were triggered by the
    scheduler or a manual request.
    """

    __tablename__ = "source_executions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    discovery_run_id: Mapped[int] = mapped_column(
        ForeignKey("discovery_runs.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[int] = mapped_column(
        ForeignKey("job_sources.id", ondelete="CASCADE"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[RunStatus] = mapped_column(
        SAEnum(RunStatus, name="source_execution_status", native_enum=False, create_constraint=True),
        nullable=False,
        default=RunStatus.running,
    )
    # Point-in-time counts from this specific attempt - how many postings
    # the source returned, and how many of the matching ones were brand
    # new vs. already-known rows that were touched/refreshed.
    fetched_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_job_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_job_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    discovery_run: Mapped["DiscoveryRun"] = relationship(back_populates="executions")
    source: Mapped["JobSource"] = relationship(back_populates="executions")

    __table_args__ = (
        Index(
            "uq_source_executions_running_source",
            "source_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )
