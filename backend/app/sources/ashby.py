import re
from datetime import datetime

import httpx

from app.discovery.eligibility import RemoteEligibility, eligibility_from_free_text
from app.sources.base import BaseJobSourceAdapter, RawJobPosting

ASHBY_API_BASE = "https://api.ashbyhq.com/posting-api/job-board"

_HTML_TAG_RE = re.compile(r"<[^>]+>")


class AshbyAdapter(BaseJobSourceAdapter):
    """Adapter for Ashby's public job board posting API.

    A documented, unauthenticated GET endpoint
    (https://developers.ashbyhq.com/docs/public-job-posting-api) that
    Ashby explicitly describes as being for "building custom careers
    pages and partner job feeds" - i.e. third-party aggregation is an
    intended use, not something being worked around. Verified live
    (via curl) against several real company boards before being added.
    """

    provider = "ashby"

    def _url(self) -> str:
        return f"{ASHBY_API_BASE}/{self.identifier}?includeCompensation=false"

    async def fetch(self, client: httpx.AsyncClient) -> list[RawJobPosting]:
        response = await client.get(self._url(), timeout=25)
        response.raise_for_status()
        payload = response.json()

        if not isinstance(payload, dict) or "jobs" not in payload:
            raise ValueError(f"Unexpected Ashby response shape: {payload!r}")

        postings: list[RawJobPosting] = []
        for item in payload.get("jobs", []):
            job_id = item.get("id")
            title = (item.get("title") or "").strip()
            if not job_id or not title:
                continue

            location = item.get("location")
            description_html = item.get("descriptionHtml")
            description = (
                " ".join(_HTML_TAG_RE.sub(" ", description_html).split()) if description_html else None
            )

            postings.append(
                RawJobPosting(
                    external_id=str(job_id),
                    title=title,
                    company=self.company_name,
                    location=location,
                    description=description,
                    url=item.get("jobUrl") or "",
                    # Ashby gives publishedAt but no reliable created-date
                    # alternative; left unparsed rather than guessed if
                    # the field is ever absent.
                    posted_at=_parse_iso_datetime(item.get("publishedAt")),
                    eligibility=_eligibility(item, location),
                )
            )
        return postings


def _eligibility(item: dict, location: str | None) -> RemoteEligibility:
    # Ashby's own isRemote flag is a confident provider-supplied
    # signal - trusted over the free-text heuristic when present and
    # true, but a job can be isRemote=True while still being
    # region-restricted (e.g. "Remote - US only"), so the free-text
    # check still runs and can override worldwide down to restricted.
    text_based = eligibility_from_free_text(location)
    if item.get("isRemote") and text_based == RemoteEligibility.unknown:
        return RemoteEligibility.worldwide
    return text_based


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
