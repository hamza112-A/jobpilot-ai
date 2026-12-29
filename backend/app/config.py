from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    database_url: str = "postgresql+psycopg://jobpilot:jobpilot_dev_password@db:5432/jobpilot"


settings = Settings()
