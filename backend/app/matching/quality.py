"""Job quality warning checks (Phase 7 Part D).

These are *warnings* shown alongside a posting, never fraud
accusations and never a reason to exclude a job from discovery - the
user decides what to do with a flagged posting. Kept to signals that
are both (a) detectable from plain text with reasonable confidence and
(b) genuinely useful for a fresh graduate's safety (e.g. pay-to-apply
scams are a real, well-documented pattern in entry-level job boards).

Deliberately NOT implemented, and left as documented limitations
(see the project's final report) because a keyword heuristic cannot
do them reliably without a real risk of false accusations:
- "Unrealistic salary" (what's unrealistic depends on role/location/
  experience in ways this project has no reliable calibration for).
- "Inconsistent job description" (detecting internal contradictions in
  free text needs real language understanding, not keyword matching).
"""

import re

from app.models import Job

_UNPAID_RE = re.compile(r"\bunpaid\b|\bno (?:stipend|compensation|pay)\b", re.IGNORECASE)
_INTERN_RE = re.compile(r"\bintern(ship)?\b", re.IGNORECASE)

_PAYMENT_REQUEST_RE = re.compile(
    r"(?:pay|processing|registration|training|equipment)\s+fee\b|"
    r"\bpay (?:a )?fee to (?:apply|start)\b|"
    r"\bsend (?:us )?(?:your )?(?:bank|card|payment) details\b",
    re.IGNORECASE,
)

_URL_SHORTENER_RE = re.compile(
    r"https?://(?:bit\.ly|tinyurl\.com|t\.co|goo\.gl|is\.gd|ow\.ly)/", re.IGNORECASE
)


def _job_text(job: Job) -> str:
    return f"{job.title or ''}\n{job.description or ''}"


def compute_quality_warnings(job: Job) -> list[str]:
    warnings: list[str] = []
    text = _job_text(job)

    if _INTERN_RE.search(text) and _UNPAID_RE.search(text):
        warnings.append("This internship's text suggests it may be unpaid.")

    if _PAYMENT_REQUEST_RE.search(text):
        warnings.append(
            "This posting's text mentions a fee to apply or start - legitimate employers never charge "
            "candidates. Treat this as a strong scam signal."
        )

    if not job.company or not job.company.strip():
        warnings.append("No company name could be identified for this posting.")

    if job.url and _URL_SHORTENER_RE.search(job.url):
        warnings.append("The application link uses a URL shortener, which can obscure the real destination.")

    return warnings
