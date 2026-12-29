from app.dependencies import get_http_client
from app.main import app
from tests.fakes import FakeAsyncClient, FakeResponse


def test_scheduler_status_with_no_discovery_yet(client):
    res = client.get("/scheduler/status")

    assert res.status_code == 200
    body = res.json()
    # The test suite disables the real scheduler (SCHEDULER_ENABLED=false
    # in conftest.py), so this process never owns it.
    assert body["scheduler_active"] is False
    assert body["next_run_at"] is None
    assert body["interval_hours"] == 6
    assert body["last_discovery_run"] is None
    assert body["sources"] == []


def test_scheduler_status_reflects_last_discovery_run_and_source_health(client, db_session):
    async def _dependency():
        yield FakeAsyncClient(
            {
                "boards-api.greenhouse.io/v1/boards/gitlab": FakeResponse(200, {"jobs": []}),
                "boards-api.greenhouse.io/v1/boards/coinbase": FakeResponse(200, {"jobs": []}),
                "boards-api.greenhouse.io/v1/boards/airtable": FakeResponse(200, {"jobs": []}),
                "api.lever.co/v0/postings/angellist": FakeResponse(200, []),
                "himalayas.app": FakeResponse(200, {"jobs": [], "nextCursor": None}),
                "jobicy.com": FakeResponse(200, {"jobs": [], "hasMore": False}),
                "weworkremotely.com": FakeResponse(
                    200, text='<?xml version="1.0"?><rss><channel></channel></rss>'
                ),
            }
        )

    app.dependency_overrides[get_http_client] = _dependency
    try:
        client.post("/discovery/run")
    finally:
        app.dependency_overrides.pop(get_http_client, None)

    res = client.get("/scheduler/status")
    body = res.json()

    assert body["last_discovery_run"]["status"] == "succeeded"
    assert body["last_discovery_run"]["triggered_by"] == "manual"

    by_name = {s["source_name"]: s for s in body["sources"]}
    assert by_name["GitLab"]["last_status"] == "succeeded"
    assert by_name["GitLab"]["jobs_fetched"] == 0
    assert by_name["GitLab"]["last_attempted_at"] is not None
    assert by_name["GitLab"]["last_successful_at"] is not None
