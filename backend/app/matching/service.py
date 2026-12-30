"""Persists rule-based matches: always computed, never skipped for a
low score (Phase 4 Part B.9). Called once per job at discovery/upsert
time, and in bulk whenever the candidate profile or the weights change.
"""

from sqlalchemy.orm import Session

from app.matching.scoring import compute_match
from app.models import CandidateProfile, Job, JobMatch, MatchingWeights


def get_or_create_weights(db: Session) -> MatchingWeights:
    weights = db.query(MatchingWeights).order_by(MatchingWeights.id).first()
    if weights is None:
        weights = MatchingWeights()
        db.add(weights)
        db.commit()
        db.refresh(weights)
    return weights


def compute_and_save_match(db: Session, profile: CandidateProfile, job: Job, weights: MatchingWeights) -> JobMatch:
    result = compute_match(profile, job, weights)

    match = job.match
    if match is None:
        match = JobMatch(job_id=job.id)
        db.add(match)

    match.overall_score = result.overall_score
    match.skill_score = result.skill_score
    match.role_seniority_score = result.role_seniority_score
    match.location_score = result.location_score
    match.suitability_score = result.suitability_score
    match.matching_skills = result.matching_skills
    match.missing_skills = result.missing_skills
    match.explanation = result.explanation

    # Keep Job's denormalized quick-access mirror in sync.
    job.raw_score = result.overall_score

    db.flush()
    return match


def recompute_all_matches(db: Session) -> int:
    """Called whenever the profile or weights change, so every stored
    match stays consistent with the latest profile - not just newly
    discovered jobs."""
    profile = db.query(CandidateProfile).order_by(CandidateProfile.id).first()
    weights = get_or_create_weights(db)
    if profile is None:
        return 0

    jobs = db.query(Job).all()
    for job in jobs:
        compute_and_save_match(db, profile, job, weights)
    db.commit()
    return len(jobs)
