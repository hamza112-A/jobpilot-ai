from app.discovery.experience import (
    NO_EXPERIENCE,
    RANGE_0_1,
    RANGE_1_2,
    RANGE_2_3,
    RANGE_3_PLUS,
    UNKNOWN,
    classify_experience_bucket,
    extract_min_experience_years,
)


def test_extract_none_when_no_description():
    assert extract_min_experience_years(None) is None
    assert extract_min_experience_years("") is None


def test_extract_none_when_nothing_decodable():
    # Real example: a GitLab posting's full ~9000-character description
    # that never states a number of years at all - confirmed by live
    # review, not assumed. Must stay "unknown", not get silently
    # treated as zero or as senior.
    assert extract_min_experience_years("We build great developer tools and value collaboration.") is None


def test_extract_explicit_no_experience_phrases():
    assert extract_min_experience_years("No prior experience required.") == 0.0
    assert extract_min_experience_years("Fresh graduates welcome to apply.") == 0.0
    assert extract_min_experience_years("Freshers are encouraged to apply.") == 0.0


def test_extract_minimum_one_year_real_example():
    # The real Ramp "Software Engineer, Android" posting text (role
    # title has no junior/senior keyword at all).
    text = "What You Need Minimum 1 year of experience in mobile development Proficiency in Kotlin"
    assert extract_min_experience_years(text) == 1.0


def test_extract_at_least_and_plus_phrasing():
    assert extract_min_experience_years("You have at least 2 years of experience.") == 2.0
    assert extract_min_experience_years("5+ years of experience building software.") == 5.0


def test_extract_range_takes_the_lower_bound():
    assert extract_min_experience_years("1-2 years of relevant experience.") == 1.0
    assert extract_min_experience_years("2-3 years of experience.") == 2.0


def test_extract_plain_years_of_experience():
    assert extract_min_experience_years("3 years of professional experience required.") == 3.0


def test_extract_takes_the_maximum_of_several_requirements():
    # Real example (Ramp "Software Engineer, Security, Cloud"): several
    # distinct requirements in one description - the harder one wins,
    # since all of them must be satisfied, not just the easiest.
    text = "Minimum 5 years of experience building software. Minimum 1 year of experience in security."
    assert extract_min_experience_years(text) == 5.0


def test_classify_experience_bucket_boundaries():
    assert classify_experience_bucket(None) == UNKNOWN
    assert classify_experience_bucket(0.0) == NO_EXPERIENCE
    assert classify_experience_bucket(0.5) == RANGE_0_1
    assert classify_experience_bucket(1.0) == RANGE_0_1
    assert classify_experience_bucket(1.5) == RANGE_1_2
    assert classify_experience_bucket(2.0) == RANGE_1_2
    assert classify_experience_bucket(2.5) == RANGE_2_3
    assert classify_experience_bucket(3.0) == RANGE_2_3
    assert classify_experience_bucket(3.5) == RANGE_3_PLUS
    assert classify_experience_bucket(10.0) == RANGE_3_PLUS
