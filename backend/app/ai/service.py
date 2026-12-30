"""Orchestrates on-demand Groq evaluation with caching (Part C.8) and
graceful degradation (Part C.9): a Groq failure is recorded as a
`failed` JobAIEvaluation row, never raised up to break the request, and
never touches the independently-computed rule-based JobMatch.
"""

import logging

import httpx
from sqlalchemy.orm import Session

from app.ai.groq_client import GroqEvaluationError, compute_cache_key, evaluate_job
from app.ai.rate_limiter import wait_for_slot
from app.config import settings
from app.models import AIEvaluationStatus, CandidateProfile, Job, JobAIEvaluation

logger = logging.getLogger(__name__)


class GroqNotConfiguredError(Exception):
    """No GROQ_API_KEY is set - the caller should surface this as "AI
    evaluation unavailable", not as an evaluation failure."""


async def evaluate_job_with_cache(
    db: Session, client: httpx.AsyncClient, job: Job, profile: CandidateProfile
) -> JobAIEvaluation:
    if not settings.groq_api_key:
        raise GroqNotConfiguredError("GROQ_API_KEY is not configured")

    model = settings.groq_model
    cache_key = compute_cache_key(job, profile, model)

    existing = job.ai_evaluation
    if existing is not None and existing.cache_key == cache_key and existing.status == AIEvaluationStatus.succeeded:
        return existing

    evaluation = existing
    if evaluation is None:
        evaluation = JobAIEvaluation(job_id=job.id)
        db.add(evaluation)

    try:
        await wait_for_slot(settings.groq_min_interval_seconds)
        result = await evaluate_job(client, job, profile)
    except GroqEvaluationError as exc:
        logger.warning("Groq evaluation failed for job %s: %s", job.id, exc)
        evaluation.cache_key = cache_key
        evaluation.model_used = model
        evaluation.status = AIEvaluationStatus.failed
        evaluation.error_message = str(exc)[:2000]
        db.commit()
        db.refresh(evaluation)
        return evaluation

    evaluation.cache_key = cache_key
    evaluation.model_used = model
    evaluation.status = AIEvaluationStatus.succeeded
    evaluation.overall_assessment = result["overall_assessment"]
    evaluation.matching_skills = result["matching_skills"]
    evaluation.missing_skills = result["missing_skills"]
    evaluation.experience_compatibility = result["experience_compatibility"]
    evaluation.location_eligibility = result["location_eligibility"]
    evaluation.application_recommendation = result["application_recommendation"]
    evaluation.explanation = result["explanation"]
    evaluation.error_message = None

    # Keep Job's denormalized quick-access mirrors in sync.
    job.ai_summary = result["overall_assessment"]
    job.ai_fit_rationale = result["explanation"]

    db.commit()
    db.refresh(evaluation)
    return evaluation
