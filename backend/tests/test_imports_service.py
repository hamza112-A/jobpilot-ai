import pytest

from app.imports.service import DuplicateImportError, get_or_create_manual_import_source, save_imported_job
from app.models import SourceType


def test_save_imported_job_creates_manual_source_once(db_session):
    job1 = save_imported_job(
        db_session,
        url="https://example.test/jobs/1",
        title="Backend Engineer",
        company="Acme",
        location="Lahore, Pakistan",
        description="Build APIs.",
        posted_at=None,
    )
    job2 = save_imported_job(
        db_session,
        url="https://example.test/jobs/2",
        title="Frontend Engineer",
        company="Acme",
        location=None,
        description=None,
        posted_at=None,
    )
    assert job1.source_id == job2.source_id

    source = get_or_create_manual_import_source(db_session)
    assert source.source_type == SourceType.manual_import
    assert job1.source_id == source.id


def test_save_imported_job_sets_eligibility_from_location(db_session):
    job = save_imported_job(
        db_session,
        url="https://example.test/jobs/1",
        title="Backend Engineer",
        company="Acme",
        location="Lahore, Pakistan",
        description=None,
        posted_at=None,
    )
    assert job.remote_eligibility.value == "pakistan_eligible"


def test_save_imported_job_computes_requirements(db_session):
    job = save_imported_job(
        db_session,
        url="https://example.test/jobs/1",
        title="Backend Engineer",
        company="Acme",
        location=None,
        description="Minimum of 2 years of experience required.",
        posted_at=None,
    )
    assert job.requirements is not None
    assert job.requirements.years_experience_min == 2.0
    assert job.requirements.years_experience_bucket == "1-2"


def test_save_imported_job_rejects_duplicate_url(db_session):
    save_imported_job(
        db_session,
        url="https://example.test/jobs/1",
        title="Backend Engineer",
        company="Acme",
        location=None,
        description=None,
        posted_at=None,
    )
    with pytest.raises(DuplicateImportError):
        save_imported_job(
            db_session,
            url="https://example.test/jobs/1",
            title="Backend Engineer (reposted)",
            company="Acme",
            location=None,
            description=None,
            posted_at=None,
        )
