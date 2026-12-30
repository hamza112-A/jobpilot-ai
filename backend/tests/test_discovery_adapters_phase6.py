import asyncio

import httpx
import pytest

from app.discovery.eligibility import RemoteEligibility
from app.sources.ashby import AshbyAdapter
from app.sources.smartrecruiters import SmartRecruitersAdapter
from tests.fakes import FakeAsyncClient, FakeResponse


# --- Ashby ------------------------------------------------------------


def test_ashby_adapter_normalizes_postings():
    payload = {
        "jobs": [
            {
                "id": "abc-123",
                "title": "Software Engineering Intern",
                "location": "Remote - Worldwide",
                "isRemote": True,
                "jobUrl": "https://jobs.ashbyhq.com/acme/abc-123",
                "descriptionHtml": "<h1>About</h1><p>Join us</p>",
                "publishedAt": "2026-12-20T10:00:00.000+00:00",
            },
            {
                # Missing id - must be skipped, not crash the whole fetch.
                "title": "Malformed posting",
            },
        ]
    }
    client = FakeAsyncClient({"api.ashbyhq.com": FakeResponse(200, payload)})
    adapter = AshbyAdapter(identifier="acme", company_name="Acme")

    postings = asyncio.run(adapter.fetch(client))

    assert len(postings) == 1
    posting = postings[0]
    assert posting.external_id == "abc-123"
    assert posting.title == "Software Engineering Intern"
    assert posting.url == "https://jobs.ashbyhq.com/acme/abc-123"
    assert posting.description == "About Join us"
    assert posting.posted_at is not None
    assert posting.eligibility == RemoteEligibility.worldwide


def test_ashby_adapter_isremote_does_not_override_region_restriction():
    # isRemote=True but the free text names a non-Pakistan restriction -
    # the structured flag must never promote this to worldwide.
    payload = {
        "jobs": [
            {
                "id": "1",
                "title": "Engineer",
                "location": "Remote - United States only",
                "isRemote": True,
                "jobUrl": "https://x",
            }
        ]
    }
    client = FakeAsyncClient({"api.ashbyhq.com": FakeResponse(200, payload)})
    adapter = AshbyAdapter(identifier="acme", company_name="Acme")

    postings = asyncio.run(adapter.fetch(client))
    assert postings[0].eligibility == RemoteEligibility.region_restricted


def test_ashby_adapter_raises_on_unexpected_shape():
    client = FakeAsyncClient({"api.ashbyhq.com": FakeResponse(200, {"unexpected": True})})
    adapter = AshbyAdapter(identifier="acme", company_name="Acme")
    with pytest.raises(ValueError):
        asyncio.run(adapter.fetch(client))


def test_ashby_adapter_raises_on_http_error():
    client = FakeAsyncClient({"api.ashbyhq.com": FakeResponse(404)})
    adapter = AshbyAdapter(identifier="acme", company_name="Acme")
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(adapter.fetch(client))


# --- SmartRecruiters ----------------------------------------------------


def _sr_page(content: list[dict], total_found: int) -> FakeResponse:
    return FakeResponse(200, {"offset": 0, "limit": 100, "totalFound": total_found, "content": content})


def test_smartrecruiters_adapter_normalizes_postings():
    item = {
        "id": "999",
        "name": "Junior Software Engineer",
        "location": {"city": "Remote", "fullLocation": "Remote, Worldwide", "remote": True},
        "ref": "https://api.smartrecruiters.com/v1/companies/acme/postings/999",
        "releasedDate": "2026-12-21T07:02:06.398Z",
    }
    client = FakeAsyncClient({"api.smartrecruiters.com": _sr_page([item], total_found=1)})
    adapter = SmartRecruitersAdapter(identifier="acme", company_name="Acme")

    postings = asyncio.run(adapter.fetch(client))

    assert len(postings) == 1
    posting = postings[0]
    assert posting.external_id == "999"
    assert posting.title == "Junior Software Engineer"
    assert posting.description is None  # documented limitation - no N+1 detail fetch
    assert posting.eligibility == RemoteEligibility.worldwide


def test_smartrecruiters_adapter_skips_malformed_items():
    client = FakeAsyncClient({"api.smartrecruiters.com": _sr_page([{"name": "No id"}], total_found=1)})
    adapter = SmartRecruitersAdapter(identifier="acme", company_name="Acme")
    postings = asyncio.run(adapter.fetch(client))
    assert postings == []


def test_smartrecruiters_adapter_paginates_across_pages():
    page_1_items = [{"id": str(i), "name": f"Job {i}"} for i in range(100)]
    page_2_items = [{"id": "100", "name": "Job 100"}]

    calls = {"n": 0}

    class PagingFakeClient(FakeAsyncClient):
        async def get(self, url, timeout=None):
            calls["n"] += 1
            if "offset=0" in url:
                return _sr_page(page_1_items, total_found=101)
            return _sr_page(page_2_items, total_found=101)

    client = PagingFakeClient({})
    adapter = SmartRecruitersAdapter(identifier="acme", company_name="Acme")

    postings = asyncio.run(adapter.fetch(client))

    assert len(postings) == 101
    assert calls["n"] == 2


def test_smartrecruiters_adapter_raises_on_http_error():
    client = FakeAsyncClient({"api.smartrecruiters.com": FakeResponse(500)})
    adapter = SmartRecruitersAdapter(identifier="acme", company_name="Acme")
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(adapter.fetch(client))
