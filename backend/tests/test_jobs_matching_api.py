"""Tests for the Phase 4 additions to the /jobs endpoints: embedded
match/ai_evaluation data, the min_score relevance filter, and the
on-demand evaluate endpoint."""

import json

from app.ai.groq_client import GROQ_CHAT_COMPLETIONS_URL
from app.config import settings
from app.models import Job, JobSource, SourceType
from tests.fakes import FakeAsyncClient, FakeResponse

VALID_EVALUATION = {
    "overall_assessment": "Strong match",
    "matching_skills": ["python"],
    "missing_skills": [],
    "experience_compatibility": "Appropriate for a fresh graduate",
    "location_eligibility": "Eligible - fully remote",
    "application_recommendation": "apply",
    "explanation": "Candidate has the core skill the posting asks for.",
}


def _seed_job_with_profile(db_session, client, title="Python Developer", description="Needs Python."):
    source = JobSource(name="Seed Co", source_type=SourceType.api, provider="greenhouse", identifier="seed-co")
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    job = Job(source_id=source.id, external_id="job-1", title=title, description=description)
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)

    client.put("/profile", json={"skills": ["python"]})
    return job


def test_list_jobs_includes_match_data(client, db_session):
    _seed_job_with_profile(db_session, client)
    res = client.get("/jobs")
    body = res.json()
    assert body["items"][0]["match"] is not None
    assert body["items"][0]["match"]["overall_score"] > 0


def test_min_score_filter_excludes_low_scoring_jobs(client, db_session):
    source = JobSource(name="Seed Co", source_type=SourceType.api, provider="greenhouse", identifier="seed-co")
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    good_job = Job(source_id=source.id, external_id="good", title="Python Developer", description="Needs Python.")
    bad_job = Job(source_id=source.id, external_id="bad", title="Go Developer", description="Needs Go.")
    db_session.add_all([good_job, bad_job])
    db_session.commit()

    client.put("/profile", json={"skills": ["python"]})

    res = client.get("/jobs", params={"min_score": 50})
    body = res.json()
    titles = [item["title"] for item in body["items"]]
    assert "Python Developer" in titles
    assert "Go Developer" not in titles


def test_evaluate_endpoint_404_for_missing_job(client):
    res = client.post("/jobs/999999/evaluate")
    assert res.status_code == 404


def test_evaluate_endpoint_503_when_groq_not_configured(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", None)
    job = _seed_job_with_profile(db_session, client)
    res = client.post(f"/jobs/{job.id}/evaluate")
    assert res.status_code == 503


def test_evaluate_endpoint_returns_ai_evaluation(client, db_session, monkeypatch):
    import app.dependencies as dependencies

    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    monkeypatch.setattr(settings, "groq_min_interval_seconds", 0.0)
    job = _seed_job_with_profile(db_session, client)

    fake_client = FakeAsyncClient(
        {
            GROQ_CHAT_COMPLETIONS_URL: FakeResponse(
                200, json_data={"choices": [{"message": {"content": json.dumps(VALID_EVALUATION)}}]}
            )
        }
    )

    async def _fake_get_http_client():
        yield fake_client

    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[dependencies.get_http_client] = _fake_get_http_client
    try:
        res = client.post(f"/jobs/{job.id}/evaluate")
    finally:
        del fastapi_app.dependency_overrides[dependencies.get_http_client]

    assert res.status_code == 200
    body = res.json()
    assert body["ai_evaluation"]["status"] == "succeeded"
    assert body["ai_evaluation"]["application_recommendation"] == "apply"
