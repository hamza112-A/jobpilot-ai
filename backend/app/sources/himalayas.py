from datetime import datetime, timezone

import httpx

from app.discovery.eligibility import eligibility_from_country_allowlist
from app.sources.base import BaseJobSourceAdapter, RawJobPosting

HIMALAYAS_API_BASE = "https://himalayas.app/jobs/api"

# This feed has 100k+ total jobs and is ordered newest-first, so
# scanning all of it every run would still be wasteful - bounding the
# page count trades completeness over very old jobs for staying within
# the project's resource budget. The bound was raised from 3 to 5 pages
# (300 -> 500 jobs/run) after a later review found this project's real
# bottleneck was role/seniority/location matching, not staleness -
# posting age is no longer a save-time filter at all (see
# discovery.filters), so a page further back is no longer fetched for
# nothing: anything that passes the other filters is retained and
# shown under the "extended"/"all" freshness tiers. This is the same
# already-reviewed feed, just more of it - not a new, unvetted source.
DEFAULT_MAX_PAGES = 5
DEFAULT_PAGE_SIZE = 100


class HimalayasAdapter(BaseJobSourceAdapter):
    """Adapter for Himalayas' public jobs feed API.

    A documented, unauthenticated, cursor-paginated JSON feed
    explicitly intended for third-party consumption: its own response
    includes a changelog addressed to API consumers, and robots.txt
    explicitly allows /jobs/api/*page=. See https://himalayas.app/jobs/api.

    Unlike Greenhouse/Lever, this is one global multi-company feed, so
    `identifier` is unused (kept only for interface/JobSource-row
    consistency) and each posting's `company` comes from the item
    itself, not from `company_name`.

    Crucially, each job carries a structured `locationRestrictions`
    country allow-list - a real signal, not a guess - which is what
    makes this adapter's eligibility classification more reliable than
    Greenhouse/Lever's free-text heuristic.
    """

    provider = "himalayas"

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
            url = f"{HIMALAYAS_API_BASE}?limit={self.page_size}"
            if cursor:
                url += f"&cursor={cursor}"

            response = await client.get(url, timeout=25)
            response.raise_for_status()
            payload = response.json()

            if not isinstance(payload, dict) or "jobs" not in payload:
                raise ValueError(f"Unexpected Himalayas response shape: {payload!r}")

            for item in payload.get("jobs", []):
                guid = item.get("guid")
                title = (item.get("title") or "").strip()
                if not guid or not title:
                    continue

                restrictions = item.get("locationRestrictions")
                postings.append(
                    RawJobPosting(
                        external_id=guid,
                        title=title,
                        company=item.get("companyName") or self.company_name,
                        location=_location_text(restrictions),
                        description=item.get("description"),
                        url=item.get("applicationLink") or guid,
                        posted_at=_parse_epoch_seconds(item.get("pubDate")),
                        eligibility=eligibility_from_country_allowlist(restrictions),
                    )
                )

            cursor = payload.get("nextCursor")
            if not cursor:
                break

        return postings


def _location_text(restrictions: list[str] | None) -> str | None:
    if restrictions is None:
        return None
    if len(restrictions) == 0:
        return "Worldwide"
    if len(restrictions) > 5:
        return f"{', '.join(restrictions[:5])}, and {len(restrictions) - 5} more"
    return ", ".join(restrictions)


def _parse_epoch_seconds(value: object) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc)
    except (TypeError, ValueError, OSError, OverflowError):
        return None
