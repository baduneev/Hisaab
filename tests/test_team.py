from fastapi.testclient import TestClient

OWNER = {"email": "owner@test.np", "password": "Test-password-2026!"}
STAFF_PASSWORD = "Staff-password-2026!"


def add_member(client, role="Sales", email="staff@test.np"):
    r = client.post("/api/v1/users", json={"name": "Staff Member", "email": email, "password": STAFF_PASSWORD, "role": role})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def second_client(client):
    """A separate browser: its own cookie jar against the same app."""
    return TestClient(client.app)


def sign_in(client, email, password):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_owner_deactivates_member_and_ends_their_sessions(client):
    member = add_member(client)
    staff = second_client(client)
    assert sign_in(staff, "staff@test.np", STAFF_PASSWORD).status_code == 200
    assert staff.get("/api/v1/me").status_code == 200

    r = client.patch(f"/api/v1/users/{member}", json={"active": False})
    assert r.status_code == 200, r.text
    assert r.json()["active"] is False
    assert staff.get("/api/v1/me").status_code == 401
    assert sign_in(staff, "staff@test.np", STAFF_PASSWORD).status_code == 401

    assert client.patch(f"/api/v1/users/{member}", json={"active": True}).status_code == 200
    assert sign_in(staff, "staff@test.np", STAFF_PASSWORD).status_code == 200
    actions = [x["action"] for x in client.get("/api/v1/audit").json()]
    assert actions.count("user.updated") == 2


def test_role_change_applies_to_existing_session(client, trading):
    member = add_member(client, role="Viewer")
    staff = second_client(client)
    sign_in(staff, "staff@test.np", STAFF_PASSWORD)
    draft = {"kind": "receipt", "date": trading["date"], "contact_id": trading["customer"], "amount": "100"}
    assert staff.post("/api/v1/documents", json=draft).status_code == 403
    assert client.patch(f"/api/v1/users/{member}", json={"role": "Sales"}).status_code == 200
    assert staff.post("/api/v1/documents", json=draft).status_code == 201


def test_only_owners_manage_the_team(client):
    member = add_member(client, role="Accountant")
    other = add_member(client, role="Sales", email="sales@test.np")
    staff = second_client(client)
    sign_in(staff, "staff@test.np", STAFF_PASSWORD)
    assert staff.patch(f"/api/v1/users/{other}", json={"active": False}).status_code == 403
    assert staff.post(f"/api/v1/users/{other}/password", json={"password": "Taken-over-2026!!"}).status_code == 403
    assert staff.patch(f"/api/v1/users/{member}", json={"role": "Owner"}).status_code == 403


def test_owner_cannot_change_own_access_or_other_companies(client):
    me = client.get("/api/v1/me").json()["id"]
    assert client.patch(f"/api/v1/users/{me}", json={"active": False}).status_code == 409
    assert client.patch(f"/api/v1/users/{me}", json={"role": "Viewer"}).status_code == 409
    assert client.post(f"/api/v1/users/{me}/password", json={"password": "Another-pass-2026!"}).status_code == 409

    outsider = second_client(client)
    outsider.post("/api/v1/auth/register", json={"company": "Elsewhere", "name": "Else Owner", "email": "else@test.np", "password": "Else-password-2026!"})
    assert outsider.patch(f"/api/v1/users/{me}", json={"active": False}).status_code == 404
    assert outsider.post(f"/api/v1/users/{me}/password", json={"password": "Another-pass-2026!"}).status_code == 404


def test_company_keeps_an_active_owner(client):
    co_owner = add_member(client, role="Owner", email="coowner@test.np")
    me = client.get("/api/v1/me").json()["id"]
    assert client.patch(f"/api/v1/users/{co_owner}", json={"role": "Accountant"}).status_code == 200
    assert client.patch(f"/api/v1/users/{co_owner}", json={"role": "Owner"}).status_code == 200
    # The co-owner demotes the original owner; the original owner is then refused.
    co = second_client(client)
    sign_in(co, "coowner@test.np", STAFF_PASSWORD)
    assert co.patch(f"/api/v1/users/{me}", json={"role": "Viewer"}).status_code == 200
    assert client.patch(f"/api/v1/users/{co_owner}", json={"active": False}).status_code == 403


def test_owner_resets_password_and_member_is_signed_out(client):
    member = add_member(client)
    staff = second_client(client)
    sign_in(staff, "staff@test.np", STAFF_PASSWORD)
    r = client.post(f"/api/v1/users/{member}/password", json={"password": "Temporary-pass-2026!"})
    assert r.status_code == 200, r.text
    assert staff.get("/api/v1/me").status_code == 401
    assert sign_in(staff, "staff@test.np", STAFF_PASSWORD).status_code == 401
    assert sign_in(staff, "staff@test.np", "Temporary-pass-2026!").status_code == 200
    assert client.post(f"/api/v1/users/{member}/password", json={"password": "short"}).status_code == 422
    assert "user.password_reset" in [x["action"] for x in client.get("/api/v1/audit").json()]


def test_user_changes_own_password_and_other_sessions_end(client):
    laptop = second_client(client)
    assert sign_in(laptop, **OWNER).status_code == 200
    bad = client.post("/api/v1/me/password", json={"current_password": "wrong-password", "new_password": "Brand-new-pass-2026!"})
    assert bad.status_code == 400
    same = client.post("/api/v1/me/password", json={"current_password": OWNER["password"], "new_password": OWNER["password"]})
    assert same.status_code == 400
    r = client.post("/api/v1/me/password", json={"current_password": OWNER["password"], "new_password": "Brand-new-pass-2026!"})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/me").status_code == 200  # this browser stays signed in
    assert laptop.get("/api/v1/me").status_code == 401  # the other one does not
    assert sign_in(laptop, **OWNER).status_code == 401
    assert sign_in(laptop, OWNER["email"], "Brand-new-pass-2026!").status_code == 200
