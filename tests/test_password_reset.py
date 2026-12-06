import re
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from api import models as m

OWNER = {"email": "owner@test.np", "password": "Test-password-2026!"}
NEW_PASSWORD = "Fresh-password-2083!"


def fresh(client, address="198.51.100.4"):
    """A signed-out browser of its own, so limits and cookies don't leak between steps."""
    return TestClient(client.app, client=(address, 50000))


def request_link(c, email):
    return c.post("/api/v1/auth/password-reset", json={"email": email})


def token_from(message):
    match = re.search(r"/reset-password#token=([\w-]+)", message.get_content())
    assert match, message.get_content()
    return match.group(1)


def test_reset_flow_changes_password_and_signs_out_everywhere(client):
    outbox = client.app.state.outbox
    assert client.get("/api/v1/me").status_code == 200  # the fixture's session is signed in
    c = fresh(client)
    r = request_link(c, "Owner@Test.np ")
    assert r.status_code == 202
    assert len(outbox) == 1 and outbox[0]["To"] == "owner@test.np" and outbox[0]["Subject"] == "Reset your Hisaab password"
    token = token_from(outbox[0])

    assert c.post("/api/v1/auth/password-reset/check", json={"token": token}).json() == {"email": "owner@test.np"}
    r = c.post("/api/v1/auth/password-reset/confirm", json={"token": token, "password": NEW_PASSWORD})
    assert r.status_code == 200 and r.json()["signed_out"] is True

    assert client.get("/api/v1/me").status_code == 401  # every existing session ended
    assert outbox[-1]["Subject"] == "Your Hisaab password was changed"
    assert c.post("/api/v1/auth/login", json=OWNER).status_code == 401
    assert c.post("/api/v1/auth/login", json={"email": OWNER["email"], "password": NEW_PASSWORD}).status_code == 200
    # Used once only.
    r = c.post("/api/v1/auth/password-reset/confirm", json={"token": token, "password": "Another-password-1!"})
    assert r.status_code == 400 and "Request a new link" in r.json()["detail"]
    audit = c.app.state.session_factory().scalars(select(m.Audit.action)).all()
    assert "user.password_reset_by_email" in audit


def test_unknown_email_gets_the_same_answer_and_no_email(client):
    c = fresh(client)
    known, unknown = request_link(c, OWNER["email"]), request_link(c, "nobody@test.np")
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert [msg["To"] for msg in client.app.state.outbox] == ["owner@test.np"]


def test_inactive_account_gets_no_email(client):
    with client.app.state.session_factory.begin() as db:
        db.execute(update(m.User).values(active=False))
    assert request_link(fresh(client), OWNER["email"]).status_code == 202
    assert client.app.state.outbox == []


def test_newer_link_replaces_older_one(client):
    c = fresh(client)
    request_link(c, OWNER["email"])
    request_link(c, OWNER["email"])
    first, second = (token_from(msg) for msg in client.app.state.outbox)
    assert c.post("/api/v1/auth/password-reset/check", json={"token": first}).status_code == 400
    assert c.post("/api/v1/auth/password-reset/check", json={"token": second}).status_code == 200


def test_expired_link_is_refused(client):
    c = fresh(client)
    request_link(c, OWNER["email"])
    token = token_from(client.app.state.outbox[0])
    with client.app.state.session_factory.begin() as db:
        db.execute(update(m.PasswordResetToken).values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
    assert c.post("/api/v1/auth/password-reset/check", json={"token": token}).status_code == 400
    assert c.post("/api/v1/auth/password-reset/confirm", json={"token": token, "password": NEW_PASSWORD}).status_code == 400


def test_new_password_must_meet_the_length_rule(client):
    c = fresh(client)
    request_link(c, OWNER["email"])
    token = token_from(client.app.state.outbox[0])
    assert c.post("/api/v1/auth/password-reset/confirm", json={"token": token, "password": "short"}).status_code == 422
    assert c.post("/api/v1/auth/password-reset/check", json={"token": token}).status_code == 200  # still usable


def test_only_the_token_hash_is_stored(client):
    request_link(fresh(client), OWNER["email"])
    token = token_from(client.app.state.outbox[0])
    stored = client.app.state.session_factory().scalars(select(m.PasswordResetToken.token_hash)).all()
    assert len(stored) == 1 and token not in stored[0]


def test_requests_are_rate_limited_per_email_whether_or_not_it_exists(client):
    for email in (OWNER["email"], "nobody@test.np"):
        c = fresh(client, address=f"203.0.113.{len(email)}")
        codes = [request_link(c, email).status_code for _ in range(4)]
        assert codes == [202, 202, 202, 429], (email, codes)
    assert len(client.app.state.outbox) == 3


def test_guessing_tokens_is_rate_limited_per_address(client):
    c = fresh(client)
    codes = [c.post("/api/v1/auth/password-reset/check", json={"token": "x" * 43}).status_code for _ in range(21)]
    assert codes[:20] == [400] * 20 and codes[20] == 429
