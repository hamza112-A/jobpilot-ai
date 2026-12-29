from datetime import datetime, timezone

from app.models import Job, JobSource, SourceType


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
