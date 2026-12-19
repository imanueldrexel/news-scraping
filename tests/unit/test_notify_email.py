"""Focused unit tests for scripts/notify_email.py (OPS-84 #668). All transports mocked."""
import importlib.util
import os
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(REPO_ROOT, "scripts", "notify_email.py")


@pytest.fixture
def mod():
    spec = importlib.util.spec_from_file_location("notify_email_unit", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_disabled_returns_false_without_network(mod, monkeypatch):
    monkeypatch.setenv("NEWSLETTER_EMAIL_ENABLED", "0")
    monkeypatch.setattr(mod.requests, "post", lambda *a, **kw: pytest.fail("network called while disabled"))
    assert mod.send_email("Subj", "<p>Hi</p>") is False


def test_missing_recipients_returns_false(mod, monkeypatch):
    monkeypatch.setenv("NEWSLETTER_EMAIL_ENABLED", "1")
    monkeypatch.delenv("NEWSLETTER_EMAIL_TO", raising=False)
    assert mod.send_email("Subj", "<p>Hi</p>") is False


def test_resend_transport_success_and_error_redaction(mod, monkeypatch, caplog):
    monkeypatch.setenv("NEWSLETTER_EMAIL_ENABLED", "1")
    monkeypatch.setenv("NEWSLETTER_EMAIL_TO", "a@example.com, b@example.com")
    monkeypatch.setenv("NEWSLETTER_EMAIL_FROM", "news@example.com")
    monkeypatch.setenv("RESEND_API_KEY", "re_secret_12345")

    captured = []

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.append((url, headers, json, timeout))
        return SimpleNamespace(status_code=200, text='{"id":"1"}')

    monkeypatch.setattr(mod.requests, "post", fake_post)
    assert mod.send_email("Daily", "<h1>Hi</h1>", text_body="Hi") is True
    assert len(captured) == 1
    assert captured[0][2]["to"] == ["a@example.com", "b@example.com"]
    assert captured[0][1]["Authorization"] == "Bearer re_secret_12345"

    # Failure redacts secret key
    monkeypatch.setattr(
        mod.requests,
        "post",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("bad key re_secret_12345")),
    )
    assert mod.send_email("Daily", "<h1>Hi</h1>") is False
    assert "re_secret_12345" not in caplog.text
    assert "<redacted>" in caplog.text


def test_smtp_transport_success_and_failure(mod, monkeypatch):
    monkeypatch.setenv("NEWSLETTER_EMAIL_ENABLED", "1")
    monkeypatch.setenv("NEWSLETTER_EMAIL_TO", "reader@example.com")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "bot@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "supersecret")
    monkeypatch.setenv("SMTP_USE_TLS", "1")
    monkeypatch.setenv("SMTP_USE_SSL", "0")

    client = MagicMock()
    client.__enter__.return_value = client
    client.__exit__.return_value = False
    smtp_ctor = MagicMock(return_value=client)
    monkeypatch.setattr(mod.smtplib, "SMTP", smtp_ctor)

    assert mod.send_email("Daily", "<h1>Hi</h1>", text_body="Hi") is True
    smtp_ctor.assert_called_once_with("smtp.example.com", 587, timeout=mod.EMAIL_TIMEOUT_S)
    client.starttls.assert_called_once()
    client.login.assert_called_once_with("bot@example.com", "supersecret")
    client.sendmail.assert_called_once()

    # Transport error returns False without raising
    smtp_ctor.side_effect = OSError("connection refused")
    assert mod.send_email("Daily", "<h1>Hi</h1>") is False
