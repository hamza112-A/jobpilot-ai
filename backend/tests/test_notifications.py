"""Tests for the Phase 8 notification digest: never notifies the same
job twice, respects the score threshold and minimum interval, and
never breaks discovery when sending fails."""

from datetime import datetime, timedelta, timezone

import pytest

from app.config import settings
from app.discovery.eligibility import RemoteEligibility
from app.models import Job, JobSource, NotificationState, SourceType
from app.notifications import service as notifications_service


def _source(db) -> JobSource:
    source = JobSource(name="Test Source", provider="greenhouse", identifier="test", source_type=SourceType.api, enabled=True)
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
        url="https://example.com/jobs/1",
        remote_eligibility=RemoteEligibility.unknown,
        raw_score=80.0,
        notified_at=None,
    )
    defaults.update(overrides)
    job = Job(**defaults)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


@pytest.fixture(autouse=True)
def _notifications_configured(monkeypatch):
    monkeypatch.setattr(settings, "notifications_enabled", True)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "notification_from_address", "bot@example.test")
    monkeypatch.setattr(settings, "notification_to_address", "me@example.test")
    monkeypatch.setattr(settings, "notification_score_threshold", 70.0)
    monkeypatch.setattr(settings, "notification_min_interval_hours", 0.0)
    yield


def test_not_configured_sends_nothing(db_session, monkeypatch):
    monkeypatch.setattr(settings, "notifications_enabled", False)
    source = _source(db_session)
    _job(db_session, source)
    result = notifications_service.notify_new_matches(db_session)
    assert result == {"sent": False, "reason": "not_configured", "job_count": 0}


def test_no_candidates_above_threshold_sends_nothing(db_session, monkeypatch):
    source = _source(db_session)
    _job(db_session, source, raw_score=50.0)
    result = notifications_service.notify_new_matches(db_session)
    assert result["sent"] is False
    assert result["reason"] == "no_new_matches"


def test_sends_and_marks_jobs_notified(db_session, monkeypatch):
    sent_bodies = []
    monkeypatch.setattr(
        notifications_service, "send_email", lambda subject, body: sent_bodies.append(body) or True
    )
    source = _source(db_session)
    job = _job(db_session, source, raw_score=85.0)

    result = notifications_service.notify_new_matches(db_session)

    assert result == {"sent": True, "reason": "ok", "job_count": 1}
    db_session.refresh(job)
    assert job.notified_at is not None
    assert "Software Engineer" in sent_bodies[0]


def test_never_notifies_the_same_job_twice(db_session, monkeypatch):
    monkeypatch.setattr(notifications_service, "send_email", lambda subject, body: True)
    source = _source(db_session)
    _job(db_session, source, raw_score=85.0)

    first = notifications_service.notify_new_matches(db_session)
    assert first["job_count"] == 1

    second = notifications_service.notify_new_matches(db_session)
    assert second == {"sent": False, "reason": "no_new_matches", "job_count": 0}


def test_respects_minimum_interval_between_digests(db_session, monkeypatch):
    monkeypatch.setattr(settings, "notification_min_interval_hours", 24.0)
    monkeypatch.setattr(notifications_service, "send_email", lambda subject, body: True)
    source = _source(db_session)
    _job(db_session, source, external_id="job-1", raw_score=85.0)

    first = notifications_service.notify_new_matches(db_session)
    assert first["sent"] is True

    # A second, different high-scoring job appears almost immediately -
    # it should still wait for the 24h interval, not be sent right away.
    _job(db_session, source, external_id="job-2", raw_score=90.0)
    second = notifications_service.notify_new_matches(db_session)
    assert second == {"sent": False, "reason": "min_interval_not_elapsed", "job_count": 0}


def test_send_failure_does_not_mark_jobs_notified(db_session, monkeypatch):
    monkeypatch.setattr(notifications_service, "send_email", lambda subject, body: False)
    source = _source(db_session)
    job = _job(db_session, source, raw_score=85.0)

    result = notifications_service.notify_new_matches(db_session)

    assert result["sent"] is False
    assert result["reason"] == "send_failed"
    db_session.refresh(job)
    assert job.notified_at is None
