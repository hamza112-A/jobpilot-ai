from datetime import datetime, timezone

import httpx

from app.discovery.eligibility import eligibility_from_free_text
from app.sources.base import BaseJobSourceAdapter, RawJobPosting

LEVER_API_BASE = "https://api.lever.co/v0/postings"


class LeverAdapter(BaseJobSourceAdapter):
    """Adapter for Lever's public job postings API.

    Also a documented, unauthenticated JSON endpoint meant for public,
    third-party use (the same mechanism Lever-hosted careers pages use
    to render their own listings). See https://github.com/lever/postings-api.
    """

    provider = "lever"

    def _url(self) -> str:
        return f"{LEVER_API_BASE}/{self.identifier}?mode=json"

    async def fetch(self, client: httpx.AsyncClient) -> list[RawJobPosting]:
        response = await client.get(self._url(), timeout=25)
        response.raise_for_status()
        payload = response.json()

        if not isinstance(payload, list):
            # An unknown/retired board token returns
            # {"ok": false, "error": "Document not found"} instead of a
            # list - treat that as a failure, not zero postings.
            raise ValueError(f"Unexpected Lever response shape: {payload!r}")

        postings: list[RawJobPosting] = []
        for item in payload:
            posting_id = item.get("id")
            title = (item.get("text") or "").strip()
            if not posting_id or not title:
                continue

            categories = item.get("categories") or {}
            location = categories.get("location")
            workplace_type = item.get("workplaceType")
            if workplace_type and location:
                location = f"{location} ({workplace_type})"
            elif workplace_type:
                location = workplace_type

            postings.append(
                RawJobPosting(
                    external_id=str(posting_id),
                    title=title,
                    company=self.company_name,
                    location=location,
                    description=item.get("descriptionPlain") or item.get("description"),
                    url=item.get("hostedUrl") or "",
                    posted_at=_parse_epoch_millis(item.get("createdAt")),
                    # Lever only gives a free-text location (plus an
                    # optional workplaceType tag folded into it above),
                    # so this is a best-effort heuristic, not a
                    # confident provider-supplied signal.
                    eligibility=eligibility_from_free_text(location),
                )
            )
        return postings


def _parse_epoch_millis(value: object) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OSError, OverflowError):
        return None
