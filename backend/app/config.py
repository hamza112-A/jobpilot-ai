from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://jobpilot:jobpilot_dev_password@db:5432/jobpilot"

    class Config:
        env_file = ".env"


settings = Settings()
