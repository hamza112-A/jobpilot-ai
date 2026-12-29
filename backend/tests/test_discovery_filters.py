from datetime import datetime, timedelta, timezone

from app.discovery.eligibility import RemoteEligibility
from app.discovery.filters import (
    compute_priority_score,
    is_location_eligible,
    matches_level,
    matches_recency,
    matches_role,
    passes_filters,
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


def test_passes_filters_requires_every_dimension():
    assert passes_filters(_raw())
    assert not passes_filters(_raw(title="Senior Backend Engineer"))  # no level keyword
    assert not passes_filters(_raw(title="Marketing Intern"))  # no role keyword
    assert not passes_filters(_raw(eligibility=RemoteEligibility.region_restricted))
    assert not passes_filters(_raw(posted_at=datetime.now(timezone.utc) - timedelta(days=30)))


def test_passes_filters_allows_unknown_posting_date():
    assert passes_filters(_raw(posted_at=None))


def test_passes_filters_allows_unknown_eligibility():
    # Flagged for review downstream, but not dropped at discovery time.
    assert passes_filters(_raw(eligibility=RemoteEligibility.unknown))
