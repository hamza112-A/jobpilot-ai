"""Initial discovery-time filters (Phase 2 MVP).

A fetched posting is only saved if it passes every one of these
checks. This is intentionally a blunt, keyword-based heuristic - not
the profile-based scoring described for a later roadmap phase - and
is documented as having real false negatives (e.g. "Software Engineer
I" doesn't contain any of the level keywords below). That's an
accepted MVP limitation, not a bug: a cheap filter that keeps the
database focused on roles relevant to a fresh graduate, applied before
any AI/scoring work exists.

Location is handled in two separate steps, not one:
  1. Eligibility (see app.discovery.eligibility) decides INCLUSION -
     a `region_restricted` posting (explicitly scoped to somewhere
     that isn't Pakistan) is excluded here, the same way a
     non-matching role or an expired posting is.
  2. Priority score (compute_priority_score, below) decides RANKING
     among everything that *does* pass - the location weights given
     for this project (Islamabad/Rawalpindi 30%, Lahore 25%,
     worldwide-remote 35%, other Pakistani cities 10%) are ranking
     weights, not a second filter. Nothing that passes step 1 is ever
     excluded by its priority score.
"""

import re
from datetime import datetime, timedelta, timezone

from app.discovery.eligibility import (
    RemoteEligibility,
    mentions_islamabad_rawalpindi,
    mentions_lahore,
    mentions_other_pakistan_city,
)
from app.sources.base import RawJobPosting

MAX_POSTING_AGE_DAYS = 7

# Ranking weights, not hard limits - see module docstring.
PRIORITY_WEIGHTS = {
    "islamabad_rawalpindi": 0.30,
    "lahore": 0.25,
    "worldwide_remote": 0.35,
    "other_pakistan": 0.10,
    "unscored": 0.0,
}

# Word-boundary regexes, not plain substring checks: an earlier plain
# substring check for "intern" matched inside "International" (e.g. a
# real GitLab posting title), which would have silently let through
# unrelated senior roles. Verified against live Greenhouse/Lever data
# before and after this fix.
_ROLE_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        r"software\s+engineer",
        r"software\s+developer",
        r"full[\s-]?stack",
        r"back[\s-]?end",
        r"front[\s-]?end",
        r"\bai\b",
        r"machine\s+learning",
        r"artificial\s+intelligence",
        r"\bml\s+engineer\b",
    ]
]

_LEVEL_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        r"\bintern(ship)?\b",
        r"new[\s-]?grad(uate)?\b",
        r"\bgraduate\b",
        r"\bjunior\b",
        r"entry[\s-]?level",
        r"\bassociate\b",
        r"early[\s-]?career",
    ]
]


def _any_match(patterns: list[re.Pattern], text: str) -> bool:
    return any(pattern.search(text) for pattern in patterns)


def matches_role(title: str) -> bool:
    return _any_match(_ROLE_PATTERNS, title)


def matches_level(title: str) -> bool:
    return _any_match(_LEVEL_PATTERNS, title)


def matches_recency(posted_at: datetime | None) -> bool:
    """Unknown posting dates are never excluded here - only a *known*
    date older than the window excludes a posting. Per the project's
    constraints, a missing date is never invented or treated as
    "too old" just because it's unknown."""
    if posted_at is None:
        return True
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_POSTING_AGE_DAYS)
    return posted_at >= cutoff


def is_location_eligible(eligibility: RemoteEligibility) -> bool:
    """Everything except a confirmed region restriction passes: a
    worldwide, Pakistan-eligible, or even an unknown-eligibility
    posting is kept (and, for `unknown`, flagged for the user to
    review) - only an explicit, confirmed exclusion is dropped."""
    return eligibility != RemoteEligibility.region_restricted


def compute_priority_score(eligibility: RemoteEligibility, location: str | None) -> float:
    """Ranks (never excludes) a posting that has already passed
    `passes_filters`, using this project's stated location weights."""
    text = location or ""
    if mentions_islamabad_rawalpindi(text):
        return PRIORITY_WEIGHTS["islamabad_rawalpindi"]
    if mentions_lahore(text):
        return PRIORITY_WEIGHTS["lahore"]
    if eligibility == RemoteEligibility.worldwide:
        return PRIORITY_WEIGHTS["worldwide_remote"]
    if mentions_other_pakistan_city(text) or eligibility == RemoteEligibility.pakistan_eligible:
        return PRIORITY_WEIGHTS["other_pakistan"]
    return PRIORITY_WEIGHTS["unscored"]


def passes_filters(raw: RawJobPosting) -> bool:
    return (
        matches_role(raw.title)
        and matches_level(raw.title)
        and is_location_eligible(raw.eligibility)
        and matches_recency(raw.posted_at)
    )
