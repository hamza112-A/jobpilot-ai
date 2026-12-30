"""Unit tests for app.imports.fetcher - pure/async functions, fake
HTTP client only, no real network."""

import asyncio

import httpx

from app.imports.fetcher import extract_job_preview, fetch_job_preview
from tests.fakes import FakeAsyncClient, FakeResponse

_JOB_POSTING_HTML = """
<html><head>
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "JobPosting",
  "title": "Backend Engineer",
  "description": "<p>Build <b>great</b> APIs.</p>",
  "datePosted": "2026-12-01",
  "employmentType": "FULL_TIME",
  "hiringOrganization": {"@type": "Organization", "name": "Acme Pakistan"},
  "jobLocation": {
    "@type": "Place",
    "address": {
      "@type": "PostalAddress",
      "addressLocality": "Lahore",
      "addressCountry": "Pakistan"
    }
  },
  "url": "https://example.test/jobs/1"
}
</script>
</head><body>Backend Engineer at Acme Pakistan</body></html>
"""

_OPEN_GRAPH_HTML = """
<html><head>
<meta property="og:title" content="Frontend Developer" />
<meta property="og:description" content="Join our small team." />
<meta property="og:site_name" content="Beta Co" />
</head><body>No JSON-LD here.</body></html>
"""

_NO_SIGNAL_HTML = "<html><head><title>Careers</title></head><body>Nothing useful here.</body></html>"


def test_extract_job_preview_reads_json_ld_job_posting():
    preview = extract_job_preview(_JOB_POSTING_HTML, "https://example.test/jobs/1")
    assert preview.fetch_succeeded is True
    assert preview.extraction_method == "json_ld"
    assert preview.title == "Backend Engineer"
    assert preview.company == "Acme Pakistan"
    assert "great" in preview.description
    assert "<b>" not in preview.description
    assert preview.location == "Lahore, Pakistan"
    assert preview.posted_at is not None
    assert preview.posted_at.year == 2026


def test_extract_job_preview_falls_back_to_open_graph():
    preview = extract_job_preview(_OPEN_GRAPH_HTML, "https://example.test/jobs/2")
    assert preview.extraction_method == "open_graph"
    assert preview.title == "Frontend Developer"
    assert preview.company == "Beta Co"
    assert preview.description == "Join our small team."


def test_extract_job_preview_no_signal_found():
    preview = extract_job_preview(_NO_SIGNAL_HTML, "https://example.test/jobs/3")
    assert preview.extraction_method is None
    assert preview.title is None
    assert preview.application_url == "https://example.test/jobs/3"


def test_fetch_job_preview_rejects_invalid_url():
    client = FakeAsyncClient({})
    preview = asyncio.run(fetch_job_preview(client, "not-a-url"))
    assert preview.fetch_succeeded is False
    assert preview.blocked_reason == "invalid_url"


def test_fetch_job_preview_respects_robots_disallow():
    client = FakeAsyncClient(
        {
            "example.test/robots.txt": FakeResponse(200, text="User-agent: *\nDisallow: /jobs/"),
        }
    )
    preview = asyncio.run(fetch_job_preview(client, "https://example.test/jobs/1"))
    assert preview.fetch_succeeded is False
    assert preview.blocked_reason == "robots_disallowed"


def test_fetch_job_preview_allows_when_robots_missing():
    client = FakeAsyncClient(
        {
            "example.test/robots.txt": FakeResponse(404),
            "example.test/jobs/1": FakeResponse(200, text=_JOB_POSTING_HTML, headers={"content-type": "text/html"}),
        }
    )
    preview = asyncio.run(fetch_job_preview(client, "https://example.test/jobs/1"))
    assert preview.fetch_succeeded is True
    assert preview.title == "Backend Engineer"


def test_fetch_job_preview_handles_http_error():
    client = FakeAsyncClient(
        {
            "example.test/robots.txt": FakeResponse(404),
            "example.test/jobs/missing": FakeResponse(404),
        }
    )
    preview = asyncio.run(fetch_job_preview(client, "https://example.test/jobs/missing"))
    assert preview.fetch_succeeded is False
    assert preview.blocked_reason == "http_error"


def test_fetch_job_preview_handles_non_html_content():
    client = FakeAsyncClient(
        {
            "example.test/robots.txt": FakeResponse(404),
            "example.test/data.json": FakeResponse(200, text="{}", headers={"content-type": "application/json"}),
        }
    )
    preview = asyncio.run(fetch_job_preview(client, "https://example.test/data.json"))
    assert preview.fetch_succeeded is False
    assert preview.blocked_reason == "non_html_content"


def test_fetch_job_preview_handles_network_error():
    client = FakeAsyncClient(
        {
            "example.test/robots.txt": FakeResponse(404),
            "example.test/jobs/1": httpx.ConnectError("boom"),
        }
    )
    preview = asyncio.run(fetch_job_preview(client, "https://example.test/jobs/1"))
    assert preview.fetch_succeeded is False
    assert preview.blocked_reason == "network_error"
