from datetime import datetime, timedelta, timezone

from app.discovery.eligibility import RemoteEligibility
from app.discovery.filters import (
    FRESHNESS_TIER_MAX_DAYS,
    classify_posting,
    classify_rejection,
    classify_seniority,
    compute_priority_score,
    is_location_eligible,
    matches_level,
    matches_recency,
    matches_role,
    passes_filters,
    passes_freshness_tier,
    posting_age_days,
)
from app.sources.base import RawJobPosting


def test_matches_role_accepts_known_variants():
    assert matches_role("Software Engineer, Backend")
    assert matches_role("Full-Stack Developer")
    assert matches_role("Fullstack Engineer")
    assert matches_role("Applied AI Engineer")
    assert not matches_role("Account Executive")


def test_matches_level_word_boundary_regression():
    # Real-world regression found while testing against live Greenhouse
    # data: a plain substring check for "intern" matched inside
    # "International", which is not an internship.
    assert not matches_level("Senior Software Engineer, International")
    assert matches_level("Software Engineering Intern")
    assert matches_level("New Grad Software Engineer")
    assert matches_level("Junior Backend Developer")
    assert matches_level("Associate Backend Engineer")


def test_matches_level_recognizes_phase_6_synonyms():
    # Added in Phase 6 after the instruction not to discard a listing
    # merely because its title uses an unfamiliar but relevant
    # junior-level designation.
    assert matches_level("Software Engineering Trainee")
    assert matches_level("Engineering Apprenticeship")
    assert matches_level("Software Engineer Co-op")
    assert matches_level("Early Talent - Software Engineer")
    assert matches_level("Campus Hire Software Engineer")


def test_matches_role_recognizes_generic_developer_titles():
    # "Junior Developer" has no "software" prefix, so it needs a
    # standalone \bdeveloper\b pattern, added in Phase 6.
    assert matches_role("Junior Developer")
    assert matches_role("Graduate Programmer")
    # Must not falsely match inside unrelated words.
    assert not matches_role("Business Development Associate")


def test_matches_role_recognizes_product_engineer():
    # Explicitly requested, and a real recurring title at one of this
    # project's configured sources (Linear).
    assert matches_role("Product Engineer")
    assert matches_role("Senior / Staff Product Engineer, Applied AI")


def test_matches_role_recognizes_alternative_developer_titles():
    # All of these already match via the standalone \bdeveloper\b /
    # \bai\b / \bmachine learning\b / \bfull-stack\b patterns - listed
    # explicitly since the project's review called each of them out by
    # name as required.
    assert matches_role("Associate Software Engineer")
    assert matches_role("Application Developer")
    assert matches_role("API Developer")
    assert matches_role("Python Developer")
    assert matches_role("JavaScript Developer")
    assert matches_role("React Developer")
    assert matches_role("Node.js Developer")
    assert matches_role("AI Application Developer")
    assert matches_role("Machine Learning Engineer")
    assert matches_role("Graduate Developer")
    assert matches_role("Entry-Level Developer")


def test_matches_role_generic_internship_title_needs_description_support():
    # "Paid Technical Internships" says nothing about the field by
    # itself - title alone is not enough, but a software-specific
    # description is accepted as supporting evidence.
    assert not matches_role("Paid Technical Internships")
    assert not matches_role("Paid Technical Internships", description=None)
    assert matches_role(
        "Paid Technical Internships",
        description="You'll write Python and JavaScript code, build REST APIs and ship features.",
    )
    assert matches_role(
        "Technical Internship Program",
        description="Hands-on software engineering internship working on our backend in Go.",
    )


def test_matches_role_never_reclassifies_unrelated_titles_from_description():
    # The explicit guard: a sales job mentioning Python in its
    # description must never be classified as a software role, because
    # its TITLE isn't in the narrow generic-internship allowlist at all.
    assert not matches_role(
        "Technical Sales Representative",
        description="You'll demo our Python-based analytics platform to enterprise customers.",
    )
    assert not matches_role(
        "Account Executive",
        description="Experience with SQL and APIs is a plus when discussing integrations.",
    )


def test_matches_role_rejects_bare_ai_mention_as_company_tag():
    # Real example (Mustakbil "Content Writing Intern (AI & Tech)" at
    # Centrox AI): the company's own "(AI & Tech)" industry tag in the
    # title must never be read as an AI role descriptor on its own.
    assert not matches_role("Content Writing Intern (AI & Tech)")
    assert not matches_role("Marketing Associate - AI Startup")
    # But "AI" directly modifying a real engineering role still matches.
    assert matches_role("Applied AI Engineer")
    assert matches_role("AI Engineer")
    assert matches_role("AI Researcher")


def test_matches_role_rejects_ambiguous_api_acronym_in_description():
    # Real example (Mustakbil "Internee (Admin & Accounts)" posting at
    # a pharmaceutical company): "APIs" here means Active Pharmaceutical
    # Ingredients, not Application Programming Interfaces. A bare "api"
    # mention must never be enough supporting evidence on its own.
    assert not matches_role(
        "Internee (Admin & Accounts) - Fresh Graduate (Paid Internship)",
        description="NextChem is a pharmaceutical indenting house sourcing APIs, excipients and natural extracts.",
    )
    # A software-specific phrasing of "API" still counts as real evidence.
    assert matches_role(
        "Paid Technical Internships",
        description="You'll design and build REST APIs for our backend services.",
    )


def test_matches_role_recognizes_expanded_patterns_found_by_live_audit():
    # Real titles found rejected (no_role_match) by a live audit that
    # fetched every configured source and inspected the actual rejected
    # titles, not assumptions - see the module docstring and
    # _ROLE_PATTERNS' comments for the reasoning behind each addition.
    assert matches_role("ML Intern")
    assert matches_role("ML Researcher")
    assert matches_role("Padel Computer Vision Engineer")
    assert matches_role("Forward Deployed Engineer (AI)")
    assert matches_role("QA/ Software Tester Jobs in Lahore, Pakistan")
    assert matches_role("Software Tester")
    assert matches_role("Quality Assurance Engineer")
    assert matches_role("SDET")
    assert matches_role("Data Engineer")
    assert matches_role("Mobile Engineer")
    assert matches_role("iOS Engineer")
    assert matches_role("Android Engineer")
    # Narrow qualifiers are not relaxed into bare, ambiguous terms: a
    # non-software "quality assurance" role (no "engineer"/"automation"
    # qualifier) still does not match on title alone, same as a bare
    # "qa" or "quality assurance" never did.
    assert not matches_role("Quality Assurance Manager")
    assert not matches_role("Quality Assurance Executive - Energy Deregulation")
    assert not matches_role("Medical QA Specialist I")
    # A bare, unqualified "Engineer" (seen as a real Mustakbil title,
    # "Engineer Jobs in Lahore, Pakistan") stays excluded - too
    # ambiguous across disciplines (civil, mechanical, site engineering)
    # to safely match on its own.
    assert not matches_role("Engineer Jobs in Lahore, Pakistan")
    assert not matches_role("Sales Engineer")
    assert not matches_role("Site Engineer")
    assert not matches_role("Pump Application & Technical Quotation Engineer")


def test_matches_level_recognizes_roman_numeral_one_suffix():
    # "Software Engineer I" is an industry-standard entry-level tier
    # designation; "II"/"III" explicitly are not. Found by a live audit:
    # the title alone gave no junior/senior keyword at all, so it fell
    # through to an "unknown" seniority bucket and was rejected.
    assert matches_level("Software Engineer I")
    assert matches_level("Data Analyst I")
    assert not matches_level("Software Engineer II")
    assert not matches_level("Software Engineer III")
    # Case-sensitive: a title that merely ends in a word with a
    # trailing lowercase "i" (not a separate, space-preceded token)
    # must never match.
    assert not matches_level("Senior Full Stack Developer - API")
    assert not matches_level("Backend Developer, Wifi")


def test_is_location_eligible_excludes_only_region_restricted():
    assert is_location_eligible(RemoteEligibility.worldwide)
    assert is_location_eligible(RemoteEligibility.pakistan_eligible)
    # Unknown is saved and flagged for review, never excluded outright.
    assert is_location_eligible(RemoteEligibility.unknown)
    assert not is_location_eligible(RemoteEligibility.region_restricted)


def test_matches_recency_allows_unknown_date():
    # Per the project's constraints, a missing posting date is never
    # invented or treated as "too old" just because it's unknown.
    assert matches_recency(None) is True


def test_matches_recency_rejects_old_known_date():
    old = datetime.now(timezone.utc) - timedelta(days=30)
    assert matches_recency(old) is False


def test_matches_recency_accepts_recent_known_date():
    recent = datetime.now(timezone.utc) - timedelta(days=1)
    assert matches_recency(recent) is True


def test_compute_priority_score_ranks_but_never_excludes():
    assert compute_priority_score(RemoteEligibility.pakistan_eligible, "Islamabad") == 0.30
    assert compute_priority_score(RemoteEligibility.pakistan_eligible, "Rawalpindi, Pakistan") == 0.30
    assert compute_priority_score(RemoteEligibility.pakistan_eligible, "Lahore") == 0.25
    assert compute_priority_score(RemoteEligibility.worldwide, "Remote") == 0.35
    assert compute_priority_score(RemoteEligibility.pakistan_eligible, "Karachi") == 0.10
    assert compute_priority_score(RemoteEligibility.pakistan_eligible, None) == 0.10
    # Unknown eligibility, no recognizable city: unscored, not excluded.
    assert compute_priority_score(RemoteEligibility.unknown, "Somewhere, Unspecified") == 0.0


def _raw(**overrides):
    base = dict(
        external_id="1",
        title="Software Engineering Intern",
        company="Acme",
        location="Remote",
        description=None,
        url="https://example.test/job/1",
        posted_at=None,
        eligibility=RemoteEligibility.worldwide,
    )
    base.update(overrides)
    return RawJobPosting(**base)


def test_passes_filters_requires_role_level_and_location():
    assert passes_filters(_raw())
    assert not passes_filters(_raw(title="Senior Backend Engineer"))  # no level keyword
    assert not passes_filters(_raw(title="Marketing Intern"))  # no role keyword
    assert not passes_filters(_raw(eligibility=RemoteEligibility.region_restricted))


def test_passes_filters_no_longer_rejects_on_age():
    # Explicit, documented behavior change: a live investigation found
    # role/level/location already rejected every fetched posting across
    # every configured source, so age was never actually the deciding
    # filter in practice - while it did mean an older-but-relevant
    # posting could never be shown via "extended"/"all" (see
    # passes_freshness_tier, which replaces this at display time).
    old = _raw(posted_at=datetime.now(timezone.utc) - timedelta(days=400))
    assert passes_filters(old)
    assert classify_rejection(old) is None


def test_passes_filters_allows_unknown_posting_date():
    assert passes_filters(_raw(posted_at=None))


def test_passes_filters_allows_unknown_eligibility():
    # Flagged for review downstream, but not dropped at discovery time.
    assert passes_filters(_raw(eligibility=RemoteEligibility.unknown))


def test_classify_seniority_senior_title_always_rejects_regardless_of_description():
    # The explicit guard: an employer's own "Senior" label beats
    # anything the description says, including a low years-of-
    # experience number that might appear elsewhere in boilerplate.
    accepted, bucket = classify_seniority(
        "Senior Backend Engineer", "Minimum 1 year of experience in mobile development."
    )
    assert accepted is False
    assert bucket == "senior_title"


def test_classify_seniority_intermediate_title_rejects():
    # Real GitLab title, repeated across many postings: explicitly
    # mid-level, must not be treated as junior-friendly.
    accepted, bucket = classify_seniority("Intermediate Backend Engineer", None)
    assert accepted is False
    assert bucket == "senior_title"


def test_classify_seniority_junior_title_always_accepts():
    accepted, bucket = classify_seniority("Junior Backend Developer", None)
    assert accepted is True
    assert bucket == "junior_title"


def test_classify_seniority_accepts_low_experience_from_description_when_title_is_ambiguous():
    # The real Ramp "Software Engineer, Android" case: plain title, no
    # level keyword, but the description states a genuinely junior-
    # friendly requirement. Must not be auto-rejected.
    accepted, bucket = classify_seniority(
        "Software Engineer, Android", "What You Need Minimum 1 year of experience in mobile development"
    )
    assert accepted is True
    assert bucket == "0-1"


def test_classify_seniority_rejects_high_experience_from_description():
    accepted, bucket = classify_seniority(
        "Software Engineer, Security, Cloud", "Minimum 5 years of experience building software"
    )
    assert accepted is False
    assert bucket == "3+"


def test_classify_seniority_unknown_when_ambiguous_title_and_no_decodable_description():
    # Same conservative behavior as before this change: a genuine
    # "don't know" is not treated as a pass.
    accepted, bucket = classify_seniority("Backend Engineer", "We build reliable systems together.")
    assert accepted is False
    assert bucket == "unknown"


def test_classify_seniority_description_never_overrides_senior_title_even_when_it_mentions_junior_tech():
    # The explicit guard, the other direction: a senior role that
    # happens to mention "junior" technologies/mentoring in its
    # description must still be rejected.
    accepted, bucket = classify_seniority(
        "Senior Software Engineer", "You will mentor junior engineers using entry-level tooling."
    )
    assert accepted is False
    assert bucket == "senior_title"


def test_classify_posting_independent_breakdown():
    raw = _raw(
        title="Software Engineer, Android",
        description="Minimum 1 year of experience in mobile development",
        location="New York, NY (HQ)",
        eligibility=RemoteEligibility.region_restricted,
    )
    result = classify_posting(raw, provider="ashby")
    assert result.role_matched is True
    assert result.seniority_accepted is True
    assert result.seniority_bucket == "0-1"
    assert result.location_category == "onsite_outside_pakistan"
    # Role and seniority both passed, so location is the actual reason.
    assert result.rejection_reason == "region_restricted"


def test_classify_rejection_reports_the_first_failing_reason():
    assert classify_rejection(_raw(title="Marketing Intern")) == "no_role_match"
    assert classify_rejection(_raw(title="Senior Backend Engineer")) == "no_level_match"
    assert classify_rejection(_raw(eligibility=RemoteEligibility.region_restricted)) == "region_restricted"
    assert classify_rejection(_raw()) is None


# --- freshness tiers (recent/extended/all) --------------------------------


def test_passes_freshness_tier_recent_matches_existing_default_window():
    assert FRESHNESS_TIER_MAX_DAYS["recent"] == 7
    just_inside = datetime.now(timezone.utc) - timedelta(days=6)
    just_outside = datetime.now(timezone.utc) - timedelta(days=8)
    assert passes_freshness_tier(just_inside, "recent") is True
    assert passes_freshness_tier(just_outside, "recent") is False


def test_passes_freshness_tier_extended_allows_up_to_30_days():
    within_extended = datetime.now(timezone.utc) - timedelta(days=20)
    beyond_extended = datetime.now(timezone.utc) - timedelta(days=40)
    assert passes_freshness_tier(within_extended, "recent") is False
    assert passes_freshness_tier(within_extended, "extended") is True
    assert passes_freshness_tier(beyond_extended, "extended") is False


def test_passes_freshness_tier_all_accepts_anything_with_a_known_date():
    ancient = datetime.now(timezone.utc) - timedelta(days=3650)
    assert passes_freshness_tier(ancient, "all") is True


def test_passes_freshness_tier_never_excludes_unknown_date():
    assert passes_freshness_tier(None, "recent") is True
    assert passes_freshness_tier(None, "extended") is True
    assert passes_freshness_tier(None, "all") is True


def test_posting_age_days_computed_from_posted_at_only():
    ten_days_ago = datetime.now(timezone.utc) - timedelta(days=10)
    assert posting_age_days(ten_days_ago) == 10
    assert posting_age_days(None) is None
