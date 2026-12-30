"""Tests for the Groq provider abstraction: response validation, cache
key hashing, and graceful handling of timeouts/rate limits/malformed
responses/API failures (Phase 4 Part C)."""

import asyncio
import json

import httpx
import pytest

from app.ai.groq_client import GROQ_CHAT_COMPLETIONS_URL, GroqEvaluationError, compute_cache_key, evaluate_job
from app.config import settings
from app.models import CandidateProfile, Job, RemotePreference
from tests.fakes import FakeAsyncClient, FakeResponse


def _profile() -> CandidateProfile:
    return CandidateProfile(
        education=[],
        skills=["python"],
        experience=[],
        projects=[],
        preferred_roles=[],
        preferred_locations=[],
        seniority=None,
        remote_preference=RemotePreference.no_preference,
    )


def _job(**overrides) -> Job:
    defaults = dict(title="Python Developer", company="Acme", location="Remote", description="Needs Python.")
    defaults.update(overrides)
    return Job(**defaults)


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


@pytest.fixture(autouse=True)
def _groq_configured(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    monkeypatch.setattr(settings, "groq_model", "openai/gpt-oss-20b")
    yield


# --- cache key -----------------------------------------------------------


def test_cache_key_is_stable_for_identical_inputs():
    job = _job()
    profile = _profile()
    assert compute_cache_key(job, profile, "model-a") == compute_cache_key(job, profile, "model-a")


def test_cache_key_changes_with_job_content():
    profile = _profile()
    key_a = compute_cache_key(_job(description="Needs Python."), profile, "model-a")
    key_b = compute_cache_key(_job(description="Needs Go."), profile, "model-a")
    assert key_a != key_b


def test_cache_key_changes_with_profile_content():
    job = _job()
    key_a = compute_cache_key(job, _profile(), "model-a")
    other_profile = _profile()
    other_profile.skills = ["go"]
    key_b = compute_cache_key(job, other_profile, "model-a")
    assert key_a != key_b


def test_cache_key_changes_with_model_name():
    job = _job()
    profile = _profile()
    assert compute_cache_key(job, profile, "model-a") != compute_cache_key(job, profile, "model-b")


# --- evaluate_job: success and validation --------------------------------


def test_evaluate_job_success_returns_validated_dict():
    client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: _groq_response(VALID_EVALUATION)})
    result = asyncio.run(evaluate_job(client, _job(), _profile()))
    assert result["application_recommendation"].value == "apply"
    assert result["matching_skills"] == ["python"]


def test_evaluate_job_rejects_missing_required_field():
    broken = dict(VALID_EVALUATION)
    del broken["explanation"]
    client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: _groq_response(broken)})
    with pytest.raises(GroqEvaluationError):
        asyncio.run(evaluate_job(client, _job(), _profile()))


def test_evaluate_job_rejects_invalid_recommendation_value():
    broken = dict(VALID_EVALUATION, application_recommendation="definitely_yes")
    client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: _groq_response(broken)})
    with pytest.raises(GroqEvaluationError):
        asyncio.run(evaluate_job(client, _job(), _profile()))


def test_evaluate_job_rejects_malformed_json_content():
    client = FakeAsyncClient(
        {GROQ_CHAT_COMPLETIONS_URL: FakeResponse(200, json_data={"choices": [{"message": {"content": "not json"}}]})}
    )
    with pytest.raises(GroqEvaluationError):
        asyncio.run(evaluate_job(client, _job(), _profile()))


# --- evaluate_job: failure handling ---------------------------------------


def test_evaluate_job_raises_when_not_configured(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", None)
    client = FakeAsyncClient({})
    with pytest.raises(GroqEvaluationError):
        asyncio.run(evaluate_job(client, _job(), _profile()))


def test_evaluate_job_handles_rate_limit():
    client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: FakeResponse(429, text="rate limited")})
    with pytest.raises(GroqEvaluationError, match="rate limit"):
        asyncio.run(evaluate_job(client, _job(), _profile()))


def test_evaluate_job_handles_api_error_status():
    client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: FakeResponse(500, text="server error")})
    with pytest.raises(GroqEvaluationError):
        asyncio.run(evaluate_job(client, _job(), _profile()))


def test_evaluate_job_truncates_an_overly_long_description():
    long_description = "x" * 10_000
    job = _job(description=long_description)
    client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: _groq_response(VALID_EVALUATION)})

    asyncio.run(evaluate_job(client, job, _profile()))

    sent_user_message = client.last_json_body["messages"][1]["content"]
    assert "[...description truncated for length...]" in sent_user_message
    assert len(sent_user_message) < len(long_description)


def test_evaluate_job_handles_timeout():
    client = FakeAsyncClient({GROQ_CHAT_COMPLETIONS_URL: httpx.TimeoutException("timed out")})
    with pytest.raises(GroqEvaluationError, match="timed out"):
        asyncio.run(evaluate_job(client, _job(), _profile()))
