"""Free, SMTP-based email notifications (Phase 8 Part A).

Investigated options before building this: a paid push/SMS service was
ruled out immediately (no paid dependency allowed). A real desktop/
browser push notification needs either a persistent client connection
or a push-notification service (e.g. a service worker + Web Push) that
this single-process, no-persistent-frontend-connection architecture
doesn't have - implementing that reliably was judged out of scope for
this MVP and is documented as a known limitation in the final report.
Email via plain SMTP is free with providers that offer it (e.g. Gmail
with an app password), needs no SDK (smtplib is in the Python standard
library), and the user already provides their own account - nothing
here is a mandatory paid service, and notifications are entirely off
by default.
"""

import logging
import smtplib
from email.mime.text import MIMEText

from app.config import settings

logger = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(
        settings.notifications_enabled
        and settings.smtp_host
        and settings.notification_from_address
        and settings.notification_to_address
    )


def send_email(subject: str, body: str) -> bool:
    """Returns True on success, False on any failure - this must never
    raise, since a notification failure must never break discovery."""
    if not is_configured():
        return False

    message = MIMEText(body, "plain", "utf-8")
    message["Subject"] = subject
    message["From"] = settings.notification_from_address
    message["To"] = settings.notification_to_address

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message)
        return True
    except (smtplib.SMTPException, OSError) as exc:
        logger.warning("Failed to send notification email: %s", exc)
        return False
