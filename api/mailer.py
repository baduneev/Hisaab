"""Outgoing email for account messages (password reset and its confirmation).

MAIL_BACKEND chooses how messages leave:
  console  writes the message to the API log; development only, nothing is sent.
  resend   sends through Resend's HTTP API (RESEND_API_KEY). The production choice.
  smtp     sends through any provider's SMTP relay, using STARTTLS on port 587 by default.
Tests pass an outbox list instead, and every message is appended to it.

Sending runs after the HTTP response (a background task), so a slow or failing provider
never delays the page or reveals whether an account exists. Failures are logged.
"""
import html
import logging
import re
import smtplib
import time
import uuid
from email.message import EmailMessage

import httpx

from .config import settings

logger = logging.getLogger("hisaab.mail")
RESEND_URL = "https://api.resend.com/emails"
RETRY_DELAYS = (1, 3)  # seconds before the second and third attempt on 429 or 5xx


def as_html(body: str) -> str:
    """Plain-text body as simple HTML: one paragraph per blank-line block, links clickable."""
    paragraphs = []
    for block in body.split("\n\n"):
        text = html.escape(block).replace("\n", "<br>")
        text = re.sub(r"(https?://[^\s<]+)", r'<a href="\1" style="color:#1f5f41;font-weight:600">\1</a>', text)
        paragraphs.append(f'<p style="margin:0 0 16px">{text}</p>')
    return ('<div style="font-family:Segoe UI,Helvetica,Arial,sans-serif;font-size:15px;line-height:1.6;'
            f'color:#163a2b;max-width:520px">{"".join(paragraphs)}</div>')


def send_resend(to: str, subject: str, body: str, transport: httpx.BaseTransport | None = None, sleep=time.sleep) -> None:
    payload = {"from": settings.mail_from, "to": [to], "subject": subject, "text": body, "html": as_html(body)}
    # One key for every attempt, so a retry after a lost response can't send the email twice.
    headers = {"Authorization": f"Bearer {settings.resend_api_key}", "Idempotency-Key": str(uuid.uuid4())}
    with httpx.Client(timeout=15, transport=transport) as client:
        for attempt in range(len(RETRY_DELAYS) + 1):
            try:
                response = client.post(RESEND_URL, json=payload, headers=headers)
            except httpx.TransportError as error:
                response, failure = None, repr(error)
            else:
                if response.status_code < 300:
                    logger.info("email_sent provider=resend id=%s subject=%r", response.json().get("id"), subject)
                    return
                failure = f"status={response.status_code} body={response.text[:300]}"
            retryable = response is None or response.status_code == 429 or response.status_code >= 500
            if not retryable or attempt == len(RETRY_DELAYS):
                raise RuntimeError(f"Resend refused the email: {failure}")
            sleep(RETRY_DELAYS[attempt])


def send_smtp(to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings.mail_from, to, subject
    message.set_content(body)
    message.add_alternative(as_html(body), subtype="html")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


def send_email(to: str, subject: str, body: str, outbox: list | None = None) -> None:
    if outbox is not None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = settings.mail_from, to, subject
        message.set_content(body)
        outbox.append(message)
        return
    try:
        if settings.mail_backend == "resend":
            send_resend(to, subject, body)
        elif settings.mail_backend == "smtp":
            send_smtp(to, subject, body)
        else:
            logger.warning("email (console backend, not sent)\nTo: %s\nSubject: %s\n\n%s", to, subject, body)
    except Exception:
        logger.exception("email_failed backend=%s subject=%r", settings.mail_backend, subject)


def check_mail_settings() -> None:
    """Refuse to start with a mail backend that can't work, instead of failing silently later."""
    backend = settings.mail_backend
    if backend not in {"console", "resend", "smtp"}:
        raise RuntimeError(f"MAIL_BACKEND must be console, resend or smtp, not {backend!r}")
    if backend == "resend" and not settings.resend_api_key.startswith("re_"):
        raise RuntimeError("MAIL_BACKEND=resend needs RESEND_API_KEY (it starts with re_)")
    if backend == "smtp" and not settings.smtp_host:
        raise RuntimeError("MAIL_BACKEND=smtp needs SMTP_HOST")
    if backend != "console" and "@localhost" in settings.mail_from:
        raise RuntimeError("Set MAIL_FROM to an address on a domain you've verified with your email provider")
    if backend == "console":
        logger.warning("MAIL_BACKEND=console: password reset emails are written to this log, not sent")
