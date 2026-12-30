"""Discovery-time filters.

A fetched posting is only saved if it passes every one of these
checks - a cheap, explainable heuristic (title keywords, with the
description used only as supporting evidence; see classify_rejection's
docstring), not the profile-based scoring described for a later
roadmap phase.

A review of this project (live-fetching every configured source and
inspecting real titles/descriptions, not assumptions) found two kinds
of false negative worth fixing here, and documented them as such
rather than silently changing behavior:

  - Role matching missed a few explicitly-requested titles that don't
    contain any of the original keywords by themselves (e.g. "Product
    Engineer"), and had no way at all to credit a generic-sounding
    internship title ("Technical Internship") using its description -
    see matches_role.
  - Level matching was pure title-keyword matching, so a plain title
    with no junior/senior keyword at all (e.g. Ramp's real "Software
    Engineer, Android", whose description states only "Minimum 1 year
    of experience in mobile development") was rejected outright even
    though the actual stated requirement is well within range for a
    fresh graduate. classify_seniority now also asks the description,
    but only when the title itself gives no signal either way, and
    never lets a description override an explicit "Senior"/"Staff"/
    "Intermediate"/etc. title - see classify_seniority's docstring.

Location is handled in two separate steps, not one:
  1. Eligibility (see app.discovery.eligibility) decides INCLUSION -
     a `region_restricted` posting (explicitly scoped to somewhere
     that isn't Pakistan) is excluded here, the same way a
     non-matching role or title is.
  2. Priority score (compute_priority_score, below) decides RANKING
     among everything that *does* pass - the location weights given
     for this project (Islamabad/Rawalpindi 30%, Lahore 25%,
     worldwide-remote 35%, other Pakistani cities 10%) are ranking
     weights, not a second filter. Nothing that passes step 1 is ever
     excluded by its priority score.

This same review reconfirmed that this filter combination - not
freshness - is the actual reason real discovery runs saved zero jobs:
across every configured source, role+level keyword matching passed
only a small fraction of fetched postings, and of those, essentially
all were tied to a specific onsite non-Pakistan office. The role and
seniority improvements above make that classification more accurate,
but do not relax it - a posting that is genuinely onsite in another
country is still excluded, on purpose (see classify_location_category
in app.discovery.eligibility for the reporting-only breakdown that
makes this visible instead of a bare "zero jobs").

Posting age is explicitly NOT a save-time filter (a live investigation
across every configured source found this made no practical
difference - role/level/location already rejected every fetched
posting first - while it did mean an older-but-otherwise-relevant
posting could never be shown at all). Age is instead a *display*
concern with three tiers (recent/extended/all - see
passes_freshness_tier and the /jobs `freshness` query param), so older
jobs are retained, not discarded, and the UI's default view still only
shows the same ~7-day window as before.

A later audit (triggered by adding the Mustakbil source and inspecting
its real yield) re-ran this same live-data review and found role
matching, specifically, to be the single largest rejection bucket
across every configured source (roughly 80% of all fetched postings in
one real run). Most of that bucket is correctly-excluded unrelated work
(sales, support, finance, hardware) - see _ROLE_PATTERNS' comments for
the small number of real misses this found and fixed (ML internships,
Computer Vision, Forward Deployed Engineer, software QA/testing, data/
mobile/iOS/Android engineering) - each added narrowly, qualified by an
engineering role word, specifically to avoid repeating the earlier
bare-"ai"/bare-"api" false-positive mistakes this module already
documents. The same audit found "Software Engineer I" - an industry-
standard entry-level tier suffix - was being rejected at the seniority
step because it carries no junior keyword in its title at all; see
_has_roman_numeral_one_suffix.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.discovery.eligibility import (
    RemoteEligibility,
    classify_location_category,
    mentions_islamabad_rawalpindi,
    mentions_lahore,
    mentions_other_pakistan_city,
)
from app.discovery.experience import (
    ACCEPTABLE_EXPERIENCE_BUCKETS,
    classify_experience_bucket,
    extract_min_experience_years,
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
        # A bare "\bai\b" was removed after a live discovery run (via
        # the Mustakbil source) surfaced a real false positive: "Content
        # Writing Intern (AI & Tech)" - a company's own "(AI & Tech)"
        # industry tag in the title, not a role descriptor, matched a
        # content-writing internship as a software/AI role. "AI" alone
        # is too ambiguous as a title fragment (it also appears in
        # marketing titles like "AI Startup", "AI Division") - it's only
        # unambiguous when it directly modifies an actual engineering
        # role word, which these replacement patterns require.
        r"\bai\s+(engineer|developer|researcher|scientist|specialist)\b",
        r"\bapplied\s+ai\b",
        r"machine\s+learning",
        r"artificial\s+intelligence",
        # Broadened from the original "\bml\s+engineer\b" only - a live
        # audit (fetching every configured source and classifying every
        # real posting, not assumptions) found a genuine internship
        # title, "ML Intern", that the old engineer-only pattern missed
        # entirely (role_matched=False), even though "ML" is just as
        # unambiguous here as "AI" is above.
        r"\bml\s+(engineer|intern|developer|researcher|scientist)\b",
        # "Computer Vision Engineer" (a real Mustakbil posting,
        # "Padel Computer Vision Engineer") is an AI/software discipline
        # just like machine learning - qualified by an engineering role
        # word for the same reason the AI/ML patterns above are, so a
        # bare "computer vision" mention elsewhere (e.g. a hardware
        # product description) is never enough on its own.
        r"computer\s+vision\s+(engineer|developer|researcher|scientist)\b",
        # Generic "developer"/"programmer" titles that don't happen to
        # include the word "software" (e.g. "Junior Developer",
        # "Graduate Developer", "Python Developer", "API Developer") -
        # confirmed not to collide with unrelated words like
        # "development" ("developer" and "development" diverge after
        # "develop", so \bdeveloper\b never matches inside it).
        r"\bdeveloper\b",
        r"\bprogrammer\b",
        # Explicitly requested and confirmed, by live review, not to
        # collide with any unrelated title among the project's
        # configured sources - "Product Engineer" is a real, recurring
        # title at the software companies this project tracks (e.g.
        # Linear). Accepted risk: a non-software company could use
        # "Product Engineer" for a hardware/manufacturing role: this
        # project's current sources are all software companies, so
        # that risk is judged worth taking for an explicitly requested
        # title rather than leaving it unmatched.
        r"\bproduct\s+engineer\b",
        # "Forward Deployed Engineer" is a real, recurring software
        # engineering title at multiple configured sources (OpenAI,
        # Coinbase, Notion, and a Mustakbil Lahore posting) - these
        # engineers write integration/implementation code for clients;
        # it was being rejected outright (no_role_match) purely because
        # it doesn't contain any of "engineer"'s usual qualifiers.
        r"forward\s+deployed\s+engineer",
        # Software testing/QA is a standard, fresh-grad-friendly entry
        # point into a software engineering career (a real Mustakbil
        # posting, "QA/ Software Tester", and a real GitLab posting,
        # "Quality Assurance Engineer", were both rejected). Deliberately
        # NOT a bare "quality assurance" or "qa" alone - live audit data
        # also contained non-software QA roles ("Medical QA Specialist",
        # "Quality Assurance Manager" at an energy-deregulation company)
        # that must stay excluded, so this requires the phrase to name
        # software/engineering testing specifically.
        r"software\s+test(er|ing)\b",
        r"\bqa\s+(engineer|automation)\b",
        r"quality\s+assurance\s+engineer\b",
        r"\bsdet\b",
        # Mobile and data engineering are software engineering
        # disciplines in their own right (real postings: Coinbase's
        # "Senior Mobile Engineer", "Staff Data Engineer"; Himalayas'
        # "Senior AI Agent Engineer" category also had a plain "Data
        # Engineer") - distinct titles from, but as legitimate as,
        # "Backend Engineer" above.
        r"\bdata\s+engineer\b",
        r"\bmobile\s+engineer\b",
        r"\bios\s+engineer\b",
        r"\bandroid\s+engineer\b",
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
        # Synonyms seen on real postings that are just as
        # fresh-grad-relevant as the terms above but weren't
        # previously recognized - the project's instruction is "do not
        # discard a listing merely because its title uses an
        # unfamiliar but relevant junior-level designation".
        r"\btrainee\b",
        r"\bapprentice(ship)?\b",
        r"co[\s-]?op\b",
        r"early[\s-]?talent",
        r"\bcampus\s+hire\b",
    ]
]

# A title ending in a bare, standalone "I" (e.g. "Software Engineer I",
# "Data Analyst I") is an industry-standard entry-level tier designation,
# distinct from "II"/"III"/"IV" which are explicitly NOT entry-level.
# Case-sensitive and checked separately from _LEVEL_PATTERNS (which is
# case-insensitive): lowercasing would make this match the pronoun "i"
# at the end of any ordinary lowercased title, which no real posting
# title would end on. Requires a word boundary immediately before the
# "I" so it can never match the tail end of a word like "API" or
# "Wifi" (no boundary between two adjacent word characters) - only a
# genuinely separate, space-preceded "I" token.
_ROMAN_NUMERAL_I_SUFFIX_RE = re.compile(r"\bI$")


def _has_roman_numeral_one_suffix(title: str) -> bool:
    return bool(_ROMAN_NUMERAL_I_SUFFIX_RE.search(title.strip()))

# A title containing one of these is excluded regardless of anything
# the description says - an employer's own explicit seniority label is
# more reliable than free-text boilerplate, and this is the guard the
# project asked for: never classify a senior role as junior merely
# because its description happens to mention junior technologies.
# "Intermediate" and "mid-level" are included even though they're not
# literally "senior" - a live review found GitLab repeatedly posting
# "Intermediate Backend Engineer", which is explicitly NOT an
# entry-level role and must stay excluded the same way "Senior" does.
_EXPERIENCED_TITLE_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        r"\bsenior\b",
        r"\bsr\.?\b",
        r"\bstaff\b",
        r"\bprincipal\b",
        r"\blead\b",
        r"\bdirector\b",
        r"\bhead\s+of\b",
        r"\bvp\b",
        r"\bvice\s+president\b",
        r"\barchitect\b",
        r"\bmanager\b",
        r"\bintermediate\b",
        r"mid[\s-]?level",
    ]
]

# A narrow allowlist of generic internship-style titles that, on their
# own, say nothing about which field the internship is in (unlike
# "Software Engineering Intern", which already matches _ROLE_PATTERNS
# directly). These are the only titles for which a description is
# consulted as role-matching *supporting evidence* - title matching
# stays the primary signal for everything else, so an unrelated
# posting (e.g. "Technical Sales Representative", which isn't an
# internship title at all) is never pulled in just because its
# description happens to mention a technology.
_GENERIC_ROLE_TITLE_MARKERS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        r"\btechnical\s+intern",
        r"\bengineering\s+intern",
        r"\btech\s+intern",
        r"\bpaid\s+internship\b",
        r"\binternship\s+program\b",
    ]
]

# Supporting-evidence signal for the generic titles above: a
# description is only treated as confirming a software-engineering
# internship if it actually names software-engineering work, not just
# any mention of "technical".
#
# A bare "api(s)" was removed after a live discovery run (via the
# newly-added Mustakbil source) surfaced a real false positive: a
# pharmaceutical company's "Internee (Admin & Accounts)" internship,
# whose description reads "sourcing APIs, excipients, natural
# extracts..." - APIs there means Active Pharmaceutical Ingredients,
# not Application Programming Interfaces. This is exactly the
# ambiguous-acronym version of "do not classify a sales position as
# software engineering simply because it mentions Python" - "api"
# alone is too ambiguous across industries (pharma, finance) to use as
# a standalone signal; it's only unambiguous alongside a software-
# specific qualifier, which the replacement patterns below require.
_DESCRIPTION_ROLE_SIGNALS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        r"\bsoftware\b",
        r"\bprogramming\b",
        r"\bcod(e|ing)\b",
        r"\bpython\b",
        r"\bjavascript\b",
        r"\btypescript\b",
        r"\breact\b",
        r"\bnode\.?js\b",
        r"\b(rest|restful|graphql|web)\s+api",
        r"\bapi\s+(integration|endpoint|development)",
        r"\balgorithm",
        r"\bdata\s+structures?\b",
        r"\bback[\s-]?end\b",
        r"\bfront[\s-]?end\b",
        r"\bgit(hub)?\b",
        r"\bsql\s+(database|query|queries)\b",
    ]
]


def _any_match(patterns: list[re.Pattern], text: str) -> bool:
    return any(pattern.search(text) for pattern in patterns)


def matches_role(title: str, description: str | None = None) -> bool:
    """Title is the primary signal; description is only ever
    *supporting* evidence, and only for a narrow allowlist of
    generic-sounding internship titles - see
    _GENERIC_ROLE_TITLE_MARKERS. A title outside that allowlist (e.g.
    "Technical Sales Representative", "Account Executive") is never
    reclassified as a software role no matter what its description
    says, which is the explicit guard this project asked for ("do not
    classify a sales position as software engineering simply because
    it mentions Python")."""
    if _any_match(_ROLE_PATTERNS, title):
        return True
    if description and _any_match(_GENERIC_ROLE_TITLE_MARKERS, title):
        return _any_match(_DESCRIPTION_ROLE_SIGNALS, description)
    return False


def matches_level(title: str) -> bool:
    return _any_match(_LEVEL_PATTERNS, title) or _has_roman_numeral_one_suffix(title)


def classify_seniority(title: str, description: str | None) -> tuple[bool, str]:
    """Returns (accepted, bucket).

    Order of precedence, deliberate and in this exact order:
      1. An explicit senior/mid-level title marker always rejects,
         regardless of the description - an employer's own label beats
         free-text boilerplate (bucket: "senior_title").
      2. An explicit junior/entry-level/internship title marker (the
         existing matches_level keyword list) always accepts - the
         same kind of explicit, reliable signal as (1) (bucket:
         "junior_title").
      3. Otherwise the title gives no signal either way, so the
         description's own explicit years-of-experience requirement
         (if any) decides it - this is the fix for "do not
         automatically reject a position requiring 1-2 years". No
         decodable requirement at all -> bucket "unknown" -> rejected,
         the same conservative behavior as before this change (a
         genuine "don't know" is still not treated as a pass).
    """
    if _any_match(_EXPERIENCED_TITLE_PATTERNS, title):
        return False, "senior_title"
    if matches_level(title):
        return True, "junior_title"
    min_years = extract_min_experience_years(description)
    bucket = classify_experience_bucket(min_years)
    return bucket in ACCEPTABLE_EXPERIENCE_BUCKETS, bucket


def matches_recency(posted_at: datetime | None) -> bool:
    """Unknown posting dates are never excluded here - only a *known*
    date older than the window excludes a posting. Per the project's
    constraints, a missing date is never invented or treated as
    "too old" just because it's unknown."""
    if posted_at is None:
        return True
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_POSTING_AGE_DAYS)
    return posted_at >= cutoff


# Freshness tiers (display-time, not save-time - see classify_rejection's
# docstring for why recency was moved out of the hard save filter).
# "recent" reuses MAX_POSTING_AGE_DAYS so there's exactly one definition
# of "recent" shared by the save-time comment above and the API layer.
FRESHNESS_TIER_MAX_DAYS: dict[str, int | None] = {
    "recent": MAX_POSTING_AGE_DAYS,
    "extended": 30,
    "all": None,
}


def passes_freshness_tier(posted_at: datetime | None, tier: str) -> bool:
    """Whether a already-saved job belongs in the given display tier.

    Same "unknown is never excluded" rule as matches_recency - a job
    with no known posted_at shows up in every tier, since there is no
    fabricated age to judge it by, not even in "recent"."""
    max_days = FRESHNESS_TIER_MAX_DAYS.get(tier, FRESHNESS_TIER_MAX_DAYS["recent"])
    if max_days is None or posted_at is None:
        return True
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_days)
    return posted_at >= cutoff


def posting_age_days(posted_at: datetime | None) -> int | None:
    """None when the posting date itself is unknown - never guessed
    from discovered_at or any other proxy."""
    if posted_at is None:
        return None
    return (datetime.now(timezone.utc) - posted_at).days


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


def _rejection_reason(role_matched: bool, seniority_accepted: bool, eligibility: RemoteEligibility) -> str | None:
    if not role_matched:
        return "no_role_match"
    if not seniority_accepted:
        return "no_level_match"
    if not is_location_eligible(eligibility):
        return "region_restricted"
    return None


def classify_rejection(raw: RawJobPosting) -> str | None:
    """None if `raw` would be saved; otherwise the one reason it would
    be rejected, checked in this order: role, then seniority, then
    location.

    Recency is deliberately NOT one of these reasons (an explicit,
    reported behavior change - a live investigation found literally
    none of several thousand real postings across every configured
    source were ever being rejected for staleness, since role/level/
    location already rejected everything first): a posting
    that passes role+level+location is always saved now, however old,
    and freshness becomes a *display* tier instead (see
    passes_freshness_tier) - so "All: older discovered jobs retained for
    reference" (an explicit requirement) is actually possible."""
    role_matched = matches_role(raw.title, raw.description)
    seniority_accepted, _bucket = classify_seniority(raw.title, raw.description)
    return _rejection_reason(role_matched, seniority_accepted, raw.eligibility)


def passes_filters(raw: RawJobPosting) -> bool:
    return classify_rejection(raw) is None


@dataclass(frozen=True)
class ClassificationResult:
    """The full, independent breakdown for one posting across all three
    dimensions - used for diagnostics/reporting (discovery.service
    aggregates these per source; see Part 6 of the project's review).
    `rejection_reason` is the same single value classify_rejection
    would give (role checked first, then seniority, then location),
    kept alongside the independently-computed per-dimension detail so
    a source's dashboard can show e.g. "how many postings failed
    seniority" even among postings that *also* failed on role."""

    role_matched: bool
    seniority_accepted: bool
    seniority_bucket: str
    location_category: str
    rejection_reason: str | None


def classify_posting(raw: RawJobPosting, provider: str) -> ClassificationResult:
    role_matched = matches_role(raw.title, raw.description)
    seniority_accepted, seniority_bucket = classify_seniority(raw.title, raw.description)
    location_category = classify_location_category(raw.location, raw.eligibility, provider)
    rejection_reason = _rejection_reason(role_matched, seniority_accepted, raw.eligibility)
    return ClassificationResult(
        role_matched=role_matched,
        seniority_accepted=seniority_accepted,
        seniority_bucket=seniority_bucket,
        location_category=location_category,
        rejection_reason=rejection_reason,
    )
