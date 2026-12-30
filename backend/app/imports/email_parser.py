"""Job-alert email ingestion: URL extraction only (Part B.4).

Design decision, and why: a job-alert email (Indeed, LinkedIn, Rozee.pk
and others all send these) is HTML or plain text written by the
platform's own email templating, not a page this project controls or
has live samples of to test against - confidently parsing "the job
title is always in the second <td>" for each platform, without a real
inbox to verify that against, would risk silently extracting wrong
data and presenting it as real, which this project's own instruction
explicitly forbids ("do not fabricate... results").

So this module does the one thing it CAN do reliably without that
risk: find every link in the email that points at a real job posting
on a known job board or company ATS, and hand those URLs to this
project's existing, already-tested manual-import pipeline
(app.imports.fetcher.fetch_job_preview) - which fetches the actual
target page and extracts from ITS OWN structured data (or honestly
reports that it couldn't, falling back to manual entry). This is
strictly more reliable than guessing from the email body's own
formatting, and reuses code this project already verified end-to-end
against a real, live posting (see app.routers.imports).

Every email ingestion path in this project (pasted/uploaded content
here, and the optional IMAP poller in app.imports.email_poller) funnels
through this same function, so "extract job title, company, location
and application URL" is satisfied by: extract the URL here, then let
the existing per-URL fetch-and-preview flow do the rest - never
applied automatically (see app.imports.service.save_imported_job,
which always requires an explicit confirm call).
"""

import re

# Known job board / ATS domains, kept in one place since both the
# paste/upload flow and the IMAP poller need the same list. Deliberately
# domain-based (not full URL patterns) - a real job-alert email links to
# the platform's own tracking-redirect URL as often as a direct one, and
# every platform here is one this project already investigated (see
# app.sources.config's docstring) as a legitimate, real job source, not
# an arbitrary link some email happens to contain.
KNOWN_JOB_DOMAINS = [
    "indeed.com",
    "pk.indeed.com",
    "linkedin.com",
    "rozee.pk",
    "mustakbil.com",
    "jobz.pk",
    "brightspyre.com",
    "glassdoor.com",
    "bayt.com",
    "weworkremotely.com",
    "himalayas.app",
    "jobicy.com",
    "boards.greenhouse.io",
    "jobs.lever.co",
    "jobs.ashbyhq.com",
    "jobs.smartrecruiters.com",
    "applytojob.com",
    "jobs.taraki.co",
]

_URL_RE = re.compile(r'href=["\']([^"\']+)["\']|(https?://[^\s<>"\')]+)', re.IGNORECASE)


def extract_job_urls_from_email(content: str) -> list[str]:
    """Returns every URL in `content` (raw email text - HTML or plain)
    whose host matches a known job board/ATS, de-duplicated and in the
    order first seen. `content` is never executed or rendered - this is
    a plain regex scan, the same trust level as this project's existing
    HTML-parsing code in app.imports.fetcher."""
    if not content:
        return []

    seen: dict[str, None] = {}
    for match in _URL_RE.finditer(content):
        url = (match.group(1) or match.group(2) or "").strip()
        if not url or not url.lower().startswith(("http://", "https://")):
            continue
        url = url.split('"')[0].split("'")[0].rstrip(".,;)")
        if _is_known_job_domain(url) and url not in seen:
            seen[url] = None
    return list(seen.keys())


def _is_known_job_domain(url: str) -> bool:
    lowered = url.lower()
    return any(domain in lowered for domain in KNOWN_JOB_DOMAINS)
