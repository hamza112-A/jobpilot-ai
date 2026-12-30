from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    database_url: str = "postgresql+psycopg://jobpilot:jobpilot_dev_password@db:5432/jobpilot"

    # Master switch for APScheduler itself - off in tests, so the test
    # suite never starts a real background scheduler against the dev
    # database or makes live HTTP calls just by creating the FastAPI app.
    scheduler_enabled: bool = True
    # How often the scheduler runs discovery automatically.
    discovery_interval_hours: int = 6
    # Phase 8 security review: the backend has no auth of its own (this
    # is a single-user, local-only MVP), so CORS is the only thing
    # standing between "any webpage in the user's browser" and this
    # API - restricted to the frontend's own origin rather than "*".
    # Comma-separated if more than one origin is ever needed.
    cors_allowed_origins: str = "http://localhost:3000"
    # Whether to run one discovery shortly after startup when the last
    # run is missing or stale (see app.scheduler.should_run_initial_discovery).
    run_discovery_on_startup: bool = True

    # Optional Groq AI evaluation (Phase 4 Part C). Rule-based matching
    # stays fully functional with none of this set - never hardcoded,
    # read from the environment only.
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-20b"
    groq_timeout_seconds: float = 20.0
    # Only jobs whose rule-based overall_score is at or above this are
    # offered AI evaluation, to conserve Groq's tight free-tier limits.
    groq_evaluation_score_threshold: float = 50.0
    # Minimum seconds between successive *actual* Groq calls (Phase 7
    # Part F rate limiting) - a cache hit never waits. Conservative
    # default to stay well under free-tier per-minute limits.
    groq_min_interval_seconds: float = 2.0

    # Optional email notifications (Phase 8 Part A). Off by default and
    # a no-op with no SMTP host configured - never a mandatory paid
    # dependency, and never required for the rest of the app to work.
    # Uses stdlib smtplib only, so this needs no extra Python package;
    # any SMTP provider works, including free ones (e.g. Gmail SMTP
    # with an app password, or a local Mailhog/smtp4dev for dev/testing).
    notifications_enabled: bool = False
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = True
    notification_from_address: str | None = None
    notification_to_address: str | None = None
    # Only jobs at or above this rule-based score are ever notified.
    notification_score_threshold: float = 70.0
    # Minimum hours between notification emails - one setting covers
    # "immediate" (0), "daily" (24) and "weekly" (168) digest modes,
    # rather than three separate scheduling code paths.
    notification_min_interval_hours: float = 0.0

    # Optional job-alert email ingestion (Part B.4). The mirror image of
    # the SMTP settings above: those send mail out, these read mail in,
    # from a mailbox the user sets up themselves (e.g. a free Gmail
    # account with an app password, or any IMAP provider) and forwards
    # job-alert emails (Indeed, LinkedIn, Rozee.pk, ...) into. Off by
    # default and a no-op with nothing configured - never a mandatory
    # paid dependency, and credentials are read from the environment
    # only, never hardcoded. Uses stdlib imaplib, so no extra package.
    imap_host: str | None = None
    imap_port: int = 993
    imap_username: str | None = None
    imap_password: str | None = None
    imap_folder: str = "INBOX"


settings = Settings()
