"""Builds and sends a notification digest for newly-discovered,
high-scoring jobs (Phase 8 Part A).

Runs once at the end of every discovery cycle (see
app.discovery.service.run_discovery). Never notifies about the same
job twice (Job.notified_at), and never sends more than one digest
within notification_min_interval_hours - the single knob that also
produces "daily"/"weekly" behavior when set to 24/168, rather than
separate scheduling code for each mode.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Job, NotificationState
from app.notifications.email import is_configured, send_email

logger = logging.getLogger(__name__)


def _get_or_create_state(db: Session) -> NotificationState:
    state = db.query(NotificationState).order_by(NotificationState.id).first()
    if state is None:
        state = NotificationState(last_sent_at=None)
        db.add(state)
        db.commit()
        db.refresh(state)
    return state


def _build_digest(jobs: list[Job]) -> str:
    lines = [f"JobPilot AI found {len(jobs)} new high-scoring job(s):", ""]
    for job in jobs:
        lines.append(f"- {job.title} at {job.company or 'Unknown company'} (score: {job.raw_score:.0f})")
        if job.url:
            lines.append(f"  {job.url}")
    return "\n".join(lines)


def notify_new_matches(db: Session) -> dict:
    """Returns a small summary dict for logging/testing - never raises,
    since a notification failure must never break discovery."""
    if not is_configured():
        return {"sent": False, "reason": "not_configured", "job_count": 0}

    state = _get_or_create_state(db)
    now = datetime.now(timezone.utc)
    if state.last_sent_at is not None:
        earliest_next = state.last_sent_at + timedelta(hours=settings.notification_min_interval_hours)
        if now < earliest_next:
            return {"sent": False, "reason": "min_interval_not_elapsed", "job_count": 0}

    candidates = (
        db.query(Job)
        .filter(Job.notified_at.is_(None))
        .filter(Job.raw_score.isnot(None))
        .filter(Job.raw_score >= settings.notification_score_threshold)
        .order_by(Job.raw_score.desc())
        .all()
    )
    if not candidates:
        return {"sent": False, "reason": "no_new_matches", "job_count": 0}

    body = _build_digest(candidates)
    success = send_email(f"JobPilot AI: {len(candidates)} new high-scoring job(s)", body)
    if not success:
        logger.warning("Notification digest failed to send for %d candidate job(s)", len(candidates))
        return {"sent": False, "reason": "send_failed", "job_count": len(candidates)}

    for job in candidates:
        job.notified_at = now
    state.last_sent_at = now
    db.commit()
    return {"sent": True, "reason": "ok", "job_count": len(candidates)}
