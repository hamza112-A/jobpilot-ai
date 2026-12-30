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
    assert by_name["GitLab"]["jobs_matched"] == 0
    assert by_name["GitLab"]["jobs_rejected_role"] == 0
    assert by_name["GitLab"]["jobs_rejected_level"] == 0
    assert by_name["GitLab"]["jobs_rejected_location"] == 0
    assert by_name["GitLab"]["last_error"] is None
    assert by_name["GitLab"]["last_attempted_at"] is not None
    assert by_name["GitLab"]["last_successful_at"] is not None


def test_scheduler_status_reports_rejection_breakdown_and_last_error(db_session, monkeypatch, client):
    from app.discovery import service as discovery_service
    from app.discovery.eligibility import RemoteEligibility
    from app.models import TriggeredBy
    from app.sources.base import RawJobPosting
    import asyncio

    class _FakeAdapter:
        async def fetch(self, http_client):
            return [
                RawJobPosting(
                    external_id="a",
                    title="Marketing Manager",
                    company="Acme",
                    location="Remote",
                    description=None,
                    url="https://example.test/jobs/a",
                    posted_at=None,
                    eligibility=RemoteEligibility.worldwide,
                )
            ]

    monkeypatch.setattr(
        discovery_service,
        "CONFIGURED_SOURCES",
        [{"name": "Diag Test Co", "provider": "greenhouse", "identifier": "diag-test"}],
    )
    monkeypatch.setattr(discovery_service, "get_adapter", lambda *a, **k: _FakeAdapter())

    from tests.fakes import FakeAsyncClient

    asyncio.run(discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual))

    res = client.get("/scheduler/status")
    by_name = {s["source_name"]: s for s in res.json()["sources"]}
    assert by_name["Diag Test Co"]["jobs_fetched"] == 1
    assert by_name["Diag Test Co"]["jobs_matched"] == 0
    assert by_name["Diag Test Co"]["jobs_rejected_role"] == 1

    breakdown = by_name["Diag Test Co"]["classification_breakdown"]
    assert breakdown["role_matched"] == 0
    assert breakdown["sample_rejected"][0]["title"] == "Marketing Manager"
    assert breakdown["sample_rejected"][0]["reason"] == "no_role_match"
