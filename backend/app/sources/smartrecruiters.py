from datetime import datetime

import httpx

from app.discovery.eligibility import RemoteEligibility, eligibility_from_free_text
from app.sources.base import BaseJobSourceAdapter, RawJobPosting

SMARTRECRUITERS_API_BASE = "https://api.smartrecruiters.com/v1/companies"
PAGE_SIZE = 100
MAX_PAGES = 10  # hard ceiling so one company can never turn into an unbounded fetch loop


class SmartRecruitersAdapter(BaseJobSourceAdapter):
    """Adapter for SmartRecruiters' public Posting API.

    Documented at https://developers.smartrecruiters.com/docs/posting-api
    and verified live (via curl, unauthenticated) to return real,
    current postings with no API key. Paginates via limit/offset since
    a company can have more postings than one page holds.

    Known limitation: the list endpoint does not include the full job
    description (only the detail endpoint,
    GET .../postings/{postingId}, does) - fetching that per-posting
    would mean one extra HTTP request per job, which this adapter
    deliberately avoids to keep discovery's resource/request footprint
    low (see SYSTEM_ARCHITECTURE.md's resource budget). Role/level
    filtering only ever looks at the title, so this does not affect
    which postings are kept - only the *richness of the stored
    description* (and therefore AI/skill-matching quality) for jobs
    from this source is reduced; documented here rather than silently
    accepted.
    """

    provider = "smartrecruiters"

    def _url(self, offset: int) -> str:
        return f"{SMARTRECRUITERS_API_BASE}/{self.identifier}/postings?limit={PAGE_SIZE}&offset={offset}"

    async def fetch(self, client: httpx.AsyncClient) -> list[RawJobPosting]:
        postings: list[RawJobPosting] = []
        offset = 0

        for _ in range(MAX_PAGES):
            response = await client.get(self._url(offset), timeout=25)
            response.raise_for_status()
            payload = response.json()

            if not isinstance(payload, dict) or "content" not in payload:
                raise ValueError(f"Unexpected SmartRecruiters response shape: {payload!r}")

            items = payload.get("content", [])
            for item in items:
                posting = _to_raw_posting(item, self.company_name)
                if posting is not None:
                    postings.append(posting)

            offset += len(items)
            total_found = payload.get("totalFound", 0)
            if not items or offset >= total_found:
                break

        return postings


def _to_raw_posting(item: dict, company_name: str) -> RawJobPosting | None:
    posting_id = item.get("id")
    title = (item.get("name") or "").strip()
    if not posting_id or not title:
        return None

    location_info = item.get("location") or {}
    location = location_info.get("fullLocation") or location_info.get("city")

    return RawJobPosting(
        external_id=str(posting_id),
        title=title,
        company=company_name,
        location=location,
        description=None,  # see class docstring: not fetched, to avoid an N+1 request per posting
        url=item.get("ref") or "",
        posted_at=_parse_iso_datetime(item.get("releasedDate")),
        eligibility=_eligibility(location_info, location),
    )


def _eligibility(location_info: dict, location: str | None) -> RemoteEligibility:
    # SmartRecruiters gives a structured `remote: bool` flag alongside
    # the free-text location - trusted when true and the free-text
    # heuristic found no stronger (e.g. region-restricted) signal.
    text_based = eligibility_from_free_text(location)
    if location_info.get("remote") and text_based == RemoteEligibility.unknown:
        return RemoteEligibility.worldwide
    return text_based


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
