from app.dependencies import get_http_client
from app.main import app
from app.sources.config import CONFIGURED_SOURCES
from tests.fakes import FakeAsyncClient, FakeResponse

GH_JOB_MATCHING = {
    "id": 1001,
    "title": "Software Engineering Intern",
    "location": {"name": "Remote, Pakistan"},
    "absolute_url": "https://boards.greenhouse.io/gitlab/jobs/1001",
    "content": "desc",
    # Unknown posting date on purpose: must still be discovered, per
    # "do not silently discard jobs with missing posting dates".
    "first_published": None,
}
GH_JOB_NOT_MATCHING = {
    "id": 1002,
    "title": "Senior Sales Director",
    "location": {"name": "New York, NY"},
    "absolute_url": "https://boards.greenhouse.io/gitlab/jobs/1002",
    "content": "desc",
    "first_published": None,
}

LEVER_JOB_MATCHING = {
    "id": "lv-1",
    "text": "New Grad Full Stack Developer",
    "categories": {"location": "Lahore, Pakistan"},
    "hostedUrl": "https://jobs.lever.co/angellist/lv-1",
    "createdAt": None,
}
LEVER_JOB_NOT_MATCHING = {
    "id": "lv-2",
    "text": "VP of Marketing",
    "categories": {"location": "New York, NY"},
    "hostedUrl": "https://jobs.lever.co/angellist/lv-2",
    "createdAt": None,
}

EMPTY_WWR_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel></channel></rss>
"""


def _empty_source_responses() -> dict:
    """Fake responses for every configured source besides Greenhouse/
    Lever that return zero jobs - used by tests that only care about
    those two, so the other real configured sources don't fail with
    "no fake response configured"."""
    return {
        "himalayas.app": FakeResponse(200, {"jobs": [], "nextCursor": None}),
        "jobicy.com": FakeResponse(200, {"jobs": [], "hasMore": False}),
        "weworkremotely.com": FakeResponse(200, text=EMPTY_WWR_RSS),
        "api.ashbyhq.com": FakeResponse(200, {"jobs": []}),
        "api.smartrecruiters.com": FakeResponse(200, {"offset": 0, "limit": 100, "totalFound": 0, "content": []}),
    }


def _fake_client() -> FakeAsyncClient:
    return FakeAsyncClient(
        {
            "boards-api.greenhouse.io/v1/boards/gitlab": FakeResponse(
                200, {"jobs": [GH_JOB_MATCHING, GH_JOB_NOT_MATCHING]}
            ),
            "boards-api.greenhouse.io/v1/boards/coinbase": FakeResponse(200, {"jobs": []}),
            "boards-api.greenhouse.io/v1/boards/airtable": FakeResponse(200, {"jobs": []}),
            "api.lever.co/v0/postings/angellist": FakeResponse(
                200, [LEVER_JOB_MATCHING, LEVER_JOB_NOT_MATCHING]
            ),
            **_empty_source_responses(),
        }
    )


def _override_http_client(fake_client: FakeAsyncClient):
    async def _dependency():
        yield fake_client

    return _dependency


def test_discovery_endpoint_creates_only_matching_jobs(client, db_session):
    fake_client = _fake_client()
    app.dependency_overrides[get_http_client] = _override_http_client(fake_client)
    try:
        res = client.post("/discovery/run")
    finally:
        app.dependency_overrides.pop(get_http_client, None)

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "succeeded"
    assert body["triggered_by"] == "manual"
    assert len(body["sources"]) == len(CONFIGURED_SOURCES)

    by_source = {s["source"]: s for s in body["sources"]}
    assert by_source["GitLab"]["fetched"] == 2
    assert by_source["GitLab"]["matched"] == 1
    assert by_source["GitLab"]["created"] == 1
    assert by_source["AngelList"]["matched"] == 1
    assert by_source["AngelList"]["created"] == 1
    assert by_source["Coinbase"]["fetched"] == 0
    assert by_source["Airtable"]["fetched"] == 0
    assert by_source["Himalayas"]["fetched"] == 0
    assert by_source["Jobicy"]["fetched"] == 0
    assert by_source["We Work Remotely"]["fetched"] == 0

    jobs_body = client.get("/jobs").json()
    titles = {job["title"] for job in jobs_body["items"]}
    assert "Software Engineering Intern" in titles
    assert "New Grad Full Stack Developer" in titles
    assert "Senior Sales Director" not in titles
    assert "VP of Marketing" not in titles

    matched_job = next(j for j in jobs_body["items"] if j["title"] == "Software Engineering Intern")
    assert matched_job["posted_at"] is None  # unknown date preserved as null, not invented
    assert matched_job["url"] == "https://boards.greenhouse.io/gitlab/jobs/1001"
    assert matched_job["source_name"] == "GitLab"
    assert matched_job["remote_eligibility"] == "pakistan_eligible"
    assert matched_job["priority_score"] == 0.10  # generic pakistan_eligible, no named city


def test_discovery_endpoint_rerun_does_not_duplicate(client, db_session):
    app.dependency_overrides[get_http_client] = _override_http_client(_fake_client())
    try:
        client.post("/discovery/run")
        res2 = client.post("/discovery/run")
    finally:
        app.dependency_overrides.pop(get_http_client, None)

    body2 = res2.json()
    by_source = {s["source"]: s for s in body2["sources"]}
    assert by_source["GitLab"]["created"] == 0
    assert by_source["GitLab"]["updated"] == 1
    assert by_source["AngelList"]["created"] == 0
    assert by_source["AngelList"]["updated"] == 1

    jobs_body = client.get("/jobs").json()
    assert jobs_body["total"] == 2  # still just the 2 matching jobs across both runs


HIMALAYAS_JOB_MATCHING = {
    "guid": "https://himalayas.app/companies/acme/jobs/1",
    "title": "Backend Engineer Intern",
    "companyName": "Acme",
    "locationRestrictions": [],  # worldwide
    "applicationLink": "https://himalayas.app/companies/acme/jobs/1?utm_source=api",
    "pubDate": None,
}
JOBICY_JOB_MATCHING = {
    "id": 5001,
    "jobTitle": "Junior Frontend Developer",
    "companyName": "Beta Corp",
    "jobGeo": "Pakistan",
    "url": "https://jobicy.com/jobs/5001",
    "pubDate": None,
}
WWR_RSS_MATCHING = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
<item>
<title>Gamma Inc: Software Engineering Intern</title>
<link>https://weworkremotely.com/remote-jobs/gamma-intern</link>
<guid>https://weworkremotely.com/remote-jobs/gamma-intern</guid>
<region>Anywhere in the World</region>
<country></country>
</item>
</channel>
</rss>
"""


def test_discovery_endpoint_covers_new_source_types(client, db_session):
    fake_client = FakeAsyncClient(
        {
            "boards-api.greenhouse.io/v1/boards/gitlab": FakeResponse(200, {"jobs": []}),
            "boards-api.greenhouse.io/v1/boards/coinbase": FakeResponse(200, {"jobs": []}),
            "boards-api.greenhouse.io/v1/boards/airtable": FakeResponse(200, {"jobs": []}),
            "api.lever.co/v0/postings/angellist": FakeResponse(200, []),
            "himalayas.app": FakeResponse(200, {"jobs": [HIMALAYAS_JOB_MATCHING], "nextCursor": None}),
            "jobicy.com": FakeResponse(200, {"jobs": [JOBICY_JOB_MATCHING], "hasMore": False}),
            "weworkremotely.com": FakeResponse(200, text=WWR_RSS_MATCHING),
        }
    )
    app.dependency_overrides[get_http_client] = _override_http_client(fake_client)
    try:
        res = client.post("/discovery/run")
    finally:
        app.dependency_overrides.pop(get_http_client, None)

    assert res.status_code == 200
    body = res.json()
    by_source = {s["source"]: s for s in body["sources"]}
    assert by_source["Himalayas"]["created"] == 1
    assert by_source["Jobicy"]["created"] == 1
    assert by_source["We Work Remotely"]["created"] == 1

    jobs_body = client.get("/jobs").json()
    by_title = {job["title"]: job for job in jobs_body["items"]}

    himalayas_job = by_title["Backend Engineer Intern"]
    assert himalayas_job["source_name"] == "Himalayas"
    assert himalayas_job["company"] == "Acme"
    assert himalayas_job["remote_eligibility"] == "worldwide"
    assert himalayas_job["priority_score"] == 0.35

    jobicy_job = by_title["Junior Frontend Developer"]
    assert jobicy_job["source_name"] == "Jobicy"
    assert jobicy_job["company"] == "Beta Corp"
    assert jobicy_job["remote_eligibility"] == "pakistan_eligible"

    wwr_job = by_title["Software Engineering Intern"]
    assert wwr_job["source_name"] == "We Work Remotely"
    assert wwr_job["company"] == "Gamma Inc"
    assert wwr_job["remote_eligibility"] == "worldwide"
    assert wwr_job["priority_score"] == 0.35


def test_discovery_endpoint_one_source_failure_does_not_abort_run(client, db_session):
    fake_client = FakeAsyncClient(
        {
            "boards-api.greenhouse.io/v1/boards/gitlab": FakeResponse(
                200, {"jobs": [GH_JOB_MATCHING]}
            ),
            "boards-api.greenhouse.io/v1/boards/coinbase": FakeResponse(200, {"jobs": []}),
            "boards-api.greenhouse.io/v1/boards/airtable": FakeResponse(200, {"jobs": []}),
            "api.lever.co/v0/postings/angellist": FakeResponse(200, []),
            "himalayas.app": FakeResponse(503),  # simulated source failure
            "jobicy.com": FakeResponse(200, {"jobs": [], "hasMore": False}),
            "weworkremotely.com": FakeResponse(200, text=EMPTY_WWR_RSS),
        }
    )
    app.dependency_overrides[get_http_client] = _override_http_client(fake_client)
    try:
        res = client.post("/discovery/run")
    finally:
        app.dependency_overrides.pop(get_http_client, None)

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "succeeded"  # one source failing never aborts the run
    by_source = {s["source"]: s for s in body["sources"]}
    assert by_source["Himalayas"]["status"] == "failed"
    assert by_source["GitLab"]["created"] == 1  # other sources still succeed
