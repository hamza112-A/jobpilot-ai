"""Unit tests for the pure, deterministic rule-based scoring functions
in app.matching.scoring - no DB, no HTTP, just inputs and outputs."""

from app.discovery.eligibility import RemoteEligibility
from app.matching.scoring import (
    compute_experience_compatibility,
    compute_location_score,
    compute_match,
    compute_role_seniority_score,
    compute_skill_score,
    compute_suitability_score,
)
from app.models import CandidateExperienceLevel, CandidateProfile, Job, MatchingWeights, RemotePreference, SeniorityLevel


def _profile(**overrides) -> CandidateProfile:
    defaults = dict(
        education=[],
        skills=[],
        experience=[],
        projects=[],
        preferred_roles=[],
        preferred_locations=[],
        seniority=None,
        experience_level=None,
        remote_preference=RemotePreference.no_preference,
    )
    defaults.update(overrides)
    return CandidateProfile(**defaults)


def _job(**overrides) -> Job:
    defaults = dict(
        title="Software Engineer",
        description="",
        location=None,
        remote_eligibility=RemoteEligibility.unknown,
    )
    defaults.update(overrides)
    return Job(**defaults)


def _weights() -> MatchingWeights:
    return MatchingWeights(
        skill_weight=0.40, role_seniority_weight=0.25, location_weight=0.25, suitability_weight=0.10
    )


# --- skill overlap ---------------------------------------------------


def test_skill_score_full_match():
    profile = _profile(skills=["python", "react"])
    job = _job(description="We need a Python and React developer.")
    score, matching, missing = compute_skill_score(profile, job)
    assert score == 1.0
    assert matching == ["python", "react"]
    assert missing == []


def test_skill_score_detects_missing_skills():
    profile = _profile(skills=["python"])
    job = _job(description="Must know Python, Go and Kubernetes.")
    score, matching, missing = compute_skill_score(profile, job)
    assert matching == ["python"]
    assert missing == ["go", "kubernetes"]
    assert 0 < score < 1


def test_skill_score_no_identifiable_skills_is_neutral():
    profile = _profile(skills=["python"])
    job = _job(title="Generalist", description="Join our team and make an impact.")
    score, matching, missing = compute_skill_score(profile, job)
    assert score == 1.0
    assert matching == []
    assert missing == []


def test_skill_score_does_not_match_substrings():
    # "go" as a vocabulary term must not match inside "golang" oddities
    # or unrelated words like "ongoing" - word-boundary matching.
    profile = _profile(skills=["go"])
    job = _job(description="This is an ongoing project with great growth.")
    score, matching, missing = compute_skill_score(profile, job)
    assert matching == []
    assert missing == []


# --- role & seniority --------------------------------------------------


def test_role_seniority_no_preference_is_neutral_high():
    profile = _profile()
    job = _job(title="Software Engineer")
    assert compute_role_seniority_score(profile, job) >= 0.5


def test_role_seniority_matches_preferred_role():
    profile = _profile(preferred_roles=["data scientist"])
    matching_job = _job(title="Data Scientist")
    other_job = _job(title="Software Engineer")
    assert compute_role_seniority_score(profile, matching_job) > compute_role_seniority_score(profile, other_job)


def test_role_seniority_penalizes_senior_posting_for_fresh_graduate():
    profile = _profile(seniority=SeniorityLevel.fresh_graduate)
    senior_job = _job(title="Senior Software Engineer")
    junior_job = _job(title="Junior Software Engineer")
    assert compute_role_seniority_score(profile, senior_job) < compute_role_seniority_score(profile, junior_job)


def test_role_seniority_favors_senior_posting_for_senior_candidate():
    profile = _profile(seniority=SeniorityLevel.senior)
    senior_job = _job(title="Senior Software Engineer")
    junior_job = _job(title="Junior Software Engineer")
    assert compute_role_seniority_score(profile, senior_job) > compute_role_seniority_score(profile, junior_job)


# --- location & remote eligibility --------------------------------------


def test_location_score_no_preference_is_full():
    profile = _profile()
    job = _job(location="Anywhere", remote_eligibility=RemoteEligibility.region_restricted)
    assert compute_location_score(profile, job) == 1.0


def test_location_score_matches_preferred_city():
    profile = _profile(preferred_locations=["Islamabad"])
    job = _job(location="Islamabad, Pakistan", remote_eligibility=RemoteEligibility.unknown)
    assert compute_location_score(profile, job) == 1.0


def test_location_score_worldwide_remote_is_eligible_even_without_city_match():
    profile = _profile(preferred_locations=["Islamabad"])
    job = _job(location="Remote - Worldwide", remote_eligibility=RemoteEligibility.worldwide)
    score = compute_location_score(profile, job)
    assert score >= 0.8


def test_location_score_remote_only_preference_rejects_non_remote_job():
    profile = _profile(remote_preference=RemotePreference.remote_only)
    job = _job(location="San Francisco, onsite only", remote_eligibility=RemoteEligibility.region_restricted)
    assert compute_location_score(profile, job) == 0.0


def test_location_score_remote_only_preference_accepts_worldwide_remote():
    profile = _profile(remote_preference=RemotePreference.remote_only)
    job = _job(location="Remote", remote_eligibility=RemoteEligibility.worldwide)
    assert compute_location_score(profile, job) == 1.0


# --- fresh-grad / internship suitability --------------------------------


def test_suitability_score_high_for_internship_title():
    job = _job(title="Software Engineering Intern")
    assert compute_suitability_score(None, job) == 1.0


def test_suitability_score_lower_for_unmarked_title():
    job = _job(title="Software Engineer")
    assert compute_suitability_score(None, job) < 1.0


# --- Phase 7: description contradicting a junior-looking title ----------


def test_suitability_score_overridden_when_description_demands_years_of_experience():
    # "Junior" title would normally score 1.0, but the description's
    # own text makes clear this isn't really entry-level-friendly.
    job = _job(title="Junior Software Engineer", description="Requires a minimum of 5 years of experience.")
    assert compute_suitability_score(None, job) == 0.3


def test_role_seniority_score_overridden_when_description_demands_years_of_experience():
    profile = _profile(seniority=SeniorityLevel.fresh_graduate)
    contradicted_job = _job(
        title="Junior Software Engineer", description="Requires a minimum of 6 years of experience."
    )
    plain_junior_job = _job(title="Junior Software Engineer", description="")
    # The contradiction is treated like a senior-title signal for a
    # junior-seeking candidate, so it scores strictly lower than the
    # same "Junior" title with no contradicting experience requirement.
    assert compute_role_seniority_score(profile, contradicted_job) < compute_role_seniority_score(
        profile, plain_junior_job
    )


def test_role_seniority_score_not_overridden_for_low_experience_requirement():
    profile = _profile(seniority=SeniorityLevel.fresh_graduate)
    job = _job(title="Junior Software Engineer", description="0-1 years of experience is fine.")
    score = compute_role_seniority_score(profile, job)
    assert score == 1.0


# --- Phase 7: skill synonym matching --------------------------------------


def test_skill_score_matches_synonym_in_profile_against_canonical_in_job():
    profile = _profile(skills=["JS"])
    job = _job(description="We use JavaScript extensively on the frontend.")
    score, matching, missing = compute_skill_score(profile, job)
    assert "javascript" in matching
    assert score == 1.0


def test_skill_score_matches_synonym_in_job_against_canonical_in_profile():
    profile = _profile(skills=["postgresql"])
    job = _job(description="Experience with Postgres is a plus.")
    score, matching, missing = compute_skill_score(profile, job)
    assert "postgresql" in matching


# --- overall combination -------------------------------------------------


def test_compute_match_returns_0_to_100_and_never_discards():
    profile = _profile(skills=["rust"], seniority=SeniorityLevel.senior)
    job = _job(title="Junior Python Developer", description="Needs Python.")
    weights = _weights()
    result = compute_match(profile, job, weights)
    assert 0.0 <= result.overall_score <= 100.0
    # A low score is still a full, returned result - never None/skipped.
    assert result.explanation


def test_compute_match_weights_affect_overall_score():
    profile = _profile(skills=["python"])
    job = _job(title="Senior Python Engineer", description="Needs Python.", location="Unknown")

    skill_heavy = MatchingWeights(skill_weight=1.0, role_seniority_weight=0.0, location_weight=0.0, suitability_weight=0.0)
    role_heavy = MatchingWeights(skill_weight=0.0, role_seniority_weight=1.0, location_weight=0.0, suitability_weight=0.0)

    skill_result = compute_match(profile, job, skill_heavy)
    role_result = compute_match(profile, job, role_heavy)
    assert skill_result.overall_score != role_result.overall_score


# --- experience compatibility (Part A) ------------------------------------


def test_experience_compatibility_unknown_job_requirement_is_neutral():
    profile = _profile(experience_level=CandidateExperienceLevel.range_1_2)
    job = _job(description="Join our great team.")
    score, note = compute_experience_compatibility(profile, job)
    assert score == 0.6
    assert "does not state" in note


def test_experience_compatibility_no_candidate_preference_accepts_junior_friendly():
    job = _job(description="0-1 years of experience is fine.")
    score, _note = compute_experience_compatibility(None, job)
    assert score == 1.0


def test_experience_compatibility_no_candidate_preference_rejects_senior_requirement():
    job = _job(description="Minimum of 6 years of experience required.")
    score, _note = compute_experience_compatibility(None, job)
    assert score == 0.3


def test_experience_compatibility_any_preference_behaves_like_no_preference():
    profile = _profile(experience_level=CandidateExperienceLevel.any)
    job = _job(description="Minimum of 6 years of experience required.")
    score, _note = compute_experience_compatibility(profile, job)
    assert score == 0.3


def test_experience_compatibility_within_stated_experience_is_full_score():
    # Candidate says 1-2 years; job wants 0-1 (less than what they have).
    profile = _profile(experience_level=CandidateExperienceLevel.range_1_2)
    job = _job(description="0-1 years of experience is fine.")
    score, note = compute_experience_compatibility(profile, job)
    assert score == 1.0
    assert "within your stated experience" in note


def test_experience_compatibility_does_not_auto_reject_one_bucket_above():
    # Candidate is fresh (no_experience); job wants 1-2 years - not an
    # automatic rejection, per "do not automatically reject a job
    # simply because it requires 1-2 years".
    profile = _profile(experience_level=CandidateExperienceLevel.no_experience)
    job = _job(description="1-2 years of experience required.")
    score, note = compute_experience_compatibility(profile, job)
    assert score == 0.7
    assert "slightly above" in note


def test_experience_compatibility_penalizes_far_above_requirement():
    profile = _profile(experience_level=CandidateExperienceLevel.no_experience)
    job = _job(description="Minimum of 6 years of experience required.")
    score, note = compute_experience_compatibility(profile, job)
    assert score <= 0.4
    assert "above your stated experience" in note


def test_suitability_score_accepts_none_profile_with_no_description():
    # Guards against a regression where compute_suitability_score
    # stops tolerating a None profile (several existing tests call it
    # that way, e.g. test_suitability_score_high_for_internship_title).
    job = _job(title="Software Engineering Intern")
    assert compute_suitability_score(None, job) == 1.0
