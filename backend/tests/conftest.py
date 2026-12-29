import os

# Must be set before app.config is first imported anywhere (Settings()
# reads env vars once, at import time): the test suite must never start
# a real background scheduler against the dev database or make live HTTP
# calls just by constructing the FastAPI app / using the `client` fixture.
os.environ.setdefault("SCHEDULER_ENABLED", "false")

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db import get_db
from app.main import app
from app.models import Base


def _test_database_url() -> str:
    """Tests run against a dedicated '<db>_test' database on the same
    Postgres server as the app, so they never touch dev data. Override
    with TEST_DATABASE_URL if a different target is needed."""
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    root, _, dbname = settings.database_url.rpartition("/")
    return f"{root}/{dbname}_test"


def _ensure_database_exists(test_url: str) -> None:
    root, _, test_dbname = test_url.rpartition("/")
    maintenance_dsn = f"{root}/postgres".replace("postgresql+psycopg://", "postgresql://")

    conn = psycopg.connect(maintenance_dsn, autocommit=True)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (test_dbname,))
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{test_dbname}"')
    finally:
        conn.close()


TEST_DATABASE_URL = _test_database_url()
_ensure_database_exists(TEST_DATABASE_URL)

test_engine = create_engine(TEST_DATABASE_URL)
TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)


@pytest.fixture()
def db_session():
    """Fresh schema per test: simplest reliable isolation for a schema
    this small, avoiding the edge cases of nested-transaction rollback
    with partial unique indexes."""
    Base.metadata.drop_all(test_engine)
    Base.metadata.create_all(test_engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session):
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
