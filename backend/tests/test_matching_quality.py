"""Unit tests for app.matching.quality - pure functions, no DB."""

from app.discovery.eligibility import RemoteEligibility
from app.matching.quality import compute_quality_warnings
from app.models import Job


def _job(**overrides) -> Job:
    defaults = dict(
        title="Software Engineering Intern",
        description="",
        company="Acme Corp",
        url="https://example.com/jobs/1",
        remote_eligibility=RemoteEligibility.unknown,
    )
    defaults.update(overrides)
    return Job(**defaults)


def test_no_warnings_for_a_clean_posting():
    job = _job(description="Join our backend team building APIs in Python.")
    assert compute_quality_warnings(job) == []


def test_warns_on_unpaid_internship():
    job = _job(description="This is an unpaid internship with flexible hours.")
    warnings = compute_quality_warnings(job)
    assert any("unpaid" in w.lower() for w in warnings)


def test_does_not_warn_unpaid_for_non_internship_role():
    job = _job(title="Software Engineer", description="This role offers no stipend for relocation.")
    # "no stipend" alone without "intern" in the text should not trigger
    # the unpaid-internship warning specifically.
    warnings = compute_quality_warnings(job)
    assert not any("unpaid" in w.lower() for w in warnings)


def test_warns_on_payment_request():
    job = _job(description="Candidates must pay a registration fee to apply for this position.")
    warnings = compute_quality_warnings(job)
    assert any("fee" in w.lower() or "scam" in w.lower() for w in warnings)


def test_warns_on_missing_company():
    job = _job(company=None)
    warnings = compute_quality_warnings(job)
    assert any("company" in w.lower() for w in warnings)


def test_warns_on_url_shortener():
    job = _job(url="https://bit.ly/abc123")
    warnings = compute_quality_warnings(job)
    assert any("shortener" in w.lower() for w in warnings)


def test_no_warning_for_normal_url():
    job = _job(url="https://boards.greenhouse.io/acme/jobs/123")
    warnings = compute_quality_warnings(job)
    assert not any("shortener" in w.lower() for w in warnings)
