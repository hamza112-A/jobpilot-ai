from app.dependencies import get_http_client
from app.main import app
from tests.fakes import FakeAsyncClient, FakeResponse

_JOB_POSTING_HTML = """
<html><head>
<script type="application/ld+json">
{"@type": "JobPosting", "title": "Backend Engineer", "description": "Build APIs.",
 "hiringOrganization": {"name": "Acme"}}
</script>
</head><body></body></html>
"""


def _override_http_client(fake_client: FakeAsyncClient):
    async def _dependency():
        yield fake_client

    return _dependency


def test_preview_import_returns_extracted_fields(client):
    fake_client = FakeAsyncClient(
        {
            "example.test/robots.txt": FakeResponse(404),
            "example.test/jobs/1": FakeResponse(200, text=_JOB_POSTING_HTML, headers={"content-type": "text/html"}),
        }
    )
    app.dependency_overrides[get_http_client] = _override_http_client(fake_client)
    try:
        res = client.post("/jobs/import/preview", json={"url": "https://example.test/jobs/1"})
    finally:
        app.dependency_overrides.pop(get_http_client, None)

    assert res.status_code == 200
    body = res.json()
    assert body["fetch_succeeded"] is True
    assert body["title"] == "Backend Engineer"
    assert body["company"] == "Acme"


def test_preview_import_reports_blocked_reason_without_raising(client):
    fake_client = FakeAsyncClient({"example.test/robots.txt": FakeResponse(200, text="User-agent: *\nDisallow: /")})
    app.dependency_overrides[get_http_client] = _override_http_client(fake_client)
    try:
        res = client.post("/jobs/import/preview", json={"url": "https://example.test/jobs/1"})
    finally:
        app.dependency_overrides.pop(get_http_client, None)

    assert res.status_code == 200
    body = res.json()
    assert body["fetch_succeeded"] is False
    assert body["blocked_reason"] == "robots_disallowed"


def test_confirm_import_saves_job_and_marks_it_manual(client):
    res = client.post(
        "/jobs/import/confirm",
        json={
            "url": "https://example.test/jobs/1",
            "title": "Backend Engineer",
            "company": "Acme",
            "location": "Lahore, Pakistan",
            "description": "Build APIs.",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["title"] == "Backend Engineer"
    assert body["is_manual_import"] is True
    assert body["source_name"] == "Manual Import"


def test_confirm_import_requires_title(client):
    res = client.post("/jobs/import/confirm", json={"url": "https://example.test/jobs/1", "title": "  "})
    assert res.status_code == 422


def test_confirm_import_rejects_duplicate_url(client):
    payload = {"url": "https://example.test/jobs/1", "title": "Backend Engineer"}
    first = client.post("/jobs/import/confirm", json=payload)
    assert first.status_code == 200

    second = client.post("/jobs/import/confirm", json=payload)
    assert second.status_code == 409
    assert "existing_job_id" in second.json()["detail"]


def test_list_jobs_includes_manually_imported_job(client):
    client.post(
        "/jobs/import/confirm",
        json={"url": "https://example.test/jobs/1", "title": "Backend Engineer"},
    )
    res = client.get("/jobs", params={"freshness": "all"})
    items = res.json()["items"]
    assert len(items) == 1
    assert items[0]["is_manual_import"] is True
