import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

import httpx

from app.discovery.eligibility import eligibility_from_wwr
from app.sources.base import BaseJobSourceAdapter, RawJobPosting

WWR_RSS_URL = "https://weworkremotely.com/remote-jobs.rss"


class WeWorkRemotelyAdapter(BaseJobSourceAdapter):
    """Adapter for We Work Remotely's public RSS feed.

    A standard RSS 2.0 feed - robots.txt allows "/" broadly and places
    no restriction on the feed path, and RSS is, by design, meant for
    syndication/public consumption. Returns the ~100 most recent
    postings in a single response; there is no pagination.
    See https://weworkremotely.com/remote-jobs.rss.

    One global multi-company feed, like Himalayas/Jobicy:
    `identifier` is unused, and `company` is parsed from each item's
    title (WWR's convention is "Company: Job Title").

    Each item carries a `<region>` summary (e.g. "Anywhere in the
    World", "USA Only") and a more detailed `<country>` list - a real
    structured signal, used instead of guessing from free text.
    """

    provider = "weworkremotely"

    async def fetch(self, client: httpx.AsyncClient) -> list[RawJobPosting]:
        response = await client.get(WWR_RSS_URL, timeout=25)
        response.raise_for_status()

        try:
            root = ET.fromstring(response.text)
        except ET.ParseError as exc:
            raise ValueError(f"Could not parse We Work Remotely RSS feed: {exc}") from exc

        postings: list[RawJobPosting] = []
        for item in root.iter("item"):
            guid = item.findtext("guid") or item.findtext("link")
            raw_title = (item.findtext("title") or "").strip()
            if not guid or not raw_title:
                continue

            company, title = _split_company_and_title(raw_title)
            region = item.findtext("region")
            country = item.findtext("country")

            postings.append(
                RawJobPosting(
                    external_id=guid,
                    title=title,
                    company=company,
                    location=_location_text(region, country),
                    description=item.findtext("description"),
                    url=item.findtext("link") or guid,
                    posted_at=_parse_rfc2822(item.findtext("pubDate")),
                    eligibility=eligibility_from_wwr(region, country),
                )
            )
        return postings


def _split_company_and_title(raw_title: str) -> tuple[str, str]:
    """WWR's title convention is "Company: Job Title". Falls back to
    treating the whole string as the title if no separator is found,
    rather than guessing a company name."""
    if ": " in raw_title:
        company, _, title = raw_title.partition(": ")
        return company.strip(), title.strip()
    return "Unknown", raw_title


_MAX_LOCATION_LENGTH = 255


def _location_text(region: str | None, country: str | None) -> str | None:
    text = country or region
    if text and len(text) > _MAX_LOCATION_LENGTH:
        return text[: _MAX_LOCATION_LENGTH - 1].rstrip(", ") + "\u2026"
    return text


def _parse_rfc2822(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
