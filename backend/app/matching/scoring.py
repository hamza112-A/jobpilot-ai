"""Deterministic, rule-based job-to-profile matching (Phase 4 Part B).

Runs before, and independently of, any LLM call - per the project's
"rule-based before AI" principle, this is the baseline that stays fully
functional with no Groq key configured. Four dimensions, each scored
0.0-1.0, then combined by the configured weights into a single 0-100
overall score. A job is never discarded for scoring low - the score is
stored and displayed, not used to filter what gets saved (that already
happened at discovery time via app.discovery.filters).
"""

import re
from dataclasses import dataclass, field

from app.discovery.eligibility import RemoteEligibility
from app.discovery.experience import ACCEPTABLE_EXPERIENCE_BUCKETS, UNKNOWN, classify_experience_bucket
from app.discovery.filters import matches_level
from app.matching.extraction import extract_years_of_experience
from app.matching.skill_synonyms import SKILL_SYNONYMS, all_surface_forms
from app.matching.skills_vocabulary import SKILLS_VOCABULARY
from app.models import (
    CandidateExperienceLevel,
    CandidateProfile,
    Job,
    MatchingWeights,
    RemotePreference,
    SeniorityLevel,
)

# Every synonym surface form mapped back to its canonical skill, so a
# candidate who writes "JS" in their profile is recognized as having
# "javascript" without the profile text itself needing to be rewritten.
_SYNONYM_TO_CANONICAL = {
    synonym: canonical for canonical, synonyms in SKILL_SYNONYMS.items() for synonym in synonyms
}


def canonicalize_skill(term: str) -> str:
    normalized = term.strip().lower()
    return _SYNONYM_TO_CANONICAL.get(normalized, normalized)

JUNIOR_SENIORITY_LEVELS = {
    SeniorityLevel.intern,
    SeniorityLevel.fresh_graduate,
    SeniorityLevel.junior,
    SeniorityLevel.entry_level,
}

_SENIOR_TITLE_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        r"\bsenior\b",
        r"\bstaff\b",
        r"\bprincipal\b",
        r"\blead\b",
        r"\bdirector\b",
        r"\bhead of\b",
        r"\bmanager\b",
    ]
]


def _term_pattern(term: str) -> str:
    # Word-boundary regex for plain alphanumeric terms (e.g. "python"),
    # which avoids matching inside an unrelated longer word; terms with
    # punctuation (e.g. "c++", ".net", "ci/cd") use a plain substring
    # match instead, since \b doesn't behave usefully around symbols.
    if re.fullmatch(r"[a-z0-9 ]+", term):
        return r"\b" + re.escape(term) + r"\b"
    return re.escape(term)


def _compile_skill_pattern(canonical_skill: str) -> re.Pattern:
    # Matches the canonical spelling OR any of its known synonyms
    # (see app.matching.skill_synonyms) - e.g. the "javascript" pattern
    # also matches a bare "JS" in the job text.
    alternatives = "|".join(_term_pattern(form) for form in all_surface_forms(canonical_skill))
    return re.compile(alternatives, re.IGNORECASE)


_SKILL_PATTERNS = {term: _compile_skill_pattern(term) for term in SKILLS_VOCABULARY}


@dataclass(frozen=True)
class MatchResult:
    overall_score: float
    skill_score: float
    role_seniority_score: float
    location_score: float
    suitability_score: float
    matching_skills: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)
    explanation: str = ""


def _job_text(job: Job) -> str:
    return f"{job.title or ''} {job.description or ''}"


def extract_job_skills(job: Job) -> list[str]:
    """Which vocabulary skills this posting's own text appears to
    mention - the rule-based system's only available proxy for "skills
    this job requires", since sources give free text, not a structured
    requirements list."""
    text = _job_text(job)
    return [term for term, pattern in _SKILL_PATTERNS.items() if pattern.search(text)]


def compute_skill_score(profile: CandidateProfile, job: Job) -> tuple[float, list[str], list[str]]:
    profile_skills = {canonicalize_skill(s) for s in profile.skills if s and s.strip()}
    job_skills = extract_job_skills(job)

    if not job_skills:
        # No identifiable required skill in the text - nothing to
        # penalize the candidate for not having.
        return 1.0, [], []

    matching = sorted(s for s in job_skills if s in profile_skills)
    missing = sorted(s for s in job_skills if s not in profile_skills)
    score = len(matching) / len(job_skills)
    return score, matching, missing


# Each experience bucket's midpoint in years, used by
# compute_experience_compatibility to measure "how far" a job's stated
# requirement is from the candidate's own stated experience. RANGE_3_PLUS
# has no real ceiling; 4.0 is a deliberately modest stand-in (one year
# past the bucket's floor) so a "3+" job isn't scored as infinitely far
# from every candidate.
_BUCKET_MIDPOINT_YEARS = {
    "no_experience": 0.0,
    "0-1": 0.5,
    "1-2": 1.5,
    "2-3": 2.5,
    "3+": 4.0,
}

# A candidate's own CandidateExperienceLevel reuses the exact same
# bucket strings as a job's classify_experience_bucket() result
# (see CandidateExperienceLevel's docstring) - this set is just the
# ones that mean "I have a specific level", excluding "any".
_CANDIDATE_BUCKET_VALUES = set(_BUCKET_MIDPOINT_YEARS)


def compute_experience_compatibility(profile: CandidateProfile | None, job: Job) -> tuple[float, str]:
    """How well a job's stated years-of-experience requirement fits the
    candidate's own stated experience - two distinct numbers, never
    conflated (see CandidateExperienceLevel's docstring).

    - The job's requirement is unknown (no decodable number) -> a
      neutral 0.6: not penalized, since "the posting didn't say" is not
      the candidate's fault, but not a full 1.0 either, since it's
      genuinely unverified.
    - The candidate has no stated preference (profile is None,
      `experience_level` is unset, or explicitly "any") -> falls back
      to this project's general junior-friendly bar: a 1.0 if the job's
      bucket is one of ACCEPTABLE_EXPERIENCE_BUCKETS
      (no_experience/0-1/1-2), else 0.3 - this is the same bar
      app.discovery.filters already uses to decide inclusion, so a job
      that passed discovery's own filter is never contradicted here by
      a stricter standard.
    - The candidate HAS a stated level -> scored by how far the job's
      bucket midpoint sits above the candidate's own (never penalized
      for a job requiring *less* than the candidate has) - "do not
      automatically reject a job simply because it requires 1-2 years"
      is honored structurally: a candidate one bucket below a job's
      requirement scores 0.7, not an automatic rejection.
    """
    years_min, _years_max = extract_years_of_experience(_job_text(job))
    job_bucket = classify_experience_bucket(years_min)

    if job_bucket == UNKNOWN:
        return 0.6, "This posting does not state a required years of experience."

    candidate_level = getattr(profile, "experience_level", None) if profile is not None else None
    if candidate_level is None or candidate_level == CandidateExperienceLevel.any:
        if job_bucket in ACCEPTABLE_EXPERIENCE_BUCKETS:
            return 1.0, f"Required experience ({job_bucket} years) is within a typical junior-friendly range."
        return 0.3, f"Required experience ({job_bucket} years) likely exceeds a junior-friendly range."

    candidate_bucket = candidate_level.value
    if candidate_bucket not in _CANDIDATE_BUCKET_VALUES:
        # Defensive only - every real CandidateExperienceLevel other
        # than "any" is one of these keys.
        return 0.6, "Candidate experience level could not be compared."

    diff = _BUCKET_MIDPOINT_YEARS[job_bucket] - _BUCKET_MIDPOINT_YEARS[candidate_bucket]
    if diff <= 0:
        return 1.0, f"Required experience ({job_bucket} years) is within your stated experience."
    if diff <= 1.5:
        return 0.7, f"Required experience ({job_bucket} years) is slightly above your stated experience."
    if diff <= 3:
        return 0.4, f"Required experience ({job_bucket} years) is well above your stated experience."
    return 0.2, f"Required experience ({job_bucket} years) is far above your stated experience."


def compute_role_seniority_score(profile: CandidateProfile, job: Job) -> float:
    title = job.title or ""

    if not profile.preferred_roles:
        role_component = 1.0
    else:
        role_component = (
            1.0
            if any(role.strip().lower() in title.lower() for role in profile.preferred_roles if role.strip())
            else 0.3
        )

    if profile.seniority is None:
        seniority_component = 0.6
    else:
        # The title alone is never trusted if the description's own
        # stated years-of-experience contradicts it (e.g. a "Junior
        # Developer" posting that actually demands 5+ years is not
        # really junior-friendly, whatever the title says).
        experience_score, _experience_note = compute_experience_compatibility(profile, job)
        experience_contradicts_junior_title = experience_score <= 0.4
        senior_signal = any(p.search(title) for p in _SENIOR_TITLE_PATTERNS) or experience_contradicts_junior_title
        junior_signal = matches_level(title) and not experience_contradicts_junior_title
        if profile.seniority in JUNIOR_SENIORITY_LEVELS:
            if senior_signal:
                seniority_component = 0.2
            elif junior_signal:
                seniority_component = 1.0
            else:
                seniority_component = 0.6
        else:
            if senior_signal:
                seniority_component = 1.0
            elif junior_signal:
                seniority_component = 0.4
            else:
                seniority_component = 0.6

    return (role_component + seniority_component) / 2


def compute_location_score(profile: CandidateProfile, job: Job) -> float:
    eligibility = job.remote_eligibility
    preferred = {p.strip().lower() for p in profile.preferred_locations if p and p.strip()}
    location_text = (job.location or "").lower()

    if not preferred and profile.remote_preference == RemotePreference.no_preference:
        return 1.0

    text_match = bool(preferred) and any(p in location_text for p in preferred)
    eligible_remote = eligibility in (RemoteEligibility.worldwide, RemoteEligibility.pakistan_eligible)

    if profile.remote_preference == RemotePreference.remote_only:
        if eligible_remote:
            return 1.0
        return 0.4 if eligibility == RemoteEligibility.unknown else 0.0

    if text_match:
        return 1.0
    if eligible_remote:
        return 0.8
    if eligibility == RemoteEligibility.unknown:
        return 0.4
    return 0.2  # region_restricted - such jobs are already excluded at discovery time


def compute_suitability_score(profile: CandidateProfile | None, job: Job) -> float:
    """Whether this posting objectively calls itself out as
    intern/entry-level/junior-friendly - independent of the candidate's
    own seniority field, reusing the exact vocabulary discovery's role
    filter already uses (see app.discovery.filters.matches_level).

    A junior-looking title is overridden when the description's own
    stated years-of-experience contradicts it (see
    compute_role_seniority_score for the same rule applied there)."""
    experience_score, _experience_note = compute_experience_compatibility(profile, job)
    if experience_score <= 0.4:
        return 0.3
    return 1.0 if matches_level(job.title or "") else 0.3


def _explanation(
    matching_skills: list[str],
    missing_skills: list[str],
    skill_score: float,
    role_seniority_score: float,
    location_score: float,
    suitability_score: float,
    experience_note: str,
) -> str:
    parts = []
    if matching_skills:
        parts.append(f"Matches {len(matching_skills)} known skill(s): {', '.join(matching_skills)}.")
    if missing_skills:
        parts.append(f"Missing {len(missing_skills)} skill(s) the posting mentions: {', '.join(missing_skills)}.")
    if not matching_skills and not missing_skills:
        parts.append("No specific skills identified in the posting text.")
    parts.append(
        f"Role/seniority fit {role_seniority_score:.0%}, location/remote fit {location_score:.0%}, "
        f"entry-level suitability {suitability_score:.0%}."
    )
    parts.append(experience_note)
    return " ".join(parts)


def compute_match(profile: CandidateProfile, job: Job, weights: MatchingWeights) -> MatchResult:
    skill_score, matching_skills, missing_skills = compute_skill_score(profile, job)
    role_seniority_score = compute_role_seniority_score(profile, job)
    location_score = compute_location_score(profile, job)
    suitability_score = compute_suitability_score(profile, job)
    _experience_score, experience_note = compute_experience_compatibility(profile, job)

    overall = (
        skill_score * weights.skill_weight
        + role_seniority_score * weights.role_seniority_weight
        + location_score * weights.location_weight
        + suitability_score * weights.suitability_weight
    ) * 100

    return MatchResult(
        overall_score=round(overall, 1),
        skill_score=round(skill_score, 3),
        role_seniority_score=round(role_seniority_score, 3),
        location_score=round(location_score, 3),
        suitability_score=round(suitability_score, 3),
        matching_skills=matching_skills,
        missing_skills=missing_skills,
        explanation=_explanation(
            matching_skills,
            missing_skills,
            skill_score,
            role_seniority_score,
            location_score,
            suitability_score,
            experience_note,
        ),
    )
