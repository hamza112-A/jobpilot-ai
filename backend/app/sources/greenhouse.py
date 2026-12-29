from datetime import datetime

import httpx

from app.discovery.eligibility import eligibility_from_free_text
from app.sources.base import BaseJobSourceAdapter, RawJobPosting

GREENHOUSE_API_BASE = "https://boards-api.greenhouse.io/v1/boards"


class GreenhouseAdapter(BaseJobSourceAdapter):
    """Adapter for Greenhouse's public job board API.

    This is a read-only, unauthenticated JSON API that Greenhouse
    publishes specifically so third parties (career sites, aggregators)
    can display a company's open roles - it is not an HTML page being
    scraped, and no login or anti-bot measure is bypassed.
    See https://developers.greenhouse.io/job-board.html.
    """

    provider = "greenhouse"

    def _url(self) -> str:
        return f"{GREENHOUSE_API_BASE}/{self.identifier}/jobs?content=true"

    async def fetch(self, client: httpx.AsyncClient) -> list[RawJobPosting]:
        response = await client.get(self._url(), timeout=25)
        response.raise_for_status()
        payload = response.json()

        if not isinstance(payload, dict) or "jobs" not in payload:
            raise ValueError(f"Unexpected Greenhouse response shape: {payload!r}")

        postings: list[RawJobPosting] = []
        for item in payload.get("jobs", []):
            job_id = item.get("id")
            title = (item.get("title") or "").strip()
            if not job_id or not title:
                continue

            location = (item.get("location") or {}).get("name")
            postings.append(
                RawJobPosting(
                    external_id=str(job_id),
                    title=title,
                    company=self.company_name,
                    location=location,
                    description=item.get("content"),
                    url=item.get("absolute_url") or "",
                    # first_published is the original posting date; Greenhouse
                    # separately tracks updated_at, which drifts on every edit
                    # and so is never used as a stand-in for posted_at.
                    posted_at=_parse_iso_datetime(item.get("first_published")),
                    # Greenhouse only gives a single free-text location
                    # string, so eligibility is a best-effort heuristic,
                    # not a confident provider-supplied signal.
                    eligibility=eligibility_from_free_text(location),
                )
            )
        return postings


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None
