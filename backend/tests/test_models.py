import pytest
from sqlalchemy.exc import IntegrityError

from app.models import DiscoveryRun, Job, JobSource, RunStatus, SourceExecution, SourceType, TriggeredBy


def _make_source(db_session, name="Example Co", identifier=None):
    source = JobSource(
        name=name,
        source_type=SourceType.api,
        provider="greenhouse",
        identifier=identifier or name.lower().replace(" ", "-"),
        base_url="https://example.com",
    )
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)
    return source


def test_duplicate_external_id_for_same_source_rejected(db_session):
    source = _make_source(db_session)
    db_session.add(Job(source_id=source.id, external_id="abc123", title="Engineer"))
    db_session.commit()

    db_session.add(Job(source_id=source.id, external_id="abc123", title="Engineer (dup)"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_duplicate_url_hash_for_same_source_rejected(db_session):
    source = _make_source(db_session)
    db_session.add(Job(source_id=source.id, url_hash="hash1", title="Engineer"))
    db_session.commit()

    db_session.add(Job(source_id=source.id, url_hash="hash1", title="Engineer (dup)"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_same_external_id_allowed_across_different_sources(db_session):
    source_a = _make_source(db_session, name="Source A")
    source_b = _make_source(db_session, name="Source B")

    db_session.add(Job(source_id=source_a.id, external_id="shared-id", title="A"))
    db_session.add(Job(source_id=source_b.id, external_id="shared-id", title="B"))
    db_session.commit()  # must not raise


def test_null_external_id_and_url_hash_not_deduplicated(db_session):
    source = _make_source(db_session)
    db_session.add(Job(source_id=source.id, title="No external id 1"))
    db_session.add(Job(source_id=source.id, title="No external id 2"))
    db_session.commit()  # partial unique index ignores NULLs, so two NULL rows are fine


def test_only_one_running_execution_per_source(db_session):
    source = _make_source(db_session)
    run = DiscoveryRun(triggered_by=TriggeredBy.manual, status=RunStatus.running)
    db_session.add(run)
    db_session.commit()
    db_session.refresh(run)

    db_session.add(
        SourceExecution(discovery_run_id=run.id, source_id=source.id, status=RunStatus.running)
    )
    db_session.commit()

    db_session.add(
        SourceExecution(discovery_run_id=run.id, source_id=source.id, status=RunStatus.running)
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_sequential_executions_for_same_source_allowed(db_session):
    source = _make_source(db_session)
    run = DiscoveryRun(triggered_by=TriggeredBy.scheduler, status=RunStatus.running)
    db_session.add(run)
    db_session.commit()
    db_session.refresh(run)

    first = SourceExecution(discovery_run_id=run.id, source_id=source.id, status=RunStatus.running)
    db_session.add(first)
    db_session.commit()
    db_session.refresh(first)

    # Finishing the first execution frees the run-lock for a second one.
    first.status = RunStatus.succeeded
    db_session.commit()

    second = SourceExecution(discovery_run_id=run.id, source_id=source.id, status=RunStatus.running)
    db_session.add(second)
    db_session.commit()  # must not raise
