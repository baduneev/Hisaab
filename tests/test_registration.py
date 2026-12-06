import pytest
from fastapi.testclient import TestClient
from api import admin, models as m
from api.main import create_app
from api.schemas import Register

OWNER = {"company": "Closed Traders", "name": "Closed Owner", "email": "closed@test.np", "password": "Closed-password-2026!"}


def test_registration_is_closed_by_default(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path / 'db'}", testing=True)) as client:
        assert client.get("/api/v1/auth/options").json()["registration_enabled"] is False
        r = client.post("/api/v1/auth/register", json=OWNER)
        assert r.status_code == 403
        assert "administrator" in r.json()["detail"]
        assert client.post("/api/v1/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]}).status_code == 401


def test_options_report_open_registration(client):
    options = client.get("/api/v1/auth/options").json()
    assert options["registration_enabled"] is True
    assert set(options) == {"registration_enabled", "demo_mode"}


def test_duplicate_registration_conflicts(client):
    client.post("/api/v1/auth/logout")
    r = client.post("/api/v1/auth/register", json={**OWNER, "email": "OWNER@test.np"})
    assert r.status_code == 409


def test_admin_creates_company_that_can_sign_in(tmp_path):
    url = f"sqlite:///{tmp_path / 'db'}"
    with TestClient(create_app(url, testing=True)) as client:
        with client.app.state.session_factory.begin() as db:
            owner = admin.create_company(db, Register(**OWNER))
            assert owner.role == "Owner"
        with client.app.state.session_factory.begin() as db:
            with pytest.raises(admin.CompanyExists):
                admin.create_company(db, Register(**{**OWNER, "email": "Closed@Test.np"}))
        r = client.post("/api/v1/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]})
        assert r.status_code == 200
        assert r.json()["company"]["name"] == "Closed Traders"
        assert [w["name"] for w in client.get("/api/v1/warehouses").json()] == ["Main warehouse"]


def test_admin_command_reads_password_from_environment(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'db'}"
    with TestClient(create_app(url, testing=True)):
        pass  # creates the schema
    monkeypatch.setattr(admin.settings, "database_url", url)
    monkeypatch.setenv("HISAAB_OWNER_PASSWORD", OWNER["password"])
    args = ["create-company", "--company", OWNER["company"], "--name", OWNER["name"], "--email", OWNER["email"]]
    assert admin.main([*args, "--first-only"]) == 0
    second = [*args[:-1], "second@test.np"]
    assert admin.main([*second, "--first-only"]) == 1
    assert admin.main(second) == 0
    assert admin.main(args) == 1  # same email again is refused
    engine, factory = m.database(url)
    with factory() as db:
        assert db.query(m.User).filter_by(email=OWNER["email"], role="Owner").count() == 1
    engine.dispose()
