"""Experience-requirement bucket classification for discovery filtering.

This exists because title-keyword seniority matching alone has a real,
confirmed false negative: a live review fetched every posting from
every configured source and found real examples like Ramp's "Software
Engineer, Android" - a plain title with no junior/senior keyword at
all - whose description states only "Minimum 1 year of experience in
mobile development". Rejecting that posting for "no_level_match" is
exactly the mistake this project was told to stop making ("do not
automatically reject a position requiring 1-2 years").

The actual years-of-experience extraction lives in
app.matching.extraction (extract_years_of_experience_detailed), which
this module wraps rather than duplicates - that module is also used by
app.matching.scoring and app.matching.requirements_service, so keeping
one extractor means a job's reported "required experience" is always
the same number everywhere it's shown, not three slightly different
numbers depending which code path computed it.

This module only extracts a number - it never scans the description
for words like "junior" or "entry-level" as a signal, because a
description can legitimately mention junior-level *technologies*
("mentoring junior engineers", "this is not a junior role") without
the position itself being junior. Years-of-experience phrasing is a
much more reliable, literal signal than a loose keyword, and is only
ever used as *supporting* evidence when the title itself gives no
seniority signal either way - see discovery.filters.classify_seniority,
which checks the title first and never lets this module override an
explicit "Senior"/"Staff"/etc. title.

Buckets, per the project's own required breakdown:
  no_experience, 0-1, 1-2, 2-3, 3+, unknown
"no_experience" and "unknown" are deliberately distinct: the first
means the posting said so explicitly ("no experience required" /
"fresher"); the second means nothing decodable was found at all - a
real possibility (plenty of real descriptions never state a number),
and NOT treated as equivalent to "no_experience" or silently assumed
to be either acceptable or senior.
"""

from app.matching.extraction import extract_years_of_experience_detailed

NO_EXPERIENCE = "no_experience"
RANGE_0_1 = "0-1"
RANGE_1_2 = "1-2"
RANGE_2_3 = "2-3"
RANGE_3_PLUS = "3+"
UNKNOWN = "unknown"

EXPERIENCE_BUCKETS = [NO_EXPERIENCE, RANGE_0_1, RANGE_1_2, RANGE_2_3, RANGE_3_PLUS, UNKNOWN]

# A bucket this project treats as achievable for a fresh graduate -
# used by discovery.filters.classify_seniority to decide acceptance
# when the title itself is ambiguous. 2-3 and 3+ are deliberately NOT
# included: the project's own instruction calls out "1-2 years" by
# name as something that must not be auto-rejected, not "2-3" or more.
ACCEPTABLE_EXPERIENCE_BUCKETS = {NO_EXPERIENCE, RANGE_0_1, RANGE_1_2}


def extract_min_experience_years(description: str | None) -> float | None:
    """The highest explicitly-stated minimum-years requirement found in
    `description`, or None if nothing decodable was found. See
    app.matching.extraction.extract_years_of_experience_detailed for
    the extraction rules (why the maximum of several stated minimums
    wins, and when an explicit "no experience" phrase applies)."""
    min_years, _max_years, _text = extract_years_of_experience_detailed(description or "")
    return min_years


def classify_experience_bucket(min_years: float | None) -> str:
    if min_years is None:
        return UNKNOWN
    if min_years <= 0:
        return NO_EXPERIENCE
    if min_years <= 1:
        return RANGE_0_1
    if min_years <= 2:
        return RANGE_1_2
    if min_years <= 3:
        return RANGE_2_3
    return RANGE_3_PLUS
