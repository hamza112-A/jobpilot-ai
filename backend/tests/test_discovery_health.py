from datetime import datetime, timezone

from app.discovery.health import get_source_health
from app.models import JobSource, RunStatus, SourceExecution, SourceType


def _make_source(db_session, name="Acme (Test)") -> JobSource:
    source = JobSource(name=name, source_type=SourceType.api, provider="greenhouse", identifier="acme-test")
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)
    return source


def _make_execution(db_session, source: JobSource, **overrides) -> SourceExecution:
    defaults = dict(
        discovery_run_id=_make_discovery_run(db_session).id,
        source_id=source.id,
        status=RunStatus.succeeded,
        started_at=datetime.now(timezone.utc),
        finished_at=datetime.now(timezone.utc),
        fetched_count=0,
        new_job_count=0,
        updated_job_count=0,
        duplicate_count=0,
        matched_count=0,
        rejected_role_count=0,
        rejected_level_count=0,
        rejected_location_count=0,
        classification_breakdown={},
    )
    defaults.update(overrides)
    execution = SourceExecution(**defaults)
    db_session.add(execution)
    db_session.commit()
    return execution


def _make_discovery_run(db_session):
    from app.models import DiscoveryRun, TriggeredBy

    run = DiscoveryRun(triggered_by=TriggeredBy.manual, status=RunStatus.succeeded)
    db_session.add(run)
    db_session.commit()
    db_session.refresh(run)
    return run


def test_get_source_health_includes_jobs_duplicates(db_session):
    source = _make_source(db_session)
    _make_execution(db_session, source, new_job_count=3, duplicate_count=1)

    health = get_source_health(db_session)

    assert health[0]["jobs_duplicates"] == 1


def test_get_source_health_sums_pakistani_opportunities_from_matched_location(db_session):
    source = _make_source(db_session)
    _make_execution(
        db_session,
        source,
        matched_count=3,
        classification_breakdown={
            "matched_location": {
                "onsite_pakistan": 2,
                "remote_pakistan_accepted": 1,
            }
        },
    )

    health = get_source_health(db_session)

    assert health[0]["pakistani_opportunities"] == 3
    assert health[0]["pakistan_eligible_remote"] == 1


def test_get_source_health_excludes_worldwide_remote_from_pakistani_opportunities():
    # Documents the deliberate exclusion (see app.discovery.health's
    # module-level comment): a worldwide-remote match is a real
    # opportunity too, but counting it as a "Pakistani opportunity"
    # would make the number meaningless as a measure of Pakistan-
    # specific coverage.
    from app.discovery.health import _pakistani_opportunity_counts

    opportunities, remote = _pakistani_opportunity_counts(
        {"matched_location": {"worldwide_remote": 5, "onsite_pakistan": 1}}
    )
    assert opportunities == 1
    assert remote == 0


def test_get_source_health_handles_no_runs_yet(db_session):
    _make_source(db_session)

    health = get_source_health(db_session)

    assert health[0]["pakistani_opportunities"] == 0
    assert health[0]["pakistan_eligible_remote"] == 0
    assert health[0]["jobs_duplicates"] is None
