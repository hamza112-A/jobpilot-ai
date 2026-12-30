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


def test_extract_email_urls_finds_known_job_links(client):
    html = '<a href="https://pk.indeed.com/viewjob?jk=1">Job</a><a href="https://example.com/x">Not a job</a>'
    res = client.post("/jobs/import/email/extract-urls", json={"content": html})
    assert res.status_code == 200
    assert res.json()["urls"] == ["https://pk.indeed.com/viewjob?jk=1"]


def test_extract_email_urls_empty_content_returns_empty_list(client):
    res = client.post("/jobs/import/email/extract-urls", json={"content": ""})
    assert res.status_code == 200
    assert res.json()["urls"] == []


def test_poll_email_reports_not_configured_without_imap_settings(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "imap_host", None)
    res = client.post("/jobs/import/email/poll")
    assert res.status_code == 200
    body = res.json()
    assert body["configured"] is False
    assert body["messages"] == []


def test_poll_email_returns_messages_when_configured(client, monkeypatch):
    from app.config import settings
    from app.routers import imports as imports_router

    monkeypatch.setattr(settings, "imap_host", "imap.gmail.com")
    monkeypatch.setattr(settings, "imap_username", "me@gmail.com")
    monkeypatch.setattr(settings, "imap_password", "app-password")
    monkeypatch.setattr(
        imports_router,
        "poll_email_for_job_urls",
        lambda limit=20: [{"subject": "New jobs", "urls": ["https://www.rozee.pk/job/1"]}],
    )

    res = client.post("/jobs/import/email/poll")

    assert res.status_code == 200
    body = res.json()
    assert body["configured"] is True
    assert body["messages"] == [{"subject": "New jobs", "urls": ["https://www.rozee.pk/job/1"]}]
