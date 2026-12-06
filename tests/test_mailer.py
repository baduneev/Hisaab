import json

import httpx
import pytest

from api import mailer
from api.config import settings


@pytest.fixture
def resend(monkeypatch):
    monkeypatch.setattr(settings, "mail_backend", "resend")
    monkeypatch.setattr(settings, "resend_api_key", "re_test_key")
    monkeypatch.setattr(settings, "mail_from", "Hisaab <no-reply@mail.example.com>")


def recording(*statuses):
    """A fake Resend that answers with the given statuses in turn and records each request."""
    calls, answers = [], list(statuses)
    def handler(request):
        calls.append(request)
        status = answers.pop(0)
        return httpx.Response(status, json={"id": "email-1"} if status == 200 else {"message": "nope"})
    return calls, httpx.MockTransport(handler)


def test_resend_request_shape(resend):
    calls, transport = recording(200)
    mailer.send_resend("owner@test.np", "Reset your Hisaab password", "Hello\n\nOpen https://books.example.com/reset-password#token=abc", transport=transport)
    request = calls[0]
    assert str(request.url) == "https://api.resend.com/emails"
    assert request.headers["Authorization"] == "Bearer re_test_key"
    assert request.headers["Idempotency-Key"]
    body = json.loads(request.content)
    assert body["from"] == "Hisaab <no-reply@mail.example.com>" and body["to"] == ["owner@test.np"]
    assert body["subject"] == "Reset your Hisaab password" and body["text"].startswith("Hello")
    assert '<a href="https://books.example.com/reset-password#token=abc"' in body["html"]


def test_resend_retries_rate_limits_with_the_same_idempotency_key(resend):
    calls, transport = recording(429, 503, 200)
    waits = []
    mailer.send_resend("owner@test.np", "s", "b", transport=transport, sleep=waits.append)
    assert len(calls) == 3 and waits == [1, 3]
    assert len({c.headers["Idempotency-Key"] for c in calls}) == 1


def test_resend_does_not_retry_a_rejected_request(resend):
    calls, transport = recording(422)
    with pytest.raises(RuntimeError, match="status=422"):
        mailer.send_resend("owner@test.np", "s", "b", transport=transport, sleep=lambda s: None)
    assert len(calls) == 1


def test_send_email_logs_failures_instead_of_raising(resend, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise RuntimeError("Resend refused the email: status=401")
    monkeypatch.setattr(mailer, "send_resend", broken)
    mailer.send_email("owner@test.np", "s", "b")
    assert "email_failed backend=resend" in caplog.text


def test_html_version_escapes_content():
    assert "&lt;script&gt;" in mailer.as_html("Hello <script>")


@pytest.mark.parametrize("backend,key,sender,message", [
    ("resend", "", "Hisaab <a@mail.example.com>", "RESEND_API_KEY"),
    ("resend", "re_x", "Hisaab <no-reply@localhost>", "MAIL_FROM"),
    ("smtp", "", "Hisaab <a@mail.example.com>", "SMTP_HOST"),
    ("sendgrid", "", "x", "console, resend or smtp"),
])
def test_startup_refuses_incomplete_mail_settings(monkeypatch, backend, key, sender, message):
    monkeypatch.setattr(settings, "mail_backend", backend)
    monkeypatch.setattr(settings, "resend_api_key", key)
    monkeypatch.setattr(settings, "mail_from", sender)
    monkeypatch.setattr(settings, "smtp_host", "")
    with pytest.raises(RuntimeError, match=message):
        mailer.check_mail_settings()


def test_complete_resend_settings_pass(resend):
    mailer.check_mail_settings()
