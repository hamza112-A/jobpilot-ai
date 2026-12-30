from datetime import datetime, timedelta, timezone

from app.discovery.eligibility import RemoteEligibility
from app.models import Job, JobRequirements, JobSource, SourceType


def _seed_jobs(db_session, count=3):
    source = JobSource(
        name="Seed Co", source_type=SourceType.api, provider="greenhouse", identifier="seed-co"
    )
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    jobs = []
    for i in range(count):
        job = Job(
            source_id=source.id,
            external_id=f"job-{i}",
            title=f"Job {i}",
            company="Seed Co",
            discovered_at=datetime.now(timezone.utc),
        )
        db_session.add(job)
        jobs.append(job)
    db_session.commit()
    for job in jobs:
        db_session.refresh(job)
    return jobs


def test_list_jobs_empty(client):
    res = client.get("/jobs")
    assert res.status_code == 200
    body = res.json()
    assert body["items"] == []
    assert body["total"] == 0
    assert body["total_pages"] == 0
    assert body["page"] == 1
    assert body["page_size"] == 20


def test_list_jobs_pagination(client, db_session):
    _seed_jobs(db_session, count=5)

    res = client.get("/jobs", params={"page": 1, "page_size": 2})
    body = res.json()
    assert body["total"] == 5
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert body["total_pages"] == 3
    assert len(body["items"]) == 2

    res_last_page = client.get("/jobs", params={"page": 3, "page_size": 2})
    assert len(res_last_page.json()["items"]) == 1

    res_past_end = client.get("/jobs", params={"page": 4, "page_size": 2})
    assert res_past_end.json()["items"] == []


def test_list_jobs_rejects_invalid_page_size(client):
    res = client.get("/jobs", params={"page_size": 1000})
    assert res.status_code == 422


def test_get_job_found(client, db_session):
    jobs = _seed_jobs(db_session, count=1)
    res = client.get(f"/jobs/{jobs[0].id}")
    assert res.status_code == 200
    body = res.json()
    assert body["title"] == "Job 0"
    assert body["company"] == "Seed Co"


def test_get_job_not_found(client):
    res = client.get("/jobs/999999")
    assert res.status_code == 404


# --- freshness tiers -------------------------------------------------------


def _seed_source(db_session, name="Seed Co", identifier="seed-co"):
    source = JobSource(name=name, source_type=SourceType.api, provider="greenhouse", identifier=identifier)
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)
    return source


def _seed_job_with_age(db_session, source, external_id, days_old: int | None, **overrides):
    posted_at = (
        None if days_old is None else datetime.now(timezone.utc) - timedelta(days=days_old)
    )
    defaults = dict(
        source_id=source.id,
        external_id=external_id,
        title=f"Job {external_id}",
        company=source.name,
        posted_at=posted_at,
        discovered_at=datetime.now(timezone.utc),
    )
    defaults.update(overrides)
    job = Job(**defaults)
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)
    return job


def test_list_jobs_default_freshness_is_recent(client, db_session):
    source = _seed_source(db_session)
    _seed_job_with_age(db_session, source, "recent-job", days_old=3)
    _seed_job_with_age(db_session, source, "old-job", days_old=20)
    _seed_job_with_age(db_session, source, "unknown-date-job", days_old=None)

    res = client.get("/jobs")
    titles = {item["title"] for item in res.json()["items"]}
    assert "Job recent-job" in titles
    assert "Job unknown-date-job" in titles
    assert "Job old-job" not in titles


def test_list_jobs_extended_freshness_includes_30_day_old_jobs(client, db_session):
    source = _seed_source(db_session)
    _seed_job_with_age(db_session, source, "old-job", days_old=20)
    _seed_job_with_age(db_session, source, "ancient-job", days_old=200)

    res = client.get("/jobs", params={"freshness": "extended"})
    titles = {item["title"] for item in res.json()["items"]}
    assert "Job old-job" in titles
    assert "Job ancient-job" not in titles


def test_list_jobs_all_freshness_includes_every_retained_job(client, db_session):
    source = _seed_source(db_session)
    _seed_job_with_age(db_session, source, "ancient-job", days_old=3650)

    res = client.get("/jobs", params={"freshness": "all"})
    titles = {item["title"] for item in res.json()["items"]}
    assert "Job ancient-job" in titles


def test_list_jobs_rejects_invalid_freshness_value(client):
    res = client.get("/jobs", params={"freshness": "yesterday"})
    assert res.status_code == 422


def test_job_out_includes_posting_age_days(client, db_session):
    source = _seed_source(db_session)
    job = _seed_job_with_age(db_session, source, "aged-job", days_old=10)

    res = client.get(f"/jobs/{job.id}")
    assert res.json()["posting_age_days"] == 10


def test_job_out_posting_age_days_is_none_for_unknown_posted_at(client, db_session):
    source = _seed_source(db_session)
    job = _seed_job_with_age(db_session, source, "no-date-job", days_old=None)

    res = client.get(f"/jobs/{job.id}")
    assert res.json()["posting_age_days"] is None


# --- source / location / remote-eligibility filters -------------------------


def test_list_jobs_filters_by_source_id(client, db_session):
    source_a = _seed_source(db_session, name="Source A", identifier="source-a")
    source_b = _seed_source(db_session, name="Source B", identifier="source-b")
    _seed_job_with_age(db_session, source_a, "a-job", days_old=1)
    _seed_job_with_age(db_session, source_b, "b-job", days_old=1)

    res = client.get("/jobs", params={"source_id": source_a.id, "freshness": "all"})
    titles = {item["title"] for item in res.json()["items"]}
    assert titles == {"Job a-job"}


def test_list_jobs_filters_by_location_substring_case_insensitive(client, db_session):
    source = _seed_source(db_session)
    _seed_job_with_age(db_session, source, "lhr-job", days_old=1, location="Lahore, Pakistan")
    _seed_job_with_age(db_session, source, "isb-job", days_old=1, location="Islamabad, Pakistan")

    res = client.get("/jobs", params={"location": "lahore", "freshness": "all"})
    titles = {item["title"] for item in res.json()["items"]}
    assert titles == {"Job lhr-job"}


def test_list_jobs_filters_by_remote_eligibility(client, db_session):
    source = _seed_source(db_session)
    _seed_job_with_age(
        db_session, source, "worldwide-job", days_old=1, remote_eligibility=RemoteEligibility.worldwide
    )
    _seed_job_with_age(
        db_session, source, "unknown-job", days_old=1, remote_eligibility=RemoteEligibility.unknown
    )

    res = client.get("/jobs", params={"remote_eligibility": "worldwide", "freshness": "all"})
    titles = {item["title"] for item in res.json()["items"]}
    assert titles == {"Job worldwide-job"}


def _seed_requirements(db_session, job, bucket: str) -> JobRequirements:
    requirements = JobRequirements(job_id=job.id, years_experience_bucket=bucket)
    db_session.add(requirements)
    db_session.commit()
    return requirements


def test_list_jobs_filters_by_experience_bucket(client, db_session):
    source = _seed_source(db_session)
    junior_job = _seed_job_with_age(db_session, source, "junior-job", days_old=1)
    senior_job = _seed_job_with_age(db_session, source, "senior-job", days_old=1)
    _seed_requirements(db_session, junior_job, "0-1")
    _seed_requirements(db_session, senior_job, "3+")

    res = client.get("/jobs", params={"experience_bucket": "0-1", "freshness": "all"})
    titles = {item["title"] for item in res.json()["items"]}
    assert titles == {"Job junior-job"}


def test_list_jobs_experience_bucket_omitted_returns_every_job(client, db_session):
    source = _seed_source(db_session)
    junior_job = _seed_job_with_age(db_session, source, "junior-job", days_old=1)
    senior_job = _seed_job_with_age(db_session, source, "senior-job", days_old=1)
    _seed_requirements(db_session, junior_job, "0-1")
    _seed_requirements(db_session, senior_job, "3+")

    res = client.get("/jobs", params={"freshness": "all"})
    assert res.json()["total"] == 2


def test_list_jobs_rejects_invalid_experience_bucket(client):
    res = client.get("/jobs", params={"experience_bucket": "not-a-bucket"})
    assert res.status_code == 422


def test_job_out_includes_experience_requirement_fields(client, db_session):
    source = _seed_source(db_session)
    job = _seed_job_with_age(
        db_session, source, "req-job", days_old=1, description="Minimum of 2 years of experience required."
    )
    requirements = JobRequirements(
        job_id=job.id,
        years_experience_min=2.0,
        years_experience_text="Minimum of 2 years",
        years_experience_bucket="1-2",
    )
    db_session.add(requirements)
    db_session.commit()

    res = client.get(f"/jobs/{job.id}")
    body = res.json()
    assert body["requirements"]["years_experience_bucket"] == "1-2"
    assert body["requirements"]["years_experience_text"] == "Minimum of 2 years"


# --- /jobs/summary and /jobs/sources ----------------------------------------


def test_jobs_summary_on_empty_database(client):
    res = client.get("/jobs/summary")
    assert res.status_code == 200
    body = res.json()
    assert body == {
        "total_jobs": 0,
        "recent_jobs": 0,
        "high_match_jobs": 0,
        "high_match_threshold": body["high_match_threshold"],
        "saved_jobs": 0,
    }


def test_jobs_summary_counts_reflect_real_rows(client, db_session):
    source = _seed_source(db_session)
    _seed_job_with_age(db_session, source, "recent-job", days_old=1)
    _seed_job_with_age(db_session, source, "old-job", days_old=100)

    res = client.get("/jobs/summary")
    body = res.json()
    assert body["total_jobs"] == 2
    assert body["recent_jobs"] == 1


def test_jobs_sources_lists_configured_sources(client, db_session):
    _seed_source(db_session, name="Alpha Co", identifier="alpha")
    _seed_source(db_session, name="Beta Co", identifier="beta")

    res = client.get("/jobs/sources")
    names = {s["name"] for s in res.json()}
    assert names == {"Alpha Co", "Beta Co"}
