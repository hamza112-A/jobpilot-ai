import asyncio

import httpx
import pytest

from app.discovery.eligibility import RemoteEligibility
from app.sources.greenhouse import GreenhouseAdapter
from app.sources.himalayas import HimalayasAdapter
from app.sources.jobicy import JobicyAdapter
from app.sources.lever import LeverAdapter
from app.sources.mustakbil import MustakbilAdapter
from app.sources.weworkremotely import WeWorkRemotelyAdapter
from tests.fakes import FakeAsyncClient, FakeResponse


def test_greenhouse_adapter_normalizes_postings():
    payload = {
        "jobs": [
            {
                "id": 123,
                "title": "Software Engineering Intern",
                "location": {"name": "Remote, Pakistan"},
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/123",
                "content": "<p>Join us</p>",
                "first_published": "2026-12-20T10:00:00-05:00",
                "updated_at": "2026-12-28T10:00:00-05:00",
            },
            {
                # Missing id - must be skipped, not crash the whole fetch.
                "title": "Malformed posting",
            },
        ]
    }
    client = FakeAsyncClient({"boards-api.greenhouse.io": FakeResponse(200, payload)})
    adapter = GreenhouseAdapter(identifier="acme", company_name="Acme")

    postings = asyncio.run(adapter.fetch(client))

    assert len(postings) == 1
    posting = postings[0]
    assert posting.external_id == "123"
    assert posting.title == "Software Engineering Intern"
    assert posting.location == "Remote, Pakistan"
    assert posting.url == "https://boards.greenhouse.io/acme/jobs/123"
    assert posting.posted_at is not None
    assert posting.posted_at.year == 2026
    assert posting.eligibility == RemoteEligibility.pakistan_eligible


def test_greenhouse_adapter_leaves_posted_at_none_when_first_published_missing():
    # updated_at drifts on every edit, so it is never used as a stand-in
    # for the original posting date - posted_at must stay None here.
    payload = {"jobs": [{"id": 1, "title": "Engineer", "absolute_url": "https://x", "location": {}}]}
    client = FakeAsyncClient({"boards-api.greenhouse.io": FakeResponse(200, payload)})
    adapter = GreenhouseAdapter(identifier="acme", company_name="Acme")

    postings = asyncio.run(adapter.fetch(client))

    assert postings[0].posted_at is None


def test_greenhouse_adapter_raises_on_http_error():
    client = FakeAsyncClient({"boards-api.greenhouse.io": FakeResponse(503)})
    adapter = GreenhouseAdapter(identifier="acme", company_name="Acme")

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(adapter.fetch(client))


def test_greenhouse_adapter_raises_on_timeout():
    client = FakeAsyncClient({"boards-api.greenhouse.io": httpx.TimeoutException("timed out")})
    adapter = GreenhouseAdapter(identifier="acme", company_name="Acme")

    with pytest.raises(httpx.TimeoutException):
        asyncio.run(adapter.fetch(client))


def test_lever_adapter_normalizes_postings():
    payload = [
        {
            "id": "abc",
            "text": "New Grad Backend Engineer",
            "categories": {"location": "Lahore, Pakistan"},
            "workplaceType": "remote",
            "hostedUrl": "https://jobs.lever.co/acme/abc",
            "createdAt": 1766275200000,
            "descriptionPlain": "Build things",
        }
    ]
    client = FakeAsyncClient({"api.lever.co": FakeResponse(200, payload)})
    adapter = LeverAdapter(identifier="acme", company_name="Acme")

    postings = asyncio.run(adapter.fetch(client))

    assert len(postings) == 1
    posting = postings[0]
    assert posting.external_id == "abc"
    assert posting.location == "Lahore, Pakistan (remote)"
    assert posting.posted_at is not None
    assert posting.eligibility == RemoteEligibility.pakistan_eligible


def test_lever_adapter_raises_on_unexpected_shape():
    client = FakeAsyncClient(
        {"api.lever.co": FakeResponse(200, {"ok": False, "error": "Document not found"})}
    )
    adapter = LeverAdapter(identifier="missing", company_name="Missing")

    with pytest.raises(ValueError):
        asyncio.run(adapter.fetch(client))


def test_lever_adapter_skips_postings_missing_required_fields():
    payload = [{"categories": {}, "id": "has-id-no-text"}]
    client = FakeAsyncClient({"api.lever.co": FakeResponse(200, payload)})
    adapter = LeverAdapter(identifier="acme", company_name="Acme")

    postings = asyncio.run(adapter.fetch(client))

    assert postings == []


def test_himalayas_adapter_normalizes_postings_and_uses_country_allowlist():
    payload = {
        "jobs": [
            {
                "guid": "https://himalayas.app/companies/acme/jobs/1",
                "title": "Backend Engineer",
                "companyName": "Acme",
                "locationRestrictions": ["Pakistan", "India"],
                "applicationLink": "https://himalayas.app/companies/acme/jobs/1?utm_source=api",
                "pubDate": 1766966400,
                "description": "Build things",
            },
            {
                # Missing guid - must be skipped, not crash the whole fetch.
                "title": "Malformed posting",
            },
        ],
        "nextCursor": None,
    }
    client = FakeAsyncClient({"himalayas.app": FakeResponse(200, payload)})
    adapter = HimalayasAdapter(identifier="feed", company_name="Himalayas", max_pages=1)

    postings = asyncio.run(adapter.fetch(client))

    assert len(postings) == 1
    posting = postings[0]
    assert posting.external_id == "https://himalayas.app/companies/acme/jobs/1"
    assert posting.company == "Acme"
    assert posting.eligibility == RemoteEligibility.pakistan_eligible
    assert posting.posted_at is not None


def test_himalayas_adapter_empty_restrictions_is_worldwide():
    payload = {
        "jobs": [
            {
                "guid": "g1",
                "title": "Frontend Engineer",
                "companyName": "Acme",
                "locationRestrictions": [],
                "applicationLink": "https://himalayas.app/jobs/1",
                "pubDate": 1766966400,
            }
        ],
        "nextCursor": None,
    }
    client = FakeAsyncClient({"himalayas.app": FakeResponse(200, payload)})
    adapter = HimalayasAdapter(identifier="feed", company_name="Himalayas", max_pages=1)

    postings = asyncio.run(adapter.fetch(client))

    assert postings[0].eligibility == RemoteEligibility.worldwide
    assert postings[0].location == "Worldwide"


def test_himalayas_adapter_stops_pagination_when_max_pages_reached():
    payload = {
        "jobs": [{"guid": "g1", "title": "Engineer", "companyName": "Acme", "applicationLink": "https://x"}],
        "nextCursor": "page2",
    }
    client = FakeAsyncClient({"himalayas.app": FakeResponse(200, payload)})
    adapter = HimalayasAdapter(identifier="feed", company_name="Himalayas", max_pages=2)

    postings = asyncio.run(adapter.fetch(client))

    # Same fixture matched on both allowed page fetches, never a third.
    assert len(postings) == 2
    assert len(client.calls) == 2


def test_himalayas_adapter_raises_on_unexpected_shape():
    client = FakeAsyncClient({"himalayas.app": FakeResponse(200, {"unexpected": True})})
    adapter = HimalayasAdapter(identifier="feed", company_name="Himalayas")

    with pytest.raises(ValueError):
        asyncio.run(adapter.fetch(client))


def test_jobicy_adapter_normalizes_postings():
    payload = {
        "jobs": [
            {
                "id": 999,
                "jobTitle": "Full-Stack Developer",
                "companyName": "Acme",
                "jobGeo": "Anywhere",
                "url": "https://jobicy.com/jobs/999",
                "pubDate": "2026-12-28T13:35:20+00:00",
                "jobExcerpt": "Build things",
            }
        ],
        "hasMore": False,
    }
    client = FakeAsyncClient({"jobicy.com": FakeResponse(200, payload)})
    adapter = JobicyAdapter(identifier="feed", company_name="Jobicy", max_pages=1)

    postings = asyncio.run(adapter.fetch(client))

    assert len(postings) == 1
    posting = postings[0]
    assert posting.external_id == "999"
    assert posting.url == "https://jobicy.com/jobs/999"
    assert posting.eligibility == RemoteEligibility.worldwide
    assert posting.posted_at is not None


def test_jobicy_adapter_region_restricted_geo():
    payload = {
        "jobs": [
            {
                "id": 1,
                "jobTitle": "Engineer",
                "companyName": "Acme",
                "jobGeo": "USA",
                "url": "https://jobicy.com/jobs/1",
            }
        ],
        "hasMore": False,
    }
    client = FakeAsyncClient({"jobicy.com": FakeResponse(200, payload)})
    adapter = JobicyAdapter(identifier="feed", company_name="Jobicy", max_pages=1)

    postings = asyncio.run(adapter.fetch(client))

    assert postings[0].eligibility == RemoteEligibility.region_restricted


def test_jobicy_adapter_raises_on_unexpected_shape():
    client = FakeAsyncClient({"jobicy.com": FakeResponse(200, {"unexpected": True})})
    adapter = JobicyAdapter(identifier="feed", company_name="Jobicy")

    with pytest.raises(ValueError):
        asyncio.run(adapter.fetch(client))


_WWR_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
<item>
<title>Acme: Backend Engineer</title>
<link>https://weworkremotely.com/remote-jobs/acme-backend-engineer</link>
<guid>https://weworkremotely.com/remote-jobs/acme-backend-engineer</guid>
<region>Anywhere in the World</region>
<country></country>
<pubDate>Mon, 28 Dec 2026 12:40:32 +0000</pubDate>
<description>Build things</description>
</item>
<item>
<title>Beta Corp: Frontend Engineer</title>
<link>https://weworkremotely.com/remote-jobs/beta-frontend-engineer</link>
<guid>https://weworkremotely.com/remote-jobs/beta-frontend-engineer</guid>
<region>USA Only</region>
<country></country>
<pubDate>Mon, 28 Dec 2026 12:40:32 +0000</pubDate>
<description>Build things</description>
</item>
<item>
<title>Malformed item with no colon in title</title>
<link>https://weworkremotely.com/remote-jobs/malformed</link>
<guid>https://weworkremotely.com/remote-jobs/malformed</guid>
<region>Anywhere in the World</region>
<country></country>
<pubDate>Mon, 28 Dec 2026 12:40:32 +0000</pubDate>
</item>
</channel>
</rss>
"""


def test_wwr_adapter_normalizes_postings():
    client = FakeAsyncClient({"weworkremotely.com": FakeResponse(200, text=_WWR_RSS)})
    adapter = WeWorkRemotelyAdapter(identifier="feed", company_name="We Work Remotely")

    postings = asyncio.run(adapter.fetch(client))

    assert len(postings) == 3
    acme = postings[0]
    assert acme.company == "Acme"
    assert acme.title == "Backend Engineer"
    assert acme.eligibility == RemoteEligibility.worldwide
    assert acme.posted_at is not None

    beta = postings[1]
    assert beta.eligibility == RemoteEligibility.region_restricted

    malformed = postings[2]
    assert malformed.company == "Unknown"
    assert malformed.title == "Malformed item with no colon in title"


def test_wwr_adapter_raises_on_malformed_xml():
    client = FakeAsyncClient({"weworkremotely.com": FakeResponse(200, text="<rss><channel><item>")})
    adapter = WeWorkRemotelyAdapter(identifier="feed", company_name="We Work Remotely")

    with pytest.raises(ValueError):
        asyncio.run(adapter.fetch(client))


def test_wwr_adapter_raises_on_http_error():
    client = FakeAsyncClient({"weworkremotely.com": FakeResponse(503)})
    adapter = WeWorkRemotelyAdapter(identifier="feed", company_name="We Work Remotely")

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(adapter.fetch(client))


_MUSTAKBIL_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
<item>
<title><![CDATA[Laravel Developer Jobs in Lahore, Pakistan]]></title>
<link>https://www.mustakbil.com/jobs/job/1440500</link>
<guid>https://www.mustakbil.com/jobs/job/1440500</guid>
<pubDate>Mon, 28 Dec 2026 19:00:00 +0000</pubDate>
<category><![CDATA[Computer/Information Technology]]></category>
<company><![CDATA[Acme Software]]></company>
<city><![CDATA[Lahore]]></city>
<country><![CDATA[Pakistan]]></country>
<description><![CDATA[Build and maintain Laravel applications.]]></description>
</item>
<item>
<title><![CDATA[Driver - Goods Transport Jobs in Giza, Egypt]]></title>
<link>https://www.mustakbil.com/jobs/job/1440501</link>
<guid>https://www.mustakbil.com/jobs/job/1440501</guid>
<pubDate>Mon, 28 Dec 2026 19:05:00 +0000</pubDate>
<category><![CDATA[Logistics]]></category>
<company><![CDATA[Cairo Logistics]]></company>
<city><![CDATA[Giza]]></city>
<country><![CDATA[Egypt]]></country>
<description><![CDATA[Drive goods across the region.]]></description>
</item>
<item>
<title><![CDATA[Malformed item with no guid or link]]></title>
<pubDate>Mon, 28 Dec 2026 19:10:00 +0000</pubDate>
<city><![CDATA[Karachi]]></city>
<country><![CDATA[Pakistan]]></country>
</item>
</channel>
</rss>
"""


def test_mustakbil_adapter_normalizes_postings():
    client = FakeAsyncClient({"rss.mustakbil.com": FakeResponse(200, text=_MUSTAKBIL_RSS)})
    adapter = MustakbilAdapter(identifier="feed", company_name="Mustakbil")

    postings = asyncio.run(adapter.fetch(client))

    # The malformed item (no guid and no link) is skipped, not crashed on.
    assert len(postings) == 2

    lahore_job = postings[0]
    assert lahore_job.title == "Laravel Developer Jobs in Lahore, Pakistan"
    assert lahore_job.company == "Acme Software"
    assert lahore_job.location == "Lahore, Pakistan"
    assert lahore_job.eligibility == RemoteEligibility.pakistan_eligible
    assert lahore_job.posted_at is not None

    egypt_job = postings[1]
    assert egypt_job.location == "Giza, Egypt"
    assert egypt_job.eligibility == RemoteEligibility.unknown


_MUSTAKBIL_IT_SOFTWARE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
<item>
<title><![CDATA[Full Stack Developer Jobs in Lahore, Pakistan]]></title>
<link>https://www.mustakbil.com/jobs/job/1440600</link>
<guid>https://www.mustakbil.com/jobs/job/1440600</guid>
<pubDate>Mon, 28 Dec 2026 20:00:00 +0000</pubDate>
<category><![CDATA[IT - Software]]></category>
<company><![CDATA[Acme Software]]></company>
<city><![CDATA[Lahore]]></city>
<country><![CDATA[Pakistan]]></country>
<description><![CDATA[Build full stack web applications.]]></description>
</item>
<item>
<title><![CDATA[Laravel Developer Jobs in Lahore, Pakistan]]></title>
<link>https://www.mustakbil.com/jobs/job/1440500</link>
<guid>https://www.mustakbil.com/jobs/job/1440500</guid>
<pubDate>Mon, 28 Dec 2026 19:00:00 +0000</pubDate>
<category><![CDATA[IT - Software]]></category>
<company><![CDATA[Acme Software]]></company>
<city><![CDATA[Lahore]]></city>
<country><![CDATA[Pakistan]]></country>
<description><![CDATA[Build and maintain Laravel applications.]]></description>
</item>
</channel>
</rss>
"""


def test_mustakbil_adapter_merges_it_category_feeds_and_dedupes():
    # The plain country feed and the "IT - Software" category feed
    # (cat=45) share one posting (job 1440500, the same one as in
    # _MUSTAKBIL_RSS) - fetch() must merge both feeds into one list,
    # keeping the category feed's genuinely new posting (1440600) while
    # not double-counting the one both feeds return.
    client = FakeAsyncClient(
        {
            "cat=45": FakeResponse(200, text=_MUSTAKBIL_IT_SOFTWARE_RSS),
            "rss.mustakbil.com": FakeResponse(200, text=_MUSTAKBIL_RSS),
        }
    )
    adapter = MustakbilAdapter(identifier="feed", company_name="Mustakbil")

    postings = asyncio.run(adapter.fetch(client))

    external_ids = {p.external_id for p in postings}
    assert "https://www.mustakbil.com/jobs/job/1440600" in external_ids
    assert "https://www.mustakbil.com/jobs/job/1440500" in external_ids
    # 1440500 must appear exactly once despite being present in both
    # the plain feed and the category feed.
    assert len([p for p in postings if p.external_id == "https://www.mustakbil.com/jobs/job/1440500"]) == 1


def test_mustakbil_adapter_tolerates_one_category_feed_failing():
    # Per the project's resilience requirement, a failure fetching one
    # of the *additional* IT category feeds must not fail the whole
    # source - only the plain country feed's own failure should raise.
    client = FakeAsyncClient(
        {
            "cat=45": ConnectionError("category feed timed out"),
            "rss.mustakbil.com": FakeResponse(200, text=_MUSTAKBIL_RSS),
        }
    )
    adapter = MustakbilAdapter(identifier="feed", company_name="Mustakbil")

    postings = asyncio.run(adapter.fetch(client))

    assert len(postings) == 2


def test_mustakbil_adapter_raises_on_malformed_xml():
    client = FakeAsyncClient({"rss.mustakbil.com": FakeResponse(200, text="<rss><channel><item>")})
    adapter = MustakbilAdapter(identifier="feed", company_name="Mustakbil")

    with pytest.raises(ValueError):
        asyncio.run(adapter.fetch(client))


def test_mustakbil_adapter_raises_on_http_error():
    client = FakeAsyncClient({"rss.mustakbil.com": FakeResponse(503)})
    adapter = MustakbilAdapter(identifier="feed", company_name="Mustakbil")

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(adapter.fetch(client))
