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
    # Whether to run one discovery shortly after startup when the last
    # run is missing or stale (see app.scheduler.should_run_initial_discovery).
    run_discovery_on_startup: bool = True


settings = Settings()
