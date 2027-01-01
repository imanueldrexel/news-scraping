#!/usr/bin/env python3
"""OPS-84 (#668): SMTP / Resend email delivery adapter for the scheduled newsletter.

Gated by environment variables (read at call time so tests can monkeypatch):
- NEWSLETTER_EMAIL_ENABLED=0|1   (default: 0)
- NEWSLETTER_EMAIL_TO            comma-separated recipient addresses
- NEWSLETTER_EMAIL_FROM          sender address (falls back to SMTP_FROM / SMTP_USER)
- RESEND_API_KEY                 when set, sends via Resend HTTP API
- SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASSWORD / SMTP_USE_TLS / SMTP_USE_SSL
                                 fallback SMTP transport when RESEND_API_KEY is unset

Never raises into callers: returns True on success, False on disabled/unconfigured/error.
"""
import logging
import os
import smtplib
import sys
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import List, Optional, Sequence

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(REPO_ROOT, ".env"))
except Exception:
    pass

import requests

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

RESEND_ENDPOINT = "https://api.resend.com/emails"
EMAIL_TIMEOUT_S = 15


def is_enabled() -> bool:
    return os.getenv("NEWSLETTER_EMAIL_ENABLED", "0").strip().lower() in ("1", "true", "yes")


def _recipients(to_addrs: Optional[Sequence[str]] = None) -> List[str]:
    if to_addrs is not None:
        return [a.strip() for a in to_addrs if a and a.strip()]
    raw = os.getenv("NEWSLETTER_EMAIL_TO", "")
    return [a.strip() for a in raw.split(",") if a.strip()]


def _sender() -> str:
    return (
        os.getenv("NEWSLETTER_EMAIL_FROM", "").strip()
        or os.getenv("SMTP_FROM", "").strip()
        or os.getenv("SMTP_USER", "").strip()
        or "newsletter@localhost"
    )


def redact(text) -> str:
    out = str(text)
    for key in ("RESEND_API_KEY", "SMTP_PASSWORD"):
        secret = os.getenv(key, "").strip()
        if secret:
            out = out.replace(secret, "<redacted>")
    return out


def _send_via_resend(
    api_key: str,
    sender: str,
    recipients: List[str],
    subject: str,
    html_body: str,
    text_body: str,
) -> bool:
    payload = {
        "from": sender,
        "to": recipients,
        "subject": subject,
        "html": html_body,
    }
    if text_body:
        payload["text"] = text_body
    try:
        resp = requests.post(
            RESEND_ENDPOINT,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=EMAIL_TIMEOUT_S,
        )
    except Exception as e:  # noqa: BLE001
        logger.error("Resend email failed: %s: %s", type(e).__name__, redact(e))
        return False
    if 200 <= resp.status_code < 300:
        logger.info("Email sent via Resend to %d recipient(s)", len(recipients))
        return True
    logger.error("Resend API returned %s: %s", resp.status_code, redact(resp.text[:300]))
    return False


def _send_via_smtp(
    sender: str,
    recipients: List[str],
    subject: str,
    html_body: str,
    text_body: str,
) -> bool:
    host = os.getenv("SMTP_HOST", "").strip()
    if not host:
        logger.error("Neither RESEND_API_KEY nor SMTP_HOST is set -- email not sent")
        return False
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    use_ssl = os.getenv("SMTP_USE_SSL", "0").strip().lower() in ("1", "true", "yes") or port == 465
    use_tls = os.getenv("SMTP_USE_TLS", "1").strip().lower() in ("1", "true", "yes")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    if text_body:
        msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        smtp_cls = smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
        with smtp_cls(host, port, timeout=EMAIL_TIMEOUT_S) as client:
            if not use_ssl and use_tls:
                client.starttls()
            if user:
                client.login(user, password)
            client.sendmail(sender, recipients, msg.as_string())
        logger.info("Email sent via SMTP (%s:%d) to %d recipient(s)", host, port, len(recipients))
        return True
    except Exception as e:  # noqa: BLE001
        logger.error("SMTP email failed: %s: %s", type(e).__name__, redact(e))
        return False


def send_email(
    subject: str,
    html_body: str,
    text_body: str = "",
    to_addrs: Optional[Sequence[str]] = None,
) -> bool:
    """Send an HTML email when NEWSLETTER_EMAIL_ENABLED=1. Never raises."""
    if not is_enabled():
        logger.info("NEWSLETTER_EMAIL_ENABLED is off -- email skipped")
        return False
    recipients = _recipients(to_addrs)
    if not recipients:
        logger.error("NEWSLETTER_EMAIL_TO not set -- email not sent")
        return False
    sender = _sender()
    resend_key = os.getenv("RESEND_API_KEY", "").strip()
    if resend_key:
        return _send_via_resend(resend_key, sender, recipients, subject, html_body, text_body)
    return _send_via_smtp(sender, recipients, subject, html_body, text_body)
