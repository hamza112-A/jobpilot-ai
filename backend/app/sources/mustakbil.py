import logging
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

import httpx

from app.discovery.eligibility import eligibility_from_mustakbil_country
from app.sources.base import BaseJobSourceAdapter, RawJobPosting

logger = logging.getLogger(__name__)

# `c=162` is Mustakbil's own country filter for Pakistan - found by
# reading the `categoryid` used on https://www.mustakbil.com/jobs/pakistan
# (which turned out to be an unrelated, page-local category id) and then
# confirming live that `c=162` returns a channel titled "Jobs in Pakistan"
# whose every item's `<country>` is "Pakistan", while other `c=` values
# return other single countries (e.g. `c=45` -> "Jobs in Christmas
# Island") - i.e. `c` is a country id, not a job category.
MUSTAKBIL_RSS_URL = "https://rss.mustakbil.com/jobs-rss?c=162"

# A later audit, re-investigating this same feed, found it DOES also
# accept a `cat=` category id (undocumented like `c=`, but discovered
# the same way: tried small integers and read each one's own
# <description>, e.g. `cat=45` -> "Apply online for IT - Software Jobs
# in Pakistan"). This matters because the plain country feed above is
# capped at a fixed ~500-item window sorted across ALL categories
# combined - verified live that Sales alone (`cat=60`) has 442 current
# postings, which crowds IT/software postings out of that shared
# window. Requesting the IT categories directly recovers them: live
# comparison by guid found 36 Software and 16 IT-Other postings - real,
# current, Pakistan-based software jobs (e.g. "Full Stack Developer
# Jobs in Lahore", "Junior Unity Developer Jobs in Islamabad", "QA
# Intern - Multan", "Mobile App Developer Intern Jobs in Rawalpindi") -
# that were entirely absent from the plain feed. `cat=43` (IT -
# Hardware) was checked and excluded: it had zero current postings.
# `cat=44` (IT - Internet/E-commerce) was checked and excluded too: of
# its 19 postings not already in the plain feed, all but one or two
# were e-commerce marketplace/virtual-assistant roles (e.g. "eBay
# Account Manager", "TikTok Shop Specialist"), not software engineering
# - too low-yield to justify a fifth request per run for this source.
MUSTAKBIL_IT_CATEGORY_IDS: dict[int, str] = {
    45: "IT - Software",
    47: "IT - Other",
    46: "IT - Telecommunications",
}


def _category_url(category_id: int) -> str:
    return f"{MUSTAKBIL_RSS_URL}&cat={category_id}"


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
    or take new postings arriving between requests). It does, however,
    accept a `cat=` category filter (see MUSTAKBIL_IT_CATEGORY_IDS)
    that gives each category its own separate ~500-item window - so
    fetch() requests the plain country feed plus each configured IT
    category, merging and de-duplicating the results by guid (the same
    posting routinely appears in both the plain feed and its category
    feed; the DB's own (source_id, external_id) dedup would also catch
    this across runs, but de-duplicating in-memory here avoids
    inflating this run's own fetched/matched counts with the same
    posting counted twice).

    Per the project's resilience requirement (a single source's
    failure must never abort the whole run), that guarantee is
    extended one level further here: a failure fetching one of the
    *additional* category feeds only drops that category's extra
    postings for this run (logged, not raised) - the plain country
    feed, this adapter's original and still primary request, is the
    one request whose failure still raises and fails the whole source,
    unchanged from before this addition.
    """

    provider = "mustakbil"

    async def fetch(self, client: httpx.AsyncClient) -> list[RawJobPosting]:
        postings_by_external_id: dict[str, RawJobPosting] = {}
        for posting in await self._fetch_feed(client, MUSTAKBIL_RSS_URL):
            postings_by_external_id[posting.external_id] = posting

        for category_id in MUSTAKBIL_IT_CATEGORY_IDS:
            try:
                category_postings = await self._fetch_feed(client, _category_url(category_id))
            except Exception as exc:  # noqa: BLE001 - see docstring: an extra category's failure must not fail the whole source
                logger.warning("Mustakbil category %s fetch failed: %s", category_id, exc)
                continue
            for posting in category_postings:
                postings_by_external_id.setdefault(posting.external_id, posting)

        return list(postings_by_external_id.values())

    async def _fetch_feed(self, client: httpx.AsyncClient, url: str) -> list[RawJobPosting]:
        response = await client.get(url, timeout=25)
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
