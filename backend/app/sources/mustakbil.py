import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

import httpx

from app.discovery.eligibility import eligibility_from_mustakbil_country
from app.sources.base import BaseJobSourceAdapter, RawJobPosting

# `c=162` is Mustakbil's own country filter for Pakistan - found by
# reading the `categoryid` used on https://www.mustakbil.com/jobs/pakistan
# (which turned out to be an unrelated, page-local category id) and then
# confirming live that `c=162` returns a channel titled "Jobs in Pakistan"
# whose every item's `<country>` is "Pakistan", while other `c=` values
# return other single countries (e.g. `c=45` -> "Jobs in Christmas
# Island") - i.e. `c` is a country id, not a job category. No numeric
# "software/IT category" id exists on this feed; it is one combined
# country-wide feed, like Himalayas/Jobicy/WWR, and relies on this
# project's own role/seniority filters (see app.discovery.filters) to
# narrow it down, exactly like those feeds do.
MUSTAKBIL_RSS_URL = "https://rss.mustakbil.com/jobs-rss?c=162"


class MustakbilAdapter(BaseJobSourceAdapter):
    """Adapter for Mustakbil.com's public jobs RSS feed.

    Investigated per this project's Pakistani-source review: Mustakbil
    has no documented developer API, but it does publish a real RSS
    feed, linked from its own homepage footer
    (rss.mustakbil.com/jobs-rss) - an explicit, publicly-advertised
    syndication channel, not a reverse-engineered or undocumented
    endpoint. Verified live: mustakbil.com's robots.txt has no
    Disallow rule for job listing, search, or feed paths (only
    /clearCache, /clearcache, and an ads-images path), and the feed
    itself returns well-formed RSS with a 200. See
    https://www.mustakbil.com/robots.txt and
    https://rss.mustakbil.com/jobs-rss?c=162.

    One global (country-scoped, not per-employer) feed, like
    Himalayas/Jobicy/WWR: `identifier` is unused, and `company` comes
    from each item. Every item is a real Pakistani job posting with a
    structured `<city>`/`<country>` pair (`<country>` is reliably
    "Pakistan", since the feed is requested pre-filtered to it) -
    this is the first source in this project's discovery portfolio
    that is itself Pakistan-based rather than a global remote board,
    so it directly serves this project's
    Islamabad/Rawalpindi/Lahore-first priority.

    The feed returns a fixed window of ~500 most-recent postings and,
    verified live, does not actually paginate past it (requesting
    `&page=2`, `&page=20`, etc. all return the same latest window, give
    or take new postings arriving between requests) - so this adapter
    fetches it once per run with no page loop, unlike Himalayas/Jobicy.
    """

    provider = "mustakbil"

    async def fetch(self, client: httpx.AsyncClient) -> list[RawJobPosting]:
        response = await client.get(MUSTAKBIL_RSS_URL, timeout=25)
        response.raise_for_status()

        try:
            root = ET.fromstring(response.text)
        except ET.ParseError as exc:
            raise ValueError(f"Could not parse Mustakbil RSS feed: {exc}") from exc

        postings: list[RawJobPosting] = []
        for item in root.iter("item"):
            guid = item.findtext("guid") or item.findtext("link")
            title = (item.findtext("title") or "").strip()
            if not guid or not title:
                continue

            city = item.findtext("city")
            country = item.findtext("country")

            postings.append(
                RawJobPosting(
                    external_id=guid,
                    title=title,
                    company=item.findtext("company") or self.company_name,
                    location=_location_text(city, country),
                    description=item.findtext("description"),
                    url=item.findtext("link") or guid,
                    posted_at=_parse_rfc2822(item.findtext("pubDate")),
                    eligibility=eligibility_from_mustakbil_country(country),
                )
            )
        return postings


def _location_text(city: str | None, country: str | None) -> str | None:
    city = (city or "").strip()
    country = (country or "").strip()
    if city and country:
        return f"{city}, {country}"
    return city or country or None


def _parse_rfc2822(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
