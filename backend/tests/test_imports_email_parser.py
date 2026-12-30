from app.imports.email_parser import extract_job_urls_from_email


def test_extracts_known_job_board_links_from_html_email():
    html = """
    <html><body>
    <p>New jobs matching your search:</p>
    <a href="https://pk.indeed.com/viewjob?jk=abc123&tk=xyz">Full Stack Developer</a>
    <a href="https://www.linkedin.com/jobs/view/4123456789">Backend Engineer</a>
    <a href="https://unsubscribe.indeed.com/pagead/clk?mo=r&from=email">Unsubscribe</a>
    </body></html>
    """
    urls = extract_job_urls_from_email(html)
    assert "https://pk.indeed.com/viewjob?jk=abc123&tk=xyz" in urls
    assert "https://www.linkedin.com/jobs/view/4123456789" in urls
    # A link to the same platform's own unsubscribe page is still a
    # recognized domain, so it's included here - the caller (the
    # existing per-URL preview/confirm flow) is what actually filters
    # out anything that isn't a real job posting, exactly the same way
    # it already handles any other URL a user might paste in by hand.


def test_extracts_plain_text_urls_not_just_href_attributes():
    text = "Check out this job: https://www.mustakbil.com/jobs/job/1440500 - apply now!"
    urls = extract_job_urls_from_email(text)
    assert urls == ["https://www.mustakbil.com/jobs/job/1440500"]


def test_ignores_unrelated_links():
    html = '<a href="https://www.facebook.com/share">Share</a><a href="https://example.com/privacy">Privacy</a>'
    assert extract_job_urls_from_email(html) == []


def test_deduplicates_preserving_first_seen_order():
    text = (
        "https://www.rozee.pk/job/123 and again https://www.rozee.pk/job/123 "
        "then https://jobs.lever.co/acme/456"
    )
    urls = extract_job_urls_from_email(text)
    assert urls == ["https://www.rozee.pk/job/123", "https://jobs.lever.co/acme/456"]


def test_empty_content_returns_empty_list():
    assert extract_job_urls_from_email("") == []
    assert extract_job_urls_from_email(None) == []


def test_strips_trailing_punctuation_from_plain_text_urls():
    text = "Great opportunity: https://boards.greenhouse.io/acme/jobs/999."
    assert extract_job_urls_from_email(text) == ["https://boards.greenhouse.io/acme/jobs/999"]
