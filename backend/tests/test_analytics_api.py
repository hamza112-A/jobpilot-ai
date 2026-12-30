"""Tests for the Phase 8 analytics overview endpoint - real DB
aggregation, never fabricated figures, and correct behavior on an
empty database."""

from app.discovery.eligibility import RemoteEligibility
from app.models import ApplicationStatus, Job, JobApplication, JobSource, SourceType


def _source(db, name="Greenhouse Test") -> JobSource:
    source = JobSource(name=name, provider="greenhouse", identifier=name.lower(), source_type=SourceType.api, enabled=True)
    db.add(source)
    db.commit()
    db.refresh(source)
    return source


def _job(db, source, **overrides) -> Job:
    defaults = dict(
        source_id=source.id,
        external_id=overrides.pop("external_id", "job-1"),
        title="Software Engineer",
        company="Acme",
        remote_eligibility=RemoteEligibility.worldwide,
        raw_score=80.0,
    )
    defaults.update(overrides)
    job = Job(**defaults)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def test_overview_on_empty_database_returns_zeros(client):
    res = client.get("/analytics/overview")
    assert res.status_code == 200
    body = res.json()
    assert body["total_jobs_discovered"] == 0
    assert body["jobs_by_source"] == []
    assert body["applications"]["total_saved"] == 0
    assert body["conversion_rates"]["saved_to_applied"] is None


def test_overview_counts_real_jobs_by_source_and_eligibility(client, db_session):
    source = _source(db_session)
    _job(db_session, source, external_id="a", raw_score=10.0, remote_eligibility=RemoteEligibility.worldwide)
    _job(db_session, source, external_id="b", raw_score=60.0, remote_eligibility=RemoteEligibility.unknown)

    res = client.get("/analytics/overview")
    body = res.json()
    assert body["total_jobs_discovered"] == 2
    assert body["jobs_by_source"] == [{"source": "Greenhouse Test", "count": 2}]
    eligibility_counts = {e["eligibility"]: e["count"] for e in body["jobs_by_remote_eligibility"]}
    assert eligibility_counts == {"worldwide": 1, "unknown": 1}


def test_overview_score_buckets_and_unscored(client, db_session):
    source = _source(db_session)
    _job(db_session, source, external_id="a", raw_score=10.0)
    _job(db_session, source, external_id="b", raw_score=None)

    res = client.get("/analytics/overview")
    buckets = {b["bucket"]: b["count"] for b in res.json()["jobs_by_score_bucket"]}
    assert buckets["0-25"] == 1
    assert buckets["unscored"] == 1


def test_overview_conversion_rates_reflect_real_applications(client, db_session):
    source = _source(db_session)
    job1 = _job(db_session, source, external_id="a")
    job2 = _job(db_session, source, external_id="b")

    db_session.add(JobApplication(job_id=job1.id, status=ApplicationStatus.applied))
    db_session.add(JobApplication(job_id=job2.id, status=ApplicationStatus.interview))
    db_session.commit()

    res = client.get("/analytics/overview")
    body = res.json()
    assert body["applications"]["total_saved"] == 2
    assert body["applications"]["total_applied"] == 2
    assert body["conversion_rates"]["saved_to_applied"] == 1.0


def test_overview_date_range_filter_excludes_jobs_outside_range(client, db_session):
    source = _source(db_session)
    _job(db_session, source, external_id="a")

    res = client.get("/analytics/overview", params={"date_from": "2000-01-01", "date_to": "2000-01-02"})
    assert res.json()["total_jobs_discovered"] == 0

    res = client.get("/analytics/overview")
    assert res.json()["total_jobs_discovered"] == 1
