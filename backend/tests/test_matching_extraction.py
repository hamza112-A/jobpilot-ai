"""Unit tests for app.matching.extraction - pure functions, no DB."""

from app.discovery.eligibility import RemoteEligibility
from app.matching.extraction import (
    extract_requirements,
    extract_years_of_experience,
    extract_years_of_experience_detailed,
)
from app.models import EmploymentType, Job


def _job(**overrides) -> Job:
    defaults = dict(title="Software Engineer", description="", remote_eligibility=RemoteEligibility.unknown)
    defaults.update(overrides)
    return Job(**defaults)


def test_extract_years_of_experience_range():
    low, high = extract_years_of_experience("Requires 3-5 years of experience in backend development.")
    assert low == 3.0
    assert high == 5.0


def test_extract_years_of_experience_minimum_of():
    low, high = extract_years_of_experience("Minimum of 4 years experience required.")
    assert low == 4.0
    assert high is None


def test_extract_years_of_experience_no_experience_required():
    low, high = extract_years_of_experience("No prior experience is required - we will train you.")
    assert low == 0.0
    assert high == 0.0


def test_extract_years_of_experience_absent():
    low, high = extract_years_of_experience("We are looking for a great teammate.")
    assert low is None
    assert high is None


def test_extract_requirements_education_and_employment_type():
    job = _job(
        description="Must have a Bachelor's degree in Computer Science. This is a full-time internship position."
    )
    result = extract_requirements(job)
    assert result.education_requirement == "Bachelor's degree"
    # "internship" is checked before "full-time" in _EMPLOYMENT_TYPE_PATTERNS.
    assert result.employment_type == EmploymentType.internship


def test_extract_requirements_salary_range_dollar():
    job = _job(description="Compensation: $60,000 - $80,000 per year.")
    result = extract_requirements(job)
    assert result.salary_min == 60000
    assert result.salary_max == 80000
    assert result.salary_currency == "USD"


def test_extract_requirements_salary_range_pkr():
    job = _job(description="Salary: PKR 80000 - 120000 per month.")
    result = extract_requirements(job)
    assert result.salary_min == 80000
    assert result.salary_max == 120000
    assert result.salary_currency == "PKR"


def test_extract_requirements_sponsorship_note():
    job = _job(description="Visa sponsorship is not available for this role.")
    result = extract_requirements(job)
    assert result.sponsorship_note == "No visa sponsorship"


def test_extract_requirements_deadline_text():
    job = _job(description="Apply by January 15, 2027 to be considered.")
    result = extract_requirements(job)
    assert result.application_deadline_text == "January 15, 2027"


def test_extract_requirements_all_unknown_when_nothing_matches():
    job = _job(description="Join our great team and build cool things.")
    result = extract_requirements(job)
    assert result.years_experience_min is None
    assert result.years_experience_max is None
    assert result.years_experience_text is None
    assert result.education_requirement is None
    assert result.employment_type is None
    assert result.salary_min is None
    assert result.sponsorship_note is None
    assert result.application_deadline_text is None


# --- Part A: raw matched text + fresher/fresh-graduate synonyms ----------


def test_extract_years_of_experience_detailed_preserves_matched_text():
    low, high, text = extract_years_of_experience_detailed("Requires 3-5 years of experience in backend development.")
    assert (low, high) == (3.0, 5.0)
    assert text == "3-5 years"


def test_extract_years_of_experience_detailed_no_experience_text():
    low, high, text = extract_years_of_experience_detailed("No prior experience is required - we will train you.")
    assert (low, high) == (0.0, 0.0)
    assert text == "No prior experience is required"


def test_extract_years_of_experience_recognizes_fresher_synonym():
    low, high, _text = extract_years_of_experience_detailed("Freshers are encouraged to apply.")
    assert (low, high) == (0.0, 0.0)


def test_extract_years_of_experience_recognizes_fresh_graduate_welcome():
    low, high, _text = extract_years_of_experience_detailed("Fresh graduates welcome to apply.")
    assert (low, high) == (0.0, 0.0)


def test_extract_years_of_experience_takes_the_maximum_of_several_requirements():
    # A posting listing several distinct requirements expects all of
    # them satisfied, so its real bar is the hardest one, not whichever
    # phrase happens to match first.
    text = "Minimum 5 years of experience building software. Minimum 1 year of experience in security."
    low, _high, _text = extract_years_of_experience_detailed(text)
    assert low == 5.0


def test_extract_requirements_preserves_years_experience_text():
    job = _job(description="Minimum of 4 years experience required.")
    result = extract_requirements(job)
    assert result.years_experience_min == 4.0
    assert result.years_experience_text is not None
    assert "4" in result.years_experience_text
