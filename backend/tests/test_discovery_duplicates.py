from app.discovery.duplicates import find_cross_source_duplicate
from app.models import Job, JobSource, SourceType


def _source(db_session, name: str) -> JobSource:
    source = JobSource(name=name, source_type=SourceType.api, provider="greenhouse", identifier=name.lower())
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)
    return source


def test_finds_duplicate_from_different_source(db_session):
    source_a = _source(db_session, "SourceA")
    source_b = _source(db_session, "SourceB")

    job_a = Job(source_id=source_a.id, external_id="1", title="Backend Engineer", company="Acme")
    db_session.add(job_a)
    db_session.commit()

    duplicate = find_cross_source_duplicate(db_session, source_id=source_b.id, title="Backend Engineer", company="Acme")
    assert duplicate is not None
    assert duplicate.id == job_a.id


def test_case_and_whitespace_insensitive_match(db_session):
    source_a = _source(db_session, "SourceA")
    source_b = _source(db_session, "SourceB")

    job_a = Job(source_id=source_a.id, external_id="1", title="Backend Engineer", company="Acme Inc")
    db_session.add(job_a)
    db_session.commit()

    duplicate = find_cross_source_duplicate(
        db_session, source_id=source_b.id, title="  backend engineer  ", company="ACME INC"
    )
    assert duplicate is not None


def test_no_match_within_same_source(db_session):
    source_a = _source(db_session, "SourceA")

    job_a = Job(source_id=source_a.id, external_id="1", title="Backend Engineer", company="Acme")
    db_session.add(job_a)
    db_session.commit()

    duplicate = find_cross_source_duplicate(db_session, source_id=source_a.id, title="Backend Engineer", company="Acme")
    assert duplicate is None


def test_no_match_for_different_title_or_company(db_session):
    source_a = _source(db_session, "SourceA")
    source_b = _source(db_session, "SourceB")

    job_a = Job(source_id=source_a.id, external_id="1", title="Backend Engineer", company="Acme")
    db_session.add(job_a)
    db_session.commit()

    assert find_cross_source_duplicate(db_session, source_id=source_b.id, title="Frontend Engineer", company="Acme") is None
    assert find_cross_source_duplicate(db_session, source_id=source_b.id, title="Backend Engineer", company="Globex") is None


def test_no_match_when_title_or_company_missing(db_session):
    source_b = _source(db_session, "SourceB")
    assert find_cross_source_duplicate(db_session, source_id=source_b.id, title="", company="Acme") is None
    assert find_cross_source_duplicate(db_session, source_id=source_b.id, title="Engineer", company=None) is None
