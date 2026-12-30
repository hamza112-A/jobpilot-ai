"""Optional IMAP polling for job-alert emails (Part B.4).

Off by default: see app.config's imap_* settings. Mirrors
app.notifications.email's SMTP pattern (not configured -> is_configured()
is False -> every public function here is a safe no-op) and the same
"must never raise" rule a background/manual-trigger caller can rely on.

The connection itself (`_connect`) is the only part of this module that
needs real IMAP credentials, so it is the only part that cannot be unit
tested against a live server in this project. Everything else -
`_extract_body` and `fetch_recent_email_urls` - takes an already-
connected, duck-typed IMAP client (only `.select`/`.search`/`.fetch`
are used) and is fully testable with a fake one, the same approach this
project already uses for httpx in tests.fakes.FakeAsyncClient.
"""

import email as email_module
import imaplib
import logging

from app.config import settings
from app.imports.email_parser import extract_job_urls_from_email

logger = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(settings.imap_host and settings.imap_username and settings.imap_password)


def _extract_body(message: email_module.message.Message) -> str:
    """Concatenates every text/plain and text/html part - a job-alert
    email's links can be in either, and some clients send both as
    alternative parts for the same content."""
    parts: list[str] = []
    if message.is_multipart():
        for part in message.walk():
            content_type = part.get_content_type()
            if content_type in ("text/plain", "text/html"):
                try:
                    payload = part.get_payload(decode=True)
                except Exception:  # noqa: BLE001 - a single malformed part must not lose the rest
                    continue
                if payload is not None:
                    charset = part.get_content_charset() or "utf-8"
                    parts.append(payload.decode(charset, errors="replace"))
    else:
        payload = message.get_payload(decode=True)
        if payload is not None:
            charset = message.get_content_charset() or "utf-8"
            parts.append(payload.decode(charset, errors="replace"))
    return "\n".join(parts)


def fetch_recent_email_urls(conn, folder: str, limit: int = 20) -> list[dict]:
    """Returns the `limit` most recent messages in `folder` as
    {"subject": str, "urls": [str, ...]} dicts, newest first. Uses
    BODY.PEEK[] (not BODY[]/RFC822) so reading a message for its links
    never marks it as read in the user's own mail client - this is a
    read-only, non-destructive scan, not a replacement for the user's
    inbox."""
    typ, _ = conn.select(folder, readonly=True)
    if typ != "OK":
        raise RuntimeError(f"Could not select IMAP folder {folder!r}")

    typ, data = conn.search(None, "ALL")
    if typ != "OK":
        raise RuntimeError("IMAP search failed")

    message_numbers = data[0].split() if data and data[0] else []
    recent_numbers = message_numbers[-limit:] if limit else message_numbers
    recent_numbers.reverse()  # newest first

    results: list[dict] = []
    for num in recent_numbers:
        typ, msg_data = conn.fetch(num, "(BODY.PEEK[])")
        if typ != "OK" or not msg_data or not msg_data[0]:
            continue
        raw = msg_data[0][1]
        message = email_module.message_from_bytes(raw)
        subject = message.get("Subject", "(no subject)")
        body = _extract_body(message)
        urls = extract_job_urls_from_email(body)
        if urls:
            results.append({"subject": subject, "urls": urls})
    return results


def poll_email_for_job_urls(limit: int = 20) -> list[dict]:
    """The real entry point: connects with the configured credentials,
    polls, and always disconnects - never raises. Returns [] both when
    not configured and when the connection/poll itself fails (logged,
    not surfaced as an error to the caller, exactly like
    notifications.email.send_email's own failure handling)."""
    if not is_configured():
        return []

    conn = None
    try:
        conn = imaplib.IMAP4_SSL(settings.imap_host, settings.imap_port, timeout=15)
        conn.login(settings.imap_username, settings.imap_password)
        return fetch_recent_email_urls(conn, settings.imap_folder)
    except (imaplib.IMAP4.error, OSError, RuntimeError) as exc:
        logger.warning("Email ingestion poll failed: %s", exc)
        return []
    finally:
        if conn is not None:
            try:
                conn.logout()
            except Exception:  # noqa: BLE001 - cleanup must never mask or raise over the real result
                pass
