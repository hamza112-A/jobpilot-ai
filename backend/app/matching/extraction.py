"""Best-effort structured requirement extraction from job text (Phase 7
Part C).

Every job source gives free text, never a structured requirements
block, so every extractor here is a regex-based heuristic over that
text - not a guarantee. Per the project's "never fabricate" rule: when
a pattern isn't found, the corresponding field is None (unknown), and
nothing here ever invents a plausible-sounding value to fill a gap.
These are deliberately conservative (prefer a missed match over a
wrong one) since a wrong extracted requirement is worse than none.
"""

import re
from dataclasses import dataclass

from app.models import EmploymentType, Job

# Years-of-experience extraction (see extract_years_of_experience):
# a single range pattern, plus several "minimum" phrasings that each
# only commit to a floor (the project's own review found real postings
# that state several distinct minimums, e.g. "Minimum 5 years building
# software. Minimum 1 year in security." - all of them must be
# satisfied, so the posting's real bar is the hardest one, not
# whichever phrase happens to match first).
_YEARS_RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|to|\u2013)\s*(\d+(?:\.\d+)?)\+?\s*years?", re.IGNORECASE)

_YEAR_NUMBER = r"(\d+(?:\.\d+)?)"
_MIN_PHRASE_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        rf"minimum(?:\s+of)?\s+{_YEAR_NUMBER}\+?\s*years?",
        rf"at\s+least\s+{_YEAR_NUMBER}\s*years?",
        rf"{_YEAR_NUMBER}\+\s*years?",
        # A negative lookbehind keeps this from re-matching the upper
        # bound of a "1-2 years" range (handled by _YEARS_RANGE_RE
        # above) as if it were a second, separate requirement.
        rf"(?<![-\u2013\d]){_YEAR_NUMBER}\s*years?\s*(?:of\s+)?(?:professional\s+|relevant\s+|hands-on\s+|work(?:ing)?\s+)?experience",
    ]
]

# Checked only when no numeric requirement was found at all - an
# explicit "no experience"/"fresher"/"fresh graduate" phrase never
# overrides a stated number, but is the only signal available for a
# posting that states no number.
_NO_EXPERIENCE_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        r"no (?:prior |previous |professional |formal |work )?experience (?:is )?(?:required|necessary|needed)",
        r"no (?:prior |previous )?experience\s+is\s+necessary",
        r"\bfresher(?:s)?\b",
        r"fresh\s+graduate",
        r"recent\s+graduates?\s+welcome",
    ]
]

_EDUCATION_PATTERNS = [
    (re.compile(r"\bph\.?d\.?\b", re.IGNORECASE), "PhD"),
    (re.compile(r"\bmaster'?s\b", re.IGNORECASE), "Master's degree"),
    (re.compile(r"\bbachelor'?s\b", re.IGNORECASE), "Bachelor's degree"),
    (re.compile(r"\bdegree in\b", re.IGNORECASE), "Degree required (field unspecified)"),
]

_EMPLOYMENT_TYPE_PATTERNS = [
    (re.compile(r"\bintern(ship)?\b", re.IGNORECASE), EmploymentType.internship),
    (re.compile(r"\bpart[\s-]?time\b", re.IGNORECASE), EmploymentType.part_time),
    (re.compile(r"\bcontract(or)?\b", re.IGNORECASE), EmploymentType.contract),
    (re.compile(r"\btemporary\b|\btemp\b", re.IGNORECASE), EmploymentType.temporary),
    (re.compile(r"\bfull[\s-]?time\b", re.IGNORECASE), EmploymentType.full_time),
]

# $X - $Y, $X-$Y, "X - Y USD", "PKR X - Y" patterns. Kept narrow to
# avoid false positives (e.g. years ranges, phone numbers).
_SALARY_RANGE_RE = re.compile(
    r"(?P<currency>\$|USD|PKR|Rs\.?)\s*(?P<min>[\d,]+(?:\.\d+)?)\s*(?:k|K)?\s*(?:-|to|–)\s*"
    r"(?:\$|USD|PKR|Rs\.?)?\s*(?P<max>[\d,]+(?:\.\d+)?)\s*(?P<ksuffix>k|K)?",
)

_SPONSORSHIP_PATTERNS = [
    (re.compile(r"visa sponsorship (?:is )?(?:not|isn'?t) (?:available|offered|provided)", re.IGNORECASE), "No visa sponsorship"),
    (re.compile(r"(?:no|without|does not provide) (?:visa )?sponsorship", re.IGNORECASE), "No visa sponsorship"),
    (re.compile(r"(?:must be|requires?) (?:already )?authorized to work", re.IGNORECASE), "Requires existing work authorization"),
    (re.compile(r"(?:will|can) sponsor (?:a )?visa", re.IGNORECASE), "Visa sponsorship offered"),
]

_DEADLINE_RE = re.compile(
    r"(?:apply by|application deadline|deadline to apply|closing date)[:\s]*"
    r"([A-Za-z]+ \d{1,2},? \d{4}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RequirementExtraction:
    years_experience_min: float | None = None
    years_experience_max: float | None = None
    # The raw phrase the min/max above were parsed from (e.g. "Minimum
    # 5 years of experience"), preserved per this project's "show the
    # posting's own wording rather than just a bare parsed number"
    # convention (see application_deadline_text below).
    years_experience_text: str | None = None
    education_requirement: str | None = None
    employment_type: EmploymentType | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    sponsorship_note: str | None = None
    application_deadline_text: str | None = None


def _job_text(job: Job) -> str:
    return f"{job.title or ''}\n{job.description or ''}"


def extract_years_of_experience_detailed(text: str) -> tuple[float | None, float | None, str | None]:
    """The job's required years of experience, as (min, max, raw matched
    text). Every explicit minimum-type requirement found anywhere in
    `text` (a plain number, a "minimum X years", an "X+ years", or the
    floor of an "X-Y years" range) is a candidate; the one with the
    HIGHEST minimum wins, since a posting listing several distinct
    requirements expects all of them satisfied - its real bar is set by
    the hardest one. An explicit range also keeps its own upper bound as
    `max` (unlike a bare "X+ years" or "minimum X years" phrase, which
    has no stated ceiling and so returns `max=None`). An explicit "no
    experience"/"fresher"/"fresh graduate" phrase is only used when no
    numeric requirement was found at all anywhere in the text."""
    if not text:
        return None, None, None

    candidates: list[tuple[float, float | None, re.Match]] = [
        (float(match.group(1)), float(match.group(2)), match) for match in _YEARS_RANGE_RE.finditer(text)
    ]
    for pattern in _MIN_PHRASE_PATTERNS:
        for match in pattern.finditer(text):
            try:
                candidates.append((float(match.group(1)), None, match))
            except (IndexError, ValueError):
                continue

    if candidates:
        best_min, best_max, best_match = max(candidates, key=lambda candidate: candidate[0])
        return best_min, best_max, best_match.group(0).strip()

    for pattern in _NO_EXPERIENCE_PATTERNS:
        match = pattern.search(text)
        if match:
            return 0.0, 0.0, match.group(0).strip()

    return None, None, None


def extract_years_of_experience(text: str) -> tuple[float | None, float | None]:
    years_min, years_max, _text = extract_years_of_experience_detailed(text)
    return years_min, years_max


def extract_education_requirement(text: str) -> str | None:
    # Checked from most- to least-specific so "PhD or Master's" text
    # reports the highest stated requirement, not whichever matches first.
    for pattern, label in _EDUCATION_PATTERNS:
        if pattern.search(text):
            return label
    return None


def extract_employment_type(text: str) -> EmploymentType | None:
    for pattern, employment_type in _EMPLOYMENT_TYPE_PATTERNS:
        if pattern.search(text):
            return employment_type
    return None


def extract_salary_range(text: str) -> tuple[float | None, float | None, str | None]:
    match = _SALARY_RANGE_RE.search(text)
    if not match:
        return None, None, None
    try:
        low = float(match.group("min").replace(",", ""))
        high = float(match.group("max").replace(",", ""))
    except ValueError:
        return None, None, None
    if match.group("ksuffix"):
        low *= 1000
        high *= 1000
    currency_raw = (match.group("currency") or "").upper().rstrip(".")
    currency = {"$": "USD", "USD": "USD", "RS": "PKR", "PKR": "PKR"}.get(currency_raw)
    return min(low, high), max(low, high), currency


def extract_sponsorship_note(text: str) -> str | None:
    for pattern, note in _SPONSORSHIP_PATTERNS:
        if pattern.search(text):
            return note
    return None


def extract_application_deadline_text(text: str) -> str | None:
    match = _DEADLINE_RE.search(text)
    return match.group(1) if match else None


def extract_requirements(job: Job) -> RequirementExtraction:
    text = _job_text(job)
    years_min, years_max, years_text = extract_years_of_experience_detailed(text)
    salary_min, salary_max, salary_currency = extract_salary_range(text)
    return RequirementExtraction(
        years_experience_min=years_min,
        years_experience_max=years_max,
        years_experience_text=years_text,
        education_requirement=extract_education_requirement(text),
        employment_type=extract_employment_type(text),
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=salary_currency,
        sponsorship_note=extract_sponsorship_note(text),
        application_deadline_text=extract_application_deadline_text(text),
    )
