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
    JSON,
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
    # The one JobSource row used by app.imports for every manually
    # imported job (Part B.3) - not a fetch mechanism the discovery
    # adapter registry dispatches to (see app.sources.registry), since
    # these jobs are added one at a time by the user, not fetched in
    # bulk from a configured board.
    manual_import = "manual_import"


class TriggeredBy(str, enum.Enum):
    scheduler = "scheduler"
    manual = "manual"


class RunStatus(str, enum.Enum):
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


class SeniorityLevel(str, enum.Enum):
    intern = "intern"
    fresh_graduate = "fresh_graduate"
    junior = "junior"
    entry_level = "entry_level"
    mid_level = "mid_level"
    senior = "senior"


class CandidateExperienceLevel(str, enum.Enum):
    """How much professional experience the candidate themselves has -
    distinct from `SeniorityLevel`, which is the kind of *role* they're
    looking for (an intern-seeking candidate and a fresh graduate both
    have 0 years of experience, but may want different role titles).
    Also distinct from a job's own *required* years, extracted
    separately by app.matching.extraction - never conflate "how
    experienced is this candidate" with "how much experience does this
    job ask for"; app.matching.scoring.compute_experience_compatibility
    is the one place that compares the two.

    Values deliberately reuse the same bucket vocabulary as
    app.discovery.experience (no_experience/0-1/1-2/2-3/3+), plus one
    candidate-only value, "any", for "no preference, don't score this".
    """

    no_experience = "no_experience"
    range_0_1 = "0-1"
    range_1_2 = "1-2"
    range_2_3 = "2-3"
    range_3_plus = "3+"
    any = "any"


class RemotePreference(str, enum.Enum):
    remote_only = "remote_only"
    hybrid = "hybrid"
    onsite = "onsite"
    no_preference = "no_preference"


class ApplicationRecommendation(str, enum.Enum):
    apply = "apply"
    maybe = "maybe"
    skip = "skip"


class AIEvaluationStatus(str, enum.Enum):
    succeeded = "succeeded"
    failed = "failed"


class EmploymentType(str, enum.Enum):
    full_time = "full_time"
    part_time = "part_time"
    contract = "contract"
    internship = "internship"
    temporary = "temporary"


class ApplicationStatus(str, enum.Enum):
    interested = "interested"
    to_apply = "to_apply"
    applied = "applied"
    assessment = "assessment"
    interview = "interview"
    rejected = "rejected"
    offer = "offer"
    withdrawn = "withdrawn"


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

    # Denormalized mirrors of JobMatch.overall_score / JobAIEvaluation's
    # explanation+assessment - kept in sync whenever those are computed,
    # so the plain jobs list can show them without a join; the full
    # breakdown lives on `match`/`ai_evaluation` below.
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

    # Phase 6 cross-source duplicate detection (see
    # app.discovery.duplicates): true when another job from a
    # *different* source has the same normalized title+company. A
    # flag only, never exclusionary - both rows are kept and shown,
    # since this is a conservative exact-match heuristic that can miss
    # real duplicates (different phrasing) and should never silently
    # drop a posting on a false positive.
    possible_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Phase 8 notifications: set once this job has been included in a
    # sent notification digest, so it's never notified about twice.
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    source: Mapped["JobSource"] = relationship(back_populates="jobs")
    match: Mapped["JobMatch | None"] = relationship(back_populates="job", uselist=False)
    ai_evaluation: Mapped["JobAIEvaluation | None"] = relationship(back_populates="job", uselist=False)
    application: Mapped["JobApplication | None"] = relationship(back_populates="job", uselist=False)
    requirements: Mapped["JobRequirements | None"] = relationship(back_populates="job", uselist=False)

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
    # Of new_job_count, how many were flagged as a likely cross-source
    # duplicate of a job already known from a different source (see
    # app.discovery.duplicates.find_cross_source_duplicate) - tracked
    # separately per Part D's "Duplicates" diagnostic requirement,
    # rather than only being visible on the Job rows themselves.
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Discovery diagnostics: a per-reason breakdown of every fetched
    # posting that did NOT get saved, plus how many did (matched_count)
    # - so "why are there zero jobs" is answerable from real run data,
    # not a one-off investigation script. See app.discovery.filters.
    # classify_rejection for exactly what each reason means.
    matched_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_role_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_level_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_location_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Richer, modular breakdown for the same run: role/seniority/location
    # classification counts (see app.discovery.filters.classify_posting)
    # plus a handful of representative rejected titles, so false
    # negatives can be spotted from real run data instead of a one-off
    # script. Kept as one JSON blob rather than a growing set of integer
    # columns per bucket, since the bucket set itself (e.g. experience
    # ranges, the nine location categories) is defined in Python, not the
    # schema - adding a new bucket there never needs a migration. Never
    # contains anything sensitive: titles and free-text locations only,
    # the same fields already shown on a job's own public listing.
    classification_breakdown: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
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


class CandidateProfile(Base):
    """The user's own profile (single-user MVP - exactly one row).

    Every field here is filled in by the user themselves, through the
    profile editor or the seed migration (which leaves everything empty
    rather than inventing any placeholder content) - never fabricated
    by this system. Structured lists (education/experience/projects/
    skills/preferred_roles/preferred_locations) are stored as JSON since
    they are read and written as a whole by the profile editor, never
    queried into individually.
    """

    __tablename__ = "candidate_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    education: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    experience: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    projects: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    preferred_roles: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    preferred_locations: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    seniority: Mapped[SeniorityLevel | None] = mapped_column(
        SAEnum(SeniorityLevel, name="seniority_level", native_enum=False, create_constraint=True),
        nullable=True,
    )
    # The candidate's own experience, for matching against a job's
    # *required* years (see CandidateExperienceLevel's docstring) -
    # None means not set, shown and treated the same as "any".
    experience_level: Mapped[CandidateExperienceLevel | None] = mapped_column(
        SAEnum(
            CandidateExperienceLevel,
            name="candidate_experience_level",
            native_enum=False,
            create_constraint=True,
            # Without this, SQLAlchemy's generic Enum type persists each
            # member's Python *name* (e.g. "range_0_1"), not its string
            # *value* ("0-1") - harmless for every other enum in this
            # file, where name and value happen to be identical, but
            # this enum's bucket-string values ("0-1", "1-2", "3+")
            # aren't valid Python identifiers, so their names and
            # values necessarily differ. Every reader of this column
            # (scoring.py, schemas.py, the frontend) expects the value
            # string, matching app.discovery.experience's bucket
            # constants - so the value, not the name, must be stored.
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=True,
    )
    remote_preference: Mapped[RemotePreference] = mapped_column(
        SAEnum(RemotePreference, name="remote_preference", native_enum=False, create_constraint=True),
        nullable=False,
        default=RemotePreference.no_preference,
    )

    salary_expectation_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_expectation_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_currency: Mapped[str | None] = mapped_column(String(10), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class MatchingWeights(Base):
    """Configurable weights for rule-based scoring (single row).

    The four weights are meant to sum to 1.0; that's validated at the
    API layer (see app.schemas), not with a DB constraint, since it only
    needs to hold at the moment a write is accepted.
    """

    __tablename__ = "matching_weights"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    skill_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.40)
    role_seniority_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.25)
    location_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.25)
    suitability_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.10)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class JobMatch(Base):
    """The rule-based match between the one CandidateProfile and one Job.

    Computed for every job that passes discovery, never only for
    "promising" ones - a low score is information, not a reason to skip
    computing or storing it (see app.matching.service). Recomputed
    whenever the profile or the configured weights change.
    """

    __tablename__ = "job_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True)

    overall_score: Mapped[float] = mapped_column(Float, nullable=False)
    skill_score: Mapped[float] = mapped_column(Float, nullable=False)
    role_seniority_score: Mapped[float] = mapped_column(Float, nullable=False)
    location_score: Mapped[float] = mapped_column(Float, nullable=False)
    suitability_score: Mapped[float] = mapped_column(Float, nullable=False)

    matching_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    missing_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")

    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    job: Mapped["Job"] = relationship(back_populates="match")

    __table_args__ = (Index("ix_job_matches_overall_score", "overall_score"),)


class JobAIEvaluation(Base):
    """Optional Groq-based evaluation of one Job, cached by content.

    `cache_key` hashes the job's own content plus the candidate profile
    plus the model name, so an unchanged job/profile/model combination
    is never re-sent to Groq (requirement: caching) - see
    app.ai.service.evaluation_cache_key. A failed attempt is also
    recorded (status=failed, error_message set) so the frontend can
    show "AI evaluation unavailable" distinctly from "not yet
    requested", without silently retrying every page load.
    """

    __tablename__ = "job_ai_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True)

    cache_key: Mapped[str] = mapped_column(String(64), nullable=False)
    model_used: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[AIEvaluationStatus] = mapped_column(
        SAEnum(AIEvaluationStatus, name="ai_evaluation_status", native_enum=False, create_constraint=True),
        nullable=False,
    )

    overall_assessment: Mapped[str | None] = mapped_column(Text, nullable=True)
    matching_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    missing_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    experience_compatibility: Mapped[str | None] = mapped_column(Text, nullable=True)
    location_eligibility: Mapped[str | None] = mapped_column(Text, nullable=True)
    application_recommendation: Mapped[ApplicationRecommendation | None] = mapped_column(
        SAEnum(
            ApplicationRecommendation,
            name="application_recommendation",
            native_enum=False,
            create_constraint=True,
        ),
        nullable=True,
    )
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)

    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    job: Mapped["Job"] = relationship(back_populates="ai_evaluation")


class JobRequirements(Base):
    """Structured requirement extraction for one Job (Phase 7 Part C).

    Profile-independent (unlike JobMatch) - this is pure analysis of
    the job's own text, computed once per job at discovery time, not
    per-candidate. Every field is nullable: a job's text may simply not
    state a given requirement, and that must stay "unknown", never a
    guessed or fabricated value (e.g. no years-of-experience mention
    means years_experience_min/max are both None, not 0).

    quality_warnings holds plain-language warning strings from
    app.matching.quality (e.g. "This internship may be unpaid.") -
    warnings, not fraud accusations, and never used to exclude a job.
    """

    __tablename__ = "job_requirements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True)

    years_experience_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    years_experience_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    # The raw phrase the min/max above were parsed from (e.g. "3-5
    # years of experience"), kept for the same reason as
    # application_deadline_text below - so a user can see exactly what
    # the posting said rather than trust a bare number pulled out of
    # context. None whenever no years-of-experience phrase was found.
    years_experience_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # One of app.discovery.experience's bucket constants
    # (no_experience/0-1/1-2/2-3/3+/unknown), computed from
    # years_experience_min at save time so the dashboard's experience
    # filter (see app.routers.jobs) can filter with a plain SQL
    # equality check instead of recomputing the bucket per row.
    years_experience_bucket: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    education_requirement: Mapped[str | None] = mapped_column(String(255), nullable=True)
    employment_type: Mapped[EmploymentType | None] = mapped_column(
        SAEnum(EmploymentType, name="job_requirements_employment_type", native_enum=False, create_constraint=True),
        nullable=True,
    )
    salary_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_currency: Mapped[str | None] = mapped_column(String(10), nullable=True)
    sponsorship_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Stored as the raw matched text (e.g. "January 5, 2027"), not a
    # parsed datetime - this project has no date-parsing dependency,
    # and a wrong guess at an ambiguous format (which day is month vs
    # day?) would be worse than showing the posting's own wording.
    application_deadline_text: Mapped[str | None] = mapped_column(String(100), nullable=True)

    quality_warnings: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    job: Mapped["Job"] = relationship(back_populates="requirements")


class JobApplication(Base):
    """The user's own tracking record for one job (single-user MVP).

    At most one application per job - enforced by the unique
    constraint on job_id, not just application-layer logic - so
    "save" is idempotent and duplicates are impossible by
    construction, per Part A's requirement. `job_url` is a snapshot of
    `Job.url` taken when the application was created, so the original
    link survives even if the job row's own `url` were ever changed or
    the job disappeared from its source. Every date field here is
    either user-supplied or set the moment a real transition happens
    (e.g. `applied_at` when status moves to `applied`) - nothing is
    ever backfilled or guessed.
    """

    __tablename__ = "job_applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True)

    status: Mapped[ApplicationStatus] = mapped_column(
        SAEnum(ApplicationStatus, name="application_status", native_enum=False, create_constraint=True),
        nullable=False,
        default=ApplicationStatus.interested,
    )
    job_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)

    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    interview_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assessment_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    job: Mapped["Job"] = relationship(back_populates="application")
    status_history: Mapped[list["ApplicationStatusHistory"]] = relationship(
        back_populates="application",
        order_by="ApplicationStatusHistory.changed_at",
        cascade="all, delete-orphan",
    )
    notes: Mapped[list["ApplicationNote"]] = relationship(
        back_populates="application",
        order_by="ApplicationNote.created_at",
        cascade="all, delete-orphan",
    )

    __table_args__ = (Index("ix_job_applications_status", "status"),)


class ApplicationStatusHistory(Base):
    """An append-only log of every status change for one application -
    never edited or deleted after the fact, so the application's
    timeline is always reconstructible, including the very first
    "created with status X" entry (from_status NULL)."""

    __tablename__ = "application_status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("job_applications.id", ondelete="CASCADE"), nullable=False
    )
    from_status: Mapped[ApplicationStatus | None] = mapped_column(
        SAEnum(ApplicationStatus, name="application_status_history_from_status", native_enum=False, create_constraint=True),
        nullable=True,
    )
    to_status: Mapped[ApplicationStatus] = mapped_column(
        SAEnum(ApplicationStatus, name="application_status_history_to_status", native_enum=False, create_constraint=True),
        nullable=False,
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    application: Mapped["JobApplication"] = relationship(back_populates="status_history")


class ApplicationNote(Base):
    """A freeform, independently editable note on one application -
    distinct from the status-change log, so general commentary ("asked
    a referral to forward my resume") isn't tied to any one status
    transition."""

    __tablename__ = "application_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("job_applications.id", ondelete="CASCADE"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    application: Mapped["JobApplication"] = relationship(back_populates="notes")


class NotificationState(Base):
    """Tracks when the last notification digest was sent (single-user
    MVP - exactly one row, same pattern as CandidateProfile). This is
    what notification_min_interval_hours is checked against, so
    "daily"/"weekly" digest modes are just a larger interval, not a
    separate code path - see app.notifications.service."""

    __tablename__ = "notification_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
