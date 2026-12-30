"""Manual job-URL import: fetching and best-effort extraction (Part B.3).

None of the Pakistani job platforms investigated for this project have
a documented, permitted API or feed (see app.sources.config's
docstring) - so this is the realistic, compliant alternative the
project's own instructions asked for: the user pastes in a single job
URL they found themselves, and this module makes one best-effort
attempt to pre-fill the posting's fields for them to review, never to
invent anything the page doesn't actually say.

Two safeguards, both deliberately conservative:
  1. robots.txt is checked before fetching the page itself (see
     _is_allowed_by_robots) - this is a single, on-demand,
     user-initiated fetch of one page the user already chose to open,
     not bulk aggregation, but this project's own "respect robots
     policies" constraint is honored anyway rather than treated as
     not applying here.
  2. Extraction only ever reads two well-known, crawler-facing,
     publisher-authored signals: schema.org JobPosting JSON-LD (many
     job boards embed this specifically so crawlers can index postings
     structurally - see https://schema.org/JobPosting) and Open Graph
     meta tags, tried in that order. If neither is present, or the
     page can't be fetched at all, every field comes back None and the
     caller falls back to manual entry - never a guess.

No HTML-parsing dependency is added; stdlib's html.parser.HTMLParser
is enough for the narrow job this module needs (collecting <script
type="application/ld+json"> bodies and <meta property="og:..."> tags).
"""

import json
import re
import urllib.robotparser as robotparser
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

from app.models import EmploymentType

IMPORT_USER_AGENT = "JobPilotAI-Import/1.0 (+personal use; user-initiated single-URL import)"

_SCHEMA_EMPLOYMENT_TYPE_MAP = {
    "FULL_TIME": EmploymentType.full_time,
    "PART_TIME": EmploymentType.part_time,
    "CONTRACTOR": EmploymentType.contract,
    "TEMPORARY": EmploymentType.temporary,
    "INTERN": EmploymentType.internship,
    "INTERNSHIP": EmploymentType.internship,
}


@dataclass(frozen=True)
class FetchedJobPreview:
    """Everything extracted from one URL, for the user to review before
    saving - see app.imports.service.preview_import. `fetch_succeeded`
    and `blocked_reason` tell the caller/UI whether to fall back to
    fully manual entry; every other field is None when not found,
    never a guess."""

    fetch_succeeded: bool
    blocked_reason: str | None = None
    extraction_method: str | None = None  # "json_ld", "open_graph", or None
    title: str | None = None
    company: str | None = None
    description: str | None = None
    location: str | None = None
    employment_type: EmploymentType | None = None
    posted_at: datetime | None = None
    application_url: str | None = None


class _JobPageParser(HTMLParser):
    """Collects just the two signals this module reads - every other
    tag is ignored."""

    def __init__(self) -> None:
        super().__init__()
        self.json_ld_blocks: list[str] = []
        self.meta_tags: dict[str, str] = {}
        self._in_json_ld = False
        self._json_ld_buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = dict(attrs)
        if tag == "script" and (attrs_dict.get("type") or "").lower() == "application/ld+json":
            self._in_json_ld = True
            self._json_ld_buffer = []
        elif tag == "meta":
            key = attrs_dict.get("property") or attrs_dict.get("name")
            content = attrs_dict.get("content")
            if key and content is not None:
                self.meta_tags[key.lower()] = content

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._json_ld_buffer.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in_json_ld:
            self.json_ld_blocks.append("".join(self._json_ld_buffer))
            self._in_json_ld = False


async def _is_allowed_by_robots(client: httpx.AsyncClient, url: str) -> bool:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        response = await client.get(robots_url, timeout=10)
    except httpx.HTTPError:
        # Unreachable robots.txt - the standard web convention treats
        # its absence as "nothing stated", not as a block.
        return True
    if response.status_code >= 400:
        return True

    parser = robotparser.RobotFileParser()
    parser.parse(response.text.splitlines())
    return parser.can_fetch(IMPORT_USER_AGENT, url)


def _strip_html_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", text).strip()


def _is_job_posting_type(type_value: object) -> bool:
    if isinstance(type_value, str):
        return type_value == "JobPosting"
    if isinstance(type_value, list):
        return "JobPosting" in type_value
    return False


def _find_job_posting(blocks: list[str]) -> dict | None:
    for block in blocks:
        try:
            data = json.loads(block)
        except (json.JSONDecodeError, ValueError):
            continue

        candidates: list[dict] = data if isinstance(data, list) else [data]
        for item in list(candidates):
            if isinstance(item, dict) and isinstance(item.get("@graph"), list):
                candidates.extend(item["@graph"])

        for item in candidates:
            if isinstance(item, dict) and _is_job_posting_type(item.get("@type")):
                return item
    return None


def _company_from_job_posting(data: dict) -> str | None:
    org = data.get("hiringOrganization")
    if isinstance(org, dict):
        name = org.get("name")
        return name.strip() if isinstance(name, str) and name.strip() else None
    return None


def _location_from_job_posting(data: dict) -> str | None:
    job_location = data.get("jobLocation")
    if isinstance(job_location, list):
        job_location = job_location[0] if job_location else None
    if not isinstance(job_location, dict):
        return None

    address = job_location.get("address")
    if isinstance(address, str):
        return address.strip() or None
    if not isinstance(address, dict):
        return None

    parts = [
        address.get("addressLocality"),
        address.get("addressRegion"),
        address.get("addressCountry"),
    ]
    parts = [str(p).strip() for p in parts if p]
    return ", ".join(parts) if parts else None


def _employment_type_from_job_posting(data: dict) -> EmploymentType | None:
    value = data.get("employmentType")
    if isinstance(value, list):
        value = value[0] if value else None
    if not isinstance(value, str):
        return None
    return _SCHEMA_EMPLOYMENT_TYPE_MAP.get(value.strip().upper())


def _posted_at_from_job_posting(data: dict) -> datetime | None:
    value = data.get("datePosted")
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _extract_from_job_posting(data: dict, fallback_url: str) -> FetchedJobPreview:
    title = data.get("title")
    description = data.get("description")
    application_url = data.get("url")
    return FetchedJobPreview(
        fetch_succeeded=True,
        extraction_method="json_ld",
        title=title.strip() if isinstance(title, str) and title.strip() else None,
        company=_company_from_job_posting(data),
        description=_strip_html_tags(description) if isinstance(description, str) else None,
        location=_location_from_job_posting(data),
        employment_type=_employment_type_from_job_posting(data),
        posted_at=_posted_at_from_job_posting(data),
        application_url=application_url.strip() if isinstance(application_url, str) and application_url.strip() else fallback_url,
    )


def _extract_from_open_graph(meta_tags: dict[str, str], fallback_url: str) -> FetchedJobPreview:
    title = meta_tags.get("og:title")
    description = meta_tags.get("og:description")
    if not title and not description:
        return FetchedJobPreview(fetch_succeeded=True, extraction_method=None, application_url=fallback_url)
    return FetchedJobPreview(
        fetch_succeeded=True,
        extraction_method="open_graph",
        title=title.strip() if title and title.strip() else None,
        company=meta_tags.get("og:site_name") or None,
        description=description.strip() if description and description.strip() else None,
        application_url=meta_tags.get("og:url") or fallback_url,
    )


def extract_job_preview(html: str, url: str) -> FetchedJobPreview:
    parser = _JobPageParser()
    try:
        parser.feed(html)
    except Exception:  # noqa: BLE001 - malformed HTML must never crash the preview
        return FetchedJobPreview(fetch_succeeded=True, extraction_method=None, application_url=url)

    job_posting = _find_job_posting(parser.json_ld_blocks)
    if job_posting is not None:
        return _extract_from_job_posting(job_posting, url)
    return _extract_from_open_graph(parser.meta_tags, url)


async def fetch_job_preview(client: httpx.AsyncClient, url: str) -> FetchedJobPreview:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return FetchedJobPreview(fetch_succeeded=False, blocked_reason="invalid_url")

    if not await _is_allowed_by_robots(client, url):
        return FetchedJobPreview(fetch_succeeded=False, blocked_reason="robots_disallowed")

    try:
        response = await client.get(
            url, timeout=20, headers={"User-Agent": IMPORT_USER_AGENT}, follow_redirects=True
        )
    except httpx.HTTPError:
        return FetchedJobPreview(fetch_succeeded=False, blocked_reason="network_error")

    if response.status_code >= 400:
        return FetchedJobPreview(fetch_succeeded=False, blocked_reason="http_error")

    content_type = response.headers.get("content-type", "")
    if "html" not in content_type.lower():
        return FetchedJobPreview(fetch_succeeded=False, blocked_reason="non_html_content")

    return extract_job_preview(response.text, str(response.url))
