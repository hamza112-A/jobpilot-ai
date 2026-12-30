from datetime import datetime

import httpx

from app.discovery.eligibility import eligibility_from_jobicy_geo
from app.sources.base import BaseJobSourceAdapter, RawJobPosting

# Jobicy's own response tells integrators to migrate off the legacy
# /api/v2/remote-jobs endpoint onto this one; using the old one would
# go against their own current guidance.
JOBICY_API_URL = "https://jobicy.com/api/jobs"

# See himalayas.py's DEFAULT_MAX_PAGES comment for why this was raised
# from 3 to 5: posting age is no longer a save-time filter, so a page
# further back is no longer fetched for nothing.
DEFAULT_MAX_PAGES = 5
DEFAULT_PAGE_SIZE = 100


class JobicyAdapter(BaseJobSourceAdapter):
    """Adapter for Jobicy's public remote-jobs API.

    A documented, unauthenticated, cursor-paginated JSON feed. Jobicy's
    own response includes a `friendlyNotice` field asking integrators
    to (1) credit Jobicy with a direct link to the source and (2) make
    sure application buttons go to "the original job URL provided in
    this feed" - both honored here by using the item's own `url` as
    the job's URL and by this adapter's JobSource being displayed to
    the user as "Jobicy" (see app.sources.config). See
    https://jobi.cy/apidocs.

    One global multi-company feed, like Himalayas: `identifier` is
    unused, and `company` comes from each item.
    """

    provider = "jobicy"

    def __init__(
        self,
        identifier: str,
        company_name: str,
        max_pages: int = DEFAULT_MAX_PAGES,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> None:
        super().__init__(identifier, company_name)
        self.max_pages = max_pages
        self.page_size = page_size

    async def fetch(self, client: httpx.AsyncClient) -> list[RawJobPosting]:
        postings: list[RawJobPosting] = []
        cursor: str | None = None

        for _ in range(self.max_pages):
            url = f"{JOBICY_API_URL}?count={self.page_size}"
            if cursor:
                url += f"&cursor={cursor}"

            response = await client.get(url, timeout=25)
            response.raise_for_status()
            payload = response.json()

            if not isinstance(payload, dict) or "jobs" not in payload:
                raise ValueError(f"Unexpected Jobicy response shape: {payload!r}")

            for item in payload.get("jobs", []):
                job_id = item.get("id")
                title = (item.get("jobTitle") or "").strip()
                if not job_id or not title:
                    continue

                job_geo = item.get("jobGeo")
                postings.append(
                    RawJobPosting(
                        external_id=str(job_id),
                        title=title,
                        company=item.get("companyName") or self.company_name,
                        location=job_geo,
                        description=item.get("jobDescription") or item.get("jobExcerpt"),
                        url=item.get("url") or "",
                        posted_at=_parse_iso_datetime(item.get("pubDate")),
                        eligibility=eligibility_from_jobicy_geo(job_geo),
                    )
                )

            if not payload.get("hasMore"):
                break
            cursor = payload.get("nextCursor")
            if not cursor:
                break

        return postings


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None
