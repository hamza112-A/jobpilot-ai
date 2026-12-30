"""Single-user candidate profile (singleton row) - every field is
user-provided only; nothing here is ever fabricated. A missing profile
is created blank, never seeded with placeholder content.
"""

from sqlalchemy.orm import Session

from app.models import CandidateProfile
from app.schemas import CandidateProfileUpdate


def get_or_create_profile(db: Session) -> CandidateProfile:
    profile = db.query(CandidateProfile).order_by(CandidateProfile.id).first()
    if profile is None:
        profile = CandidateProfile()
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


def update_profile(db: Session, profile: CandidateProfile, data: CandidateProfileUpdate) -> CandidateProfile:
    profile.education = [e.model_dump() for e in data.education]
    profile.skills = data.skills
    profile.experience = [e.model_dump() for e in data.experience]
    profile.projects = [p.model_dump() for p in data.projects]
    profile.preferred_roles = data.preferred_roles
    profile.preferred_locations = data.preferred_locations
    profile.seniority = data.seniority
    profile.experience_level = data.experience_level
    profile.remote_preference = data.remote_preference
    profile.salary_expectation_min = data.salary_expectation_min
    profile.salary_expectation_max = data.salary_expectation_max
    profile.salary_currency = data.salary_currency
    db.commit()
    db.refresh(profile)
    return profile
