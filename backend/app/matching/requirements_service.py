"""Persistence for structured requirement extraction + quality warnings.

Mirrors app.matching.service's upsert pattern for JobMatch, but this is
profile-independent - it runs once per job (on create, and again on
every later "touch" in case the posting text changed), never per
profile.
"""

from sqlalchemy.orm import Session

from app.discovery.experience import classify_experience_bucket
from app.matching.extraction import extract_requirements
from app.matching.quality import compute_quality_warnings
from app.models import Job, JobRequirements


def compute_and_save_requirements(db: Session, job: Job) -> JobRequirements:
    extraction = extract_requirements(job)
    warnings = compute_quality_warnings(job)

    existing = db.query(JobRequirements).filter(JobRequirements.job_id == job.id).one_or_none()
    if existing is None:
        existing = JobRequirements(job_id=job.id)
        db.add(existing)

    existing.years_experience_min = extraction.years_experience_min
    existing.years_experience_max = extraction.years_experience_max
    existing.years_experience_text = extraction.years_experience_text
    existing.years_experience_bucket = classify_experience_bucket(extraction.years_experience_min)
    existing.education_requirement = extraction.education_requirement
    existing.employment_type = extraction.employment_type
    existing.salary_min = extraction.salary_min
    existing.salary_max = extraction.salary_max
    existing.salary_currency = extraction.salary_currency
    existing.sponsorship_note = extraction.sponsorship_note
    existing.application_deadline_text = extraction.application_deadline_text
    existing.quality_warnings = warnings

    db.flush()
    return existing
