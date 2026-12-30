"""Tests for app.notifications.email - the SMTP sending layer itself,
isolated from the digest-building logic in test_notifications.py."""

import pytest

from app.config import settings
from app.notifications import email as email_module


class _FakeSMTP:
    sent_messages: list = []
    raise_on_connect = False

    def __init__(self, host, port, timeout=None):
        if _FakeSMTP.raise_on_connect:
            raise OSError("connection refused")
        self.host = host
        self.port = port

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def starttls(self):
        pass

    def login(self, username, password):
        pass

    def send_message(self, message):
        _FakeSMTP.sent_messages.append(message)


@pytest.fixture(autouse=True)
def _reset_fake_smtp():
    _FakeSMTP.sent_messages = []
    _FakeSMTP.raise_on_connect = False
    yield


def _configure(monkeypatch, **overrides):
    defaults = dict(
        notifications_enabled=True,
        smtp_host="smtp.example.test",
        smtp_port=587,
        smtp_username=None,
        smtp_password=None,
        smtp_use_tls=True,
        notification_from_address="bot@example.test",
        notification_to_address="me@example.test",
    )
    defaults.update(overrides)
    for key, value in defaults.items():
        monkeypatch.setattr(settings, key, value)


def test_is_configured_false_when_disabled(monkeypatch):
    _configure(monkeypatch, notifications_enabled=False)
    assert email_module.is_configured() is False


def test_is_configured_false_when_smtp_host_missing(monkeypatch):
    _configure(monkeypatch, smtp_host=None)
    assert email_module.is_configured() is False


def test_is_configured_true_when_fully_set(monkeypatch):
    _configure(monkeypatch)
    assert email_module.is_configured() is True


def test_send_email_returns_false_when_not_configured(monkeypatch):
    _configure(monkeypatch, notifications_enabled=False)
    assert email_module.send_email("subject", "body") is False


def test_send_email_success(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setattr(email_module.smtplib, "SMTP", _FakeSMTP)
    assert email_module.send_email("Test subject", "Test body") is True
    assert len(_FakeSMTP.sent_messages) == 1
    assert _FakeSMTP.sent_messages[0]["Subject"] == "Test subject"


def test_send_email_returns_false_on_connection_failure(monkeypatch):
    _configure(monkeypatch)
    _FakeSMTP.raise_on_connect = True
    monkeypatch.setattr(email_module.smtplib, "SMTP", _FakeSMTP)
    assert email_module.send_email("subject", "body") is False
