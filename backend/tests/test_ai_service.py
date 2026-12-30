"""Tests for app.ai.service: caching so unchanged job/profile/model
combinations are never re-sent to Groq, and graceful persistence of
failures distinct from "not yet requested" (Phase 4 Part C.8/C.9)."""

import asyncio
import json

import pytest

from app.ai.groq_client import GROQ_CHAT_COMPLETIONS_URL
from app.ai.service import GroqNotConfiguredError, evaluate_job_with_cache
from app.config import settings
from app.models import AIEvaluationStatus, CandidateProfile, Job, JobSource, SourceType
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


def _groq_response(content: dict, status_code: int = 200) -> FakeResponse:
    return FakeResponse(
        status_code=status_code,
        json_data={"choices": [{"message": {"content": json.dumps(content)}}]},
    )


def _seed(db_session):
    source = JobSource(name="Seed Co", source_type=SourceType.api, provider="greenhouse", identifier="seed-co")
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    job = Job(source_id=source.id, external_id="job-1", title="Python Developer", description="Needs Python.")
    profile = CandidateProfile(skills=["python"])
    db_session.add_all([job, profile])
    db_session.commit()
    db_session.refresh(job)
    db_session.refresh(profile)
    return job, profile


@pytest.fixture(autouse=True)
def _groq_configured(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    monkeypatch.setattr(settings, "groq_model", "openai/gpt-oss-20b")
    # Disable the Phase 7 client-side rate limiter for tests - it's
    # tested in isolation in test_ai_rate_limiter.py, and leaving the
    # real default here would add real delay to every test in this file.
    monkeypatch.setattr(settings, "groq_min_interval_seconds", 0.0)
    yield


def test_evaluate_job_with_cache_persists_successful_evaluation(db_session):
    job, profile = _seed(db_session)
    client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: _groq_response(VALID_EVALUATION)})

    evaluation = asyncio.run(evaluate_job_with_cache(db_session, client, job, profile))

    assert evaluation.status == AIEvaluationStatus.succeeded
    assert evaluation.matching_skills == ["python"]
    db_session.refresh(job)
    assert job.ai_summary == "Strong match"


def test_evaluate_job_with_cache_skips_groq_call_when_unchanged(db_session):
    job, profile = _seed(db_session)
    client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: _groq_response(VALID_EVALUATION)})

    asyncio.run(evaluate_job_with_cache(db_session, client, job, profile))
    assert len(client.calls) == 1

    # Same job, same profile, same model: must be served from cache,
    # not re-sent to Groq.
    db_session.refresh(job)
    asyncio.run(evaluate_job_with_cache(db_session, client, job, profile))
    assert len(client.calls) == 1


def test_evaluate_job_with_cache_recalls_groq_when_job_changes(db_session):
    job, profile = _seed(db_session)
    client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: _groq_response(VALID_EVALUATION)})

    asyncio.run(evaluate_job_with_cache(db_session, client, job, profile))
    assert len(client.calls) == 1

    job.description = "Needs Python and Go now."
    db_session.commit()
    db_session.refresh(job)

    asyncio.run(evaluate_job_with_cache(db_session, client, job, profile))
    assert len(client.calls) == 2


def test_evaluate_job_with_cache_records_failure_without_raising(db_session):
    job, profile = _seed(db_session)
    client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: FakeResponse(429, text="rate limited")})

    evaluation = asyncio.run(evaluate_job_with_cache(db_session, client, job, profile))

    assert evaluation.status == AIEvaluationStatus.failed
    assert evaluation.error_message is not None
    db_session.refresh(job)
    # Rule-based match is a separate concern; only the AI mirror fields
    # on Job are left unset by a Groq failure.
    assert job.ai_summary is None


def test_evaluate_job_with_cache_raises_when_not_configured(db_session, monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", None)
    job, profile = _seed(db_session)
    client = FakeAsyncClient({})

    with pytest.raises(GroqNotConfiguredError):
        asyncio.run(evaluate_job_with_cache(db_session, client, job, profile))


def test_evaluate_job_with_cache_retries_after_previous_failure(db_session):
    job, profile = _seed(db_session)
    failing_client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: FakeResponse(500, text="server error")})
    asyncio.run(evaluate_job_with_cache(db_session, failing_client, job, profile))
    db_session.refresh(job)
    assert job.ai_evaluation.status == AIEvaluationStatus.failed

    succeeding_client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: _groq_response(VALID_EVALUATION)})
    evaluation = asyncio.run(evaluate_job_with_cache(db_session, succeeding_client, job, profile))
    assert evaluation.status == AIEvaluationStatus.succeeded
