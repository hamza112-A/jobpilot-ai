"""Structured remote-work eligibility classification.

A job being tagged "Remote" does not mean someone in Pakistan can
actually apply - "Remote (US only)" and "Remote (Worldwide)" are both
"Remote" in free text but are opposite outcomes for this user. This
module is the single place that turns per-provider location signals
into one of four outcomes:

- worldwide: open to any location.
- pakistan_eligible: explicitly open to Pakistan (named country, or a
  named Pakistani city).
- region_restricted: explicitly scoped to somewhere that is not
  Pakistan - excluded from discovery (see filters.passes_filters).
- unknown: the signal available isn't enough to tell, one way or the
  other. Never guessed into worldwide or pakistan_eligible - saved and
  flagged for the user to review instead.

Himalayas, Jobicy and We Work Remotely each publish a genuinely
structured signal (an explicit country allow-list, or a named
region/country field) - those are classified from that data directly.
Greenhouse and Lever only expose a single free-text location string,
so they fall back to eligibility_from_free_text(), a deliberately
conservative keyword heuristic.

A second, orthogonal axis - WorkplaceType (remote/onsite/hybrid) - is
classified separately below. RemoteEligibility alone cannot tell a
dashboard viewer "why" a posting was excluded: both "Remote, UK Only"
and "Onsite - London" end up `region_restricted` here, which is the
correct save/exclude decision either way, but conflates two different
real-world situations for reporting. classify_location_category()
combines both axes into the nine categories this project's review
asked to distinguish (worldwide remote / Pakistan-accepting remote /
unknown-eligibility remote / region-restricted remote / onsite in
Pakistan / onsite outside Pakistan / hybrid in Pakistan / hybrid
outside Pakistan / unknown location policy) - purely for diagnostics
and display. It does not change which postings get saved; that is
still decided solely by `is_location_eligible` in discovery.filters.
"""

import re
from enum import Enum


class RemoteEligibility(str, Enum):
    worldwide = "worldwide"
    pakistan_eligible = "pakistan_eligible"
    region_restricted = "region_restricted"
    unknown = "unknown"


class WorkplaceType(str, Enum):
    """Whether a posting is remote, onsite, or hybrid - independent of
    whether it's eligible for a Pakistan-based candidate. See
    classify_workplace_type."""

    remote = "remote"
    onsite = "onsite"
    hybrid = "hybrid"
    unknown = "unknown"


# The nine location categories this project's review asked diagnostics
# to distinguish (see the module docstring). Kept as plain string
# constants, not a second Enum, since they're a derived combination of
# RemoteEligibility x WorkplaceType x "mentions Pakistan", not a new
# independent piece of source data.
LOCATION_CATEGORY_WORLDWIDE_REMOTE = "worldwide_remote"
LOCATION_CATEGORY_REMOTE_PAKISTAN_ACCEPTED = "remote_pakistan_accepted"
LOCATION_CATEGORY_REMOTE_UNKNOWN_ELIGIBILITY = "remote_unknown_eligibility"
LOCATION_CATEGORY_REGION_RESTRICTED_REMOTE = "region_restricted_remote"
LOCATION_CATEGORY_ONSITE_PAKISTAN = "onsite_pakistan"
LOCATION_CATEGORY_ONSITE_OUTSIDE_PAKISTAN = "onsite_outside_pakistan"
LOCATION_CATEGORY_HYBRID_PAKISTAN = "hybrid_pakistan"
LOCATION_CATEGORY_HYBRID_OUTSIDE_PAKISTAN = "hybrid_outside_pakistan"
LOCATION_CATEGORY_UNKNOWN_POLICY = "unknown_location_policy"


# City buckets matching the project's ranking weights (see
# discovery.filters.PRIORITY_WEIGHTS) - kept here because eligibility
# classification and city-bucket detection share the same "which PK
# city, if any, does this mention" logic.
ISLAMABAD_RAWALPINDI_PATTERNS = [r"\bislamabad\b", r"\brawalpindi\b"]
LAHORE_PATTERNS = [r"\blahore\b"]
OTHER_PAKISTAN_CITY_PATTERNS = [
    r"\bkarachi\b",
    r"\bfaisalabad\b",
    r"\bmultan\b",
    r"\bpeshawar\b",
    r"\bquetta\b",
    r"\bsialkot\b",
    r"\bgujranwala\b",
    r"\bhyderabad\b",
    r"\bsukkur\b",
    r"\bbahawalpur\b",
    r"\bsargodha\b",
    r"\babbottabad\b",
    r"\bmardan\b",
    r"\bgujrat\b",
]
PAKISTAN_MENTION_PATTERN = r"\bpakistan\b"

WORLDWIDE_MARKERS = [r"\banywhere\b", r"\bworldwide\b", r"\bglobal\b"]

# Specific non-Pakistan places seen often enough in real adapter data
# to be confidently treated as excluding Pakistan. Broad regions
# (APAC, EMEA, LATAM, Europe, Asia, Africa) are deliberately NOT here:
# Pakistan's inclusion in those varies by employer, so a bare mention
# of one of those falls through to `unknown` rather than a confident
# guess either way.
RESTRICTED_PLACE_PATTERNS = [
    r"\bunited kingdom\b",
    r"\buk\b",
    r"\bunited states\b",
    r"\busa\b",
    r"\bu\.s\.?\b",
    r"\bcanada\b",
    r"\bgermany\b",
    r"\bpoland\b",
    r"\bnetherlands\b",
    r"\bsingapore\b",
    r"\baustralia\b",
    r"\bireland\b",
    r"\bfrance\b",
    r"\bspain\b",
    r"\bmexico\b",
    r"\bbrazil\b",
    r"\bphilippines\b",
    r"\bvietnam\b",
    r"\bjapan\b",
    r"\bchina\b",
    r"\bnigeria\b",
    r"\bkenya\b",
    r"\bindia\b",
    r"\bbangladesh\b",
    r"\bsan francisco\b",
    r"\bnew york\b",
    r"\blondon\b",
    # Added after a later audit (live-fetching every configured source
    # again) found these named as the sole location on real postings
    # that would otherwise fall through to `unknown` instead of the
    # more accurate `region_restricted` - e.g. Jobicy's real "LLM
    # Engineer - Post-Training (Remote - Sweden/Italy/Portugal)"
    # postings, and Egypt (seen on a non-Pakistan Mustakbil posting).
    r"\bsweden\b",
    r"\bitaly\b",
    r"\bportugal\b",
    r"\begypt\b",
]

# Words that name a broad, ambiguous multi-country region rather than
# a specific country. Used by the Jobicy/WWR parsers, which receive
# these as distinct tokens rather than needing a full regex scan.
AMBIGUOUS_REGION_WORDS = {"apac", "emea", "latam", "europe", "asia", "africa"}


def _compile(patterns: list[str]) -> list[re.Pattern]:
    return [re.compile(p, re.IGNORECASE) for p in patterns]


_ISLAMABAD_RAWALPINDI = _compile(ISLAMABAD_RAWALPINDI_PATTERNS)
_LAHORE = _compile(LAHORE_PATTERNS)
_OTHER_PK_CITIES = _compile(OTHER_PAKISTAN_CITY_PATTERNS)
_PAKISTAN_MENTION = re.compile(PAKISTAN_MENTION_PATTERN, re.IGNORECASE)
_WORLDWIDE = _compile(WORLDWIDE_MARKERS)
_RESTRICTED = _compile(RESTRICTED_PLACE_PATTERNS)


def _any_match(patterns: list[re.Pattern], text: str) -> bool:
    return any(p.search(text) for p in patterns)


def mentions_islamabad_rawalpindi(text: str) -> bool:
    return _any_match(_ISLAMABAD_RAWALPINDI, text)


def mentions_lahore(text: str) -> bool:
    return _any_match(_LAHORE, text)


def mentions_other_pakistan_city(text: str) -> bool:
    return _any_match(_OTHER_PK_CITIES, text)


def mentions_pakistan(text: str) -> bool:
    return (
        bool(_PAKISTAN_MENTION.search(text))
        or mentions_islamabad_rawalpindi(text)
        or mentions_lahore(text)
        or mentions_other_pakistan_city(text)
    )


def eligibility_from_country_allowlist(allowed_countries: list[str] | None) -> RemoteEligibility:
    """For a provider that publishes an explicit allow-list of eligible
    countries (e.g. Himalayas' `locationRestrictions`). `None` means
    the provider gave us no signal at all; an empty list means the
    provider explicitly recorded no restriction."""
    if allowed_countries is None:
        return RemoteEligibility.unknown
    if len(allowed_countries) == 0:
        return RemoteEligibility.worldwide
    if any("pakistan" in c.lower() for c in allowed_countries):
        return RemoteEligibility.pakistan_eligible
    return RemoteEligibility.region_restricted


def eligibility_from_free_text(location: str | None) -> RemoteEligibility:
    """Best-effort classification for sources that only give a single
    free-text location string (Greenhouse, Lever).

    A bare, unqualified "Remote" is deliberately classified `unknown`,
    not `worldwide` - a live review of this project's own filtering
    found this exact heuristic ("the word 'remote' alone means
    worldwide, hence Pakistan-eligible") was the one place eligibility
    was being inferred from the word "remote" alone, which the project
    was explicitly told not to do. A company that only writes "Remote"
    with no further qualifier in this field may still restrict to a
    specific country elsewhere in the full listing; "unknown" is saved
    and shown to the user for review (never silently dropped), exactly
    like any other unknown-eligibility posting - it just isn't assumed
    worldwide anymore. A location that *does* name a region explicitly
    (e.g. "Remote, Worldwide") is unaffected by this and still resolves
    via the worldwide-marker check below.
    """
    if not location:
        return RemoteEligibility.unknown

    if mentions_pakistan(location):
        return RemoteEligibility.pakistan_eligible

    if _any_match(_RESTRICTED, location):
        return RemoteEligibility.region_restricted

    if _any_match(_WORLDWIDE, location):
        return RemoteEligibility.worldwide

    return RemoteEligibility.unknown


def eligibility_from_jobicy_geo(job_geo: str | None) -> RemoteEligibility:
    """Jobicy's `jobGeo` is either the literal string "Anywhere", a
    single country/region name, or a comma-separated list of them."""
    if not job_geo:
        return RemoteEligibility.unknown
    if job_geo.strip().lower() == "anywhere":
        return RemoteEligibility.worldwide

    tokens = [t.strip() for t in job_geo.split(",") if t.strip()]
    if not tokens:
        return RemoteEligibility.unknown

    if any("pakistan" in t.lower() for t in tokens):
        return RemoteEligibility.pakistan_eligible

    specific_tokens = [t for t in tokens if t.lower() not in AMBIGUOUS_REGION_WORDS]
    if not specific_tokens:
        # Only broad region words (e.g. a bare "APAC") - Pakistan's
        # membership in that bucket isn't certain enough to decide.
        return RemoteEligibility.unknown

    return RemoteEligibility.region_restricted


def eligibility_from_mustakbil_country(country: str | None) -> RemoteEligibility:
    """Mustakbil.com's Pakistan-scoped RSS feed (see app.sources.mustakbil)
    is requested with an explicit country filter, so `<country>` is
    reliably "Pakistan" for every item it returns - but the field is
    still read defensively (rather than assumed) in case the feed ever
    changes shape or a future caller points this at an unfiltered feed."""
    if not country:
        return RemoteEligibility.unknown
    if "pakistan" in country.lower():
        return RemoteEligibility.pakistan_eligible
    return RemoteEligibility.unknown


def eligibility_from_wwr(region: str | None, country: str | None) -> RemoteEligibility:
    """We Work Remotely's RSS gives a `<region>` summary (e.g. "Anywhere
    in the World", "USA Only") and a more detailed `<country>` list."""
    country_lower = (country or "").lower()
    if "pakistan" in country_lower:
        return RemoteEligibility.pakistan_eligible

    region_lower = (region or "").lower()
    if "anywhere" in region_lower:
        return RemoteEligibility.worldwide
    if not region:
        return RemoteEligibility.unknown

    qualifier = region_lower.replace("only", "").strip()
    if not qualifier:
        return RemoteEligibility.unknown
    if qualifier in AMBIGUOUS_REGION_WORDS:
        return RemoteEligibility.unknown
    return RemoteEligibility.region_restricted


# Providers whose entire feed is, by the board's own nature, remote
# postings only - their `location` text (a country allow-list or
# region summary, not a workplace description) never literally says
# "remote", so workplace type has to come from the provider, not the
# text. Greenhouse/Lever/Ashby/SmartRecruiters are regular company ATS
# boards that mix onsite, hybrid and remote roles, so for those the
# free-text heuristic below is the only signal available.
_REMOTE_ONLY_PROVIDERS = {"himalayas", "jobicy", "weworkremotely"}

_HYBRID_MARKER = re.compile(r"\bhybrid\b", re.IGNORECASE)
_REMOTE_MARKER = re.compile(r"\bremote\b|\banywhere\b", re.IGNORECASE)

# A location whose ENTIRE value (not just a mention within it) is one
# of these, with no city or office at all, cannot be a concrete onsite
# address - the only coherent reading of an employer listing a bare
# continent/region as "the location" is "remote, open anywhere in this
# region". Confirmed by live review: Linear's Ashby board lists some
# roles as exactly "North America" or "Europe" with no city, while
# every one of its sibling Ashby boards (Ramp, OpenAI, Notion) that
# *are* onsite always give a real city ("New York, NY (HQ)", "Tokyo,
# Japan", ...) - so this is a safe, narrow addition, not a blanket
# "any region word means remote" rule (a string merely *containing*
# one of these alongside a city, e.g. "Paris, France (Europe HQ)",
# would NOT match, since the comparison is exact-match on the whole
# trimmed string).
_BROAD_REGION_ONLY_VALUES = {
    "north america",
    "south america",
    "europe",
    "asia",
    "africa",
    "oceania",
    "apac",
    "emea",
    "latam",
    "americas",
}


def classify_workplace_type(location: str | None, provider: str) -> WorkplaceType:
    """Remote vs onsite vs hybrid - independent of Pakistan eligibility.

    `provider` is the adapter's own `.provider` string (e.g.
    "greenhouse", "himalayas") - the caller (discovery.service) always
    has this, since it is iterating sources one at a time, so no
    adapter or RawJobPosting change was needed to thread it through.
    """
    if provider in _REMOTE_ONLY_PROVIDERS:
        return WorkplaceType.remote
    if not location:
        return WorkplaceType.unknown
    if _HYBRID_MARKER.search(location):
        return WorkplaceType.hybrid
    if _REMOTE_MARKER.search(location):
        return WorkplaceType.remote
    if location.strip().lower() in _BROAD_REGION_ONLY_VALUES:
        return WorkplaceType.remote
    # A concrete place (e.g. "San Francisco, CA (HQ)") with none of the
    # above is the common Greenhouse/Lever/Ashby case for an onsite role.
    return WorkplaceType.onsite


def classify_location_category(
    location: str | None, eligibility: RemoteEligibility, provider: str
) -> str:
    """Combines WorkplaceType and RemoteEligibility into the nine
    display categories described in the module docstring. Diagnostics
    and display only - never consulted by discovery.filters when
    deciding what to save; see that module's `is_location_eligible`."""
    workplace = classify_workplace_type(location, provider)
    in_pakistan = mentions_pakistan(location or "")

    if workplace == WorkplaceType.remote:
        if eligibility == RemoteEligibility.worldwide:
            return LOCATION_CATEGORY_WORLDWIDE_REMOTE
        if eligibility == RemoteEligibility.pakistan_eligible:
            return LOCATION_CATEGORY_REMOTE_PAKISTAN_ACCEPTED
        if eligibility == RemoteEligibility.region_restricted:
            return LOCATION_CATEGORY_REGION_RESTRICTED_REMOTE
        return LOCATION_CATEGORY_REMOTE_UNKNOWN_ELIGIBILITY

    if workplace == WorkplaceType.onsite:
        return LOCATION_CATEGORY_ONSITE_PAKISTAN if in_pakistan else LOCATION_CATEGORY_ONSITE_OUTSIDE_PAKISTAN

    if workplace == WorkplaceType.hybrid:
        return LOCATION_CATEGORY_HYBRID_PAKISTAN if in_pakistan else LOCATION_CATEGORY_HYBRID_OUTSIDE_PAKISTAN

    return LOCATION_CATEGORY_UNKNOWN_POLICY
