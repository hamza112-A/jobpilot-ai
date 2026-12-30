from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.matching.service import get_or_create_weights, recompute_all_matches
from app.schemas import MatchingWeightsOut, MatchingWeightsUpdate

router = APIRouter(prefix="/matching", tags=["matching"])


@router.get("/weights", response_model=MatchingWeightsOut)
def get_weights(db: Session = Depends(get_db)) -> MatchingWeightsOut:
    weights = get_or_create_weights(db)
    return MatchingWeightsOut.model_validate(weights)


@router.put("/weights", response_model=MatchingWeightsOut)
def put_weights(data: MatchingWeightsUpdate, db: Session = Depends(get_db)) -> MatchingWeightsOut:
    weights = get_or_create_weights(db)
    weights.skill_weight = data.skill_weight
    weights.role_seniority_weight = data.role_seniority_weight
    weights.location_weight = data.location_weight
    weights.suitability_weight = data.suitability_weight
    db.commit()
    db.refresh(weights)
    recompute_all_matches(db)
    return MatchingWeightsOut.model_validate(weights)
