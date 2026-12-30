from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.matching.service import recompute_all_matches
from app.profile.service import get_or_create_profile, update_profile
from app.schemas import CandidateProfileOut, CandidateProfileUpdate

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("", response_model=CandidateProfileOut)
def get_profile(db: Session = Depends(get_db)) -> CandidateProfileOut:
    profile = get_or_create_profile(db)
    return CandidateProfileOut.model_validate(profile)


@router.put("", response_model=CandidateProfileOut)
def put_profile(data: CandidateProfileUpdate, db: Session = Depends(get_db)) -> CandidateProfileOut:
    profile = get_or_create_profile(db)
    profile = update_profile(db, profile, data)
    # Every stored match is kept consistent with the latest profile,
    # not just newly discovered jobs (Part B.9 context).
    recompute_all_matches(db)
    return CandidateProfileOut.model_validate(profile)
