import email
from email.message import EmailMessage

from app.imports.email_poller import _extract_body, fetch_recent_email_urls, is_configured


class _FakeImapConn:
    """Duck-typed stand-in for imaplib.IMAP4_SSL - fetch_recent_email_urls
    only ever calls .select/.search/.fetch, the same minimal-surface
    fake approach this project already uses for httpx (see
    tests.fakes.FakeAsyncClient)."""

    def __init__(self, raw_messages: list[bytes]):
        self._raw_messages = raw_messages

    def select(self, folder, readonly=False):
        return "OK", [b""]

    def search(self, charset, criteria):
        numbers = b" ".join(str(i + 1).encode() for i in range(len(self._raw_messages)))
        return "OK", [numbers]

    def fetch(self, num, parts):
        index = int(num) - 1
        return "OK", [(b"1 (BODY[])", self._raw_messages[index])]


def _make_raw_email(subject: str, body: str) -> bytes:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = "alerts@indeed.com"
    message.set_content(body)
    return message.as_bytes()


def test_is_configured_false_when_nothing_set(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "imap_host", None)
    assert is_configured() is False


def test_is_configured_true_when_fully_set(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "imap_host", "imap.gmail.com")
    monkeypatch.setattr(settings, "imap_username", "me@gmail.com")
    monkeypatch.setattr(settings, "imap_password", "app-password")
    assert is_configured() is True


def test_extract_body_reads_plain_text_part():
    message = email.message_from_bytes(_make_raw_email("New jobs", "See https://pk.indeed.com/viewjob?jk=1"))
    body = _extract_body(message)
    assert "https://pk.indeed.com/viewjob?jk=1" in body


def test_fetch_recent_email_urls_finds_job_links_newest_first():
    raw_messages = [
        _make_raw_email("Older alert", "No links here, just text."),
        _make_raw_email("Newer alert", "Job: https://jobs.lever.co/acme/123"),
    ]
    conn = _FakeImapConn(raw_messages)

    results = fetch_recent_email_urls(conn, "INBOX", limit=20)

    assert len(results) == 1
    assert results[0]["subject"] == "Newer alert"
    assert results[0]["urls"] == ["https://jobs.lever.co/acme/123"]


def test_fetch_recent_email_urls_skips_messages_with_no_known_links():
    raw_messages = [_make_raw_email("Newsletter", "Nothing job-related here.")]
    conn = _FakeImapConn(raw_messages)

    results = fetch_recent_email_urls(conn, "INBOX", limit=20)

    assert results == []


def test_fetch_recent_email_urls_respects_limit():
    raw_messages = [
        _make_raw_email(f"Alert {i}", f"https://www.rozee.pk/job/{i}") for i in range(5)
    ]
    conn = _FakeImapConn(raw_messages)

    results = fetch_recent_email_urls(conn, "INBOX", limit=2)

    assert len(results) == 2
    # Newest first: messages 5 and 4 (1-indexed as fetched), not 1 and 2.
    assert results[0]["subject"] == "Alert 4"
    assert results[1]["subject"] == "Alert 3"
