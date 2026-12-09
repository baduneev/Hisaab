"""Who sees which warehouse: staff with a warehouse see and work only there; owners choose."""
import uuid
import pytest
from api import models as m
from sqlalchemy import text
from api.worker import run_one
from tests.test_warehouse_books import draft, post, try_post, sale, two_warehouses  # noqa: F401  (fixture)

PASSWORD = "Scope-password-2026!"


def add_member(client, role, email, warehouse_id=None):
    r = client.post("/api/v1/users", json={"name": f"{role} staff", "email": email, "password": PASSWORD, "role": role})
    assert r.status_code == 201, r.text
    if warehouse_id:
        r = client.patch(f"/api/v1/users/{r.json()['id']}", json={"warehouse_id": warehouse_id})
        assert r.status_code == 200, r.text
    return r.json()["id"]


def sign_in(client, email, password=PASSWORD):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def as_owner(client):
    return sign_in(client, "owner@test.np", "Test-password-2026!")


@pytest.fixture
def books(client, two_warehouses):
    w = two_warehouses
    w["pkr_sale"] = sale(client, w, w["pkr"])
    w["ktm_sale"] = sale(client, w, w["ktm"])
    w["ktm_draft"] = draft(client, {"kind": "sale", "date": w["date"], "warehouse_id": w["ktm"], "contact_id": w["customer"], "lines": [{"product_id": w["product"], "quantity": "1", "unit_price": "1500"}]})
    return w



def test_staff_list_only_their_warehouse(client, books):
    w = books
    add_member(client, "Sales", "sales@test.np", w["pkr"])
    sign_in(client, "sales@test.np")
    for url in ["/api/v1/documents", f"/api/v1/documents?warehouse={w['ktm']}"]:
        docs = client.get(url).json()
        assert docs and {d["warehouse_id"] for d in docs} == {w["pkr"]}
        assert w["ktm_sale"]["id"] not in {d["id"] for d in docs}


def test_staff_get_other_warehouse_document_is_404(client, books):
    w = books
    add_member(client, "Sales", "sales@test.np", w["pkr"])
    sign_in(client, "sales@test.np")
    other, own = w["ktm_sale"]["id"], w["pkr_sale"]["id"]
    assert client.get(f"/api/v1/documents/{own}").status_code == 200
    for path in [f"/api/v1/documents/{other}", f"/api/v1/documents/{other}/pdf", f"/api/v1/documents/{other}/ticket"]:
        assert client.get(path).status_code == 404, path
    assert try_post(client, w["ktm_draft"]["id"]).status_code == 404
    assert client.patch(f"/api/v1/documents/{w['ktm_draft']['id']}", json={"notes": "x"}, headers={"If-Match": "1"}).status_code == 404
    assert client.put(f"/api/v1/documents/{other}/job", json={"status": "printing"}).status_code == 404


def test_staff_cannot_create_in_other_warehouse(client, books):
    w = books
    add_member(client, "Sales", "sales@test.np", w["pkr"])
    sign_in(client, "sales@test.np")
    r = client.post("/api/v1/documents", json={"kind": "sale", "date": w["date"], "warehouse_id": w["ktm"], "contact_id": w["customer"], "lines": [{"product_id": w["product"], "quantity": "1", "unit_price": "1500"}]})
    assert r.status_code == 403
    assert r.json()["detail"] == "You work in Pokhara warehouse."
    # Without a warehouse, their own is used.
    r = client.post("/api/v1/documents", json={"kind": "sale", "date": w["date"], "contact_id": w["customer"], "lines": [{"product_id": w["product"], "quantity": "1", "unit_price": "1500"}]})
    assert r.status_code == 201 and r.json()["warehouse_id"] == w["pkr"]
    # Settling another warehouse's invoice: that invoice isn't theirs to see.
    r = client.post("/api/v1/documents", json={"kind": "receipt", "date": w["date"], "contact_id": w["customer"], "amount": "100", "account": "1000", "reference_id": w["ktm_sale"]["id"]})
    assert r.status_code == 404


def test_owner_filter_and_all(client, books):
    w = books
    pokhara = client.get(f"/api/v1/documents?warehouse={w['pkr']}").json()
    assert pokhara and {d["warehouse_id"] for d in pokhara} == {w["pkr"]}
    everything = {d["warehouse_id"] for d in client.get("/api/v1/documents").json()}
    assert {w["pkr"], w["ktm"]} <= everything
    stock = client.get(f"/api/v1/stock?warehouse={w['pkr']}").json()
    assert stock and {x["warehouse_id"] for x in stock} == {w["pkr"]}


def test_unknown_warehouse_param_is_404(client, books):
    assert client.get("/api/v1/documents?warehouse=nope").status_code == 404
    assert client.get("/api/v1/stock?warehouse=nope").status_code == 404


def test_owner_assigns_works_in(client, books):
    w = books
    member = add_member(client, "Viewer", "viewer@test.np")
    accountant = add_member(client, "Accountant", "accountant@test.np")
    r = client.patch(f"/api/v1/users/{member}", json={"warehouse_id": w["pkr"]})
    assert r.status_code == 200 and r.json()["warehouse_id"] == w["pkr"]
    assert client.patch(f"/api/v1/users/{member}", json={"warehouse_id": "nope"}).status_code == 404
    assert {x["id"]: x["warehouse_id"] for x in client.get("/api/v1/users").json()}[member] == w["pkr"]
    me = sign_in(client, "viewer@test.np")
    assert me["warehouse_id"] == w["pkr"]
    assert {x["name"] for x in client.get("/api/v1/me").json()["warehouses"]} >= {"Pokhara warehouse", "Kathmandu warehouse"}
    sign_in(client, "accountant@test.np")
    assert client.patch(f"/api/v1/users/{member}", json={"warehouse_id": None}).status_code == 403
    as_owner(client)
    r = client.patch(f"/api/v1/users/{member}", json={"warehouse_id": None})
    assert r.status_code == 200 and r.json()["warehouse_id"] is None
    assert accountant


def test_transfer_from_own_warehouse_to_any(client, books):
    w = books
    add_member(client, "Warehouse", "stock@test.np", w["pkr"])
    lines = [{"product_id": w["product"], "quantity": "1", "unit_price": "0"}]
    inbound = draft(client, {"kind": "transfer", "date": w["date"], "warehouse_id": w["ktm"], "destination_id": w["pkr"], "lines": lines})
    sign_in(client, "stock@test.np")
    outbound = draft(client, {"kind": "transfer", "date": w["date"], "warehouse_id": w["pkr"], "destination_id": w["ktm"], "lines": lines})
    assert try_post(client, outbound["id"]).status_code == 200
    r = client.post("/api/v1/documents", json={"kind": "transfer", "date": w["date"], "warehouse_id": w["ktm"], "destination_id": w["pkr"], "lines": lines})
    assert r.status_code == 403 and r.json()["detail"] == "You work in Pokhara warehouse."
    # Arriving here: they may look at it, but only Kathmandu sends it.
    assert client.get(f"/api/v1/documents/{inbound['id']}").status_code == 200
    r = try_post(client, inbound["id"])
    assert r.status_code == 403 and r.json()["detail"] == "You work in Pokhara warehouse."
    as_owner(client)
    for warehouse in (w["pkr"], w["ktm"]):
        ids = {d["id"] for d in client.get(f"/api/v1/documents?warehouse={warehouse}").json()}
        assert outbound["id"] in ids, warehouse
    # Their stock movements: only Pokhara's side.
    sign_in(client, "stock@test.np")
    assert {x["warehouse_id"] for x in client.get("/api/v1/stock/movements").json()} == {w["pkr"]}
    assert {x["warehouse_id"] for x in client.get("/api/v1/stock").json()} == {w["pkr"]}


def test_statement_shows_only_their_warehouse(client, books):
    w = books
    add_member(client, "Sales", "sales@test.np", w["pkr"])
    sign_in(client, "sales@test.np")
    r = client.get(f"/api/v1/contacts/{w['customer']}/statement")
    assert r.status_code == 200
    body = r.json()
    assert {d["warehouse_id"] for d in body["documents"]} == {w["pkr"]}
    assert w["ktm_sale"]["id"] not in {x["document_id"] for x in body["ledger"]}
    assert body["balance"] == w["pkr_sale"]["total"]
    assert {x["id"] for x in body["aging"]} == {w["pkr_sale"]["id"]}


def test_missing_assigned_warehouse_does_not_fail(client, books):
    w = books
    member = add_member(client, "Sales", "sales@test.np", w["pkr"])
    with client.app.state.session_factory() as db:
        if db.bind.dialect.name != "sqlite":
            pytest.skip("Only SQLite lets the foreign key be switched off for this check")
        db.execute(text("PRAGMA foreign_keys=OFF"))
        db.get(m.User, member).warehouse_id = str(uuid.uuid4())
        db.commit()
        db.execute(text("PRAGMA foreign_keys=ON"))
    # The assigned warehouse is gone; the server must still answer cleanly and show nothing.
    sign_in(client, "sales@test.np")
    assert client.get("/api/v1/documents").json() == []
    assert client.get("/api/v1/me").status_code == 200
    r = client.post("/api/v1/documents", json={"kind": "sale", "date": w["date"], "warehouse_id": w["pkr"], "contact_id": w["customer"], "lines": [{"product_id": w["product"], "quantity": "1", "unit_price": "1500"}]})
    assert r.status_code == 403


def test_staff_aging_and_journals_stay_in_their_warehouse(client, books):
    w = books
    add_member(client, "Sales", "sales@test.np", w["pkr"])
    add_member(client, "Viewer", "viewer@test.np", w["pkr"])
    sign_in(client, "sales@test.np")
    assert {x["id"] for x in client.get("/api/v1/reports/aging?kind=sale").json()} == {w["pkr_sale"]["id"]}
    sign_in(client, "viewer@test.np")
    journals = client.get("/api/v1/journals").json()
    assert journals and w["ktm_sale"]["id"] not in {x["document_id"] for x in journals}


def test_staff_cannot_reverse_or_allocate_in_other_warehouse(client, books):
    w = books
    ktm_receipt = post(client, {"kind": "receipt", "date": w["date"], "warehouse_id": w["ktm"], "contact_id": w["customer"], "amount": "100", "account": "1000"})
    pkr_receipt = post(client, {"kind": "receipt", "date": w["date"], "warehouse_id": w["pkr"], "contact_id": w["customer"], "amount": "100", "account": "1000"})
    add_member(client, "Sales", "sales@test.np", w["pkr"])
    sign_in(client, "sales@test.np")
    key = {"Idempotency-Key": str(uuid.uuid4())}
    assert client.post(f"/api/v1/documents/{ktm_receipt['id']}/reverse", headers=key).status_code == 404
    assert client.post(f"/api/v1/payments/{ktm_receipt['id']}/allocate", json={"allocations": [{"document_id": w["pkr_sale"]["id"], "amount": "50"}]}).status_code == 404
    assert client.post(f"/api/v1/payments/{pkr_receipt['id']}/allocate", json={"allocations": [{"document_id": w["ktm_sale"]["id"], "amount": "50"}]}).status_code == 404


@pytest.mark.parametrize("role", ["Owner", "Accountant"])
def test_owner_and_accountant_are_never_limited(client, books, role):
    w = books
    member = add_member(client, role, "boss@test.np", w["pkr"])
    sign_in(client, "boss@test.np")
    assert {d["warehouse_id"] for d in client.get("/api/v1/documents").json()} >= {w["pkr"], w["ktm"]}
    kathmandu = client.get(f"/api/v1/documents?warehouse={w['ktm']}").json()
    assert kathmandu and {d["warehouse_id"] for d in kathmandu} == {w["ktm"]}
    assert client.get(f"/api/v1/documents/{w['ktm_sale']['id']}").status_code == 200
    assert member


def test_viewer_cannot_get_other_warehouse_pdf_through_a_job(client, books):
    w = books
    member = add_member(client, "Viewer", "viewer@test.np", w["pkr"])
    owner_job = client.post("/api/v1/jobs", json={"kind": "pdf", "document_id": w["ktm_sale"]["id"]}).json()
    sign_in(client, "viewer@test.np")
    assert client.post("/api/v1/jobs", json={"kind": "pdf", "document_id": w["ktm_sale"]["id"]}).status_code == 404
    assert client.get(f"/api/v1/jobs/{owner_job['id']}").status_code == 404
    own = client.post("/api/v1/jobs", json={"kind": "pdf", "document_id": w["pkr_sale"]["id"]})
    assert own.status_code == 201
    # Moved to Kathmandu before the worker runs: the Pokhara PDF is no longer theirs to see.
    as_owner(client)
    client.patch(f"/api/v1/users/{member}", json={"warehouse_id": w["ktm"]})
    while run_one(client.app.state.session_factory):
        pass
    with client.app.state.session_factory() as db:
        job = db.get(m.Job, own.json()["id"])
        assert job.status == "failed" and "pdf_base64" not in (job.result or {})


def owner_view(client, path, warehouse):
    sep = "&" if "?" in path else "?"
    r = client.get(f"{path}{sep}warehouse={warehouse}")
    assert r.status_code == 200, r.text
    return r


def test_viewer_reports_are_their_warehouse_whatever_they_ask(client, books):
    w = books
    post(client, {"kind": "expense", "date": w["date"], "warehouse_id": w["ktm"], "amount": "450", "account": "1000", "expense_account": "6200"})
    paths = ["/api/v1/reports/summary", "/api/v1/reports/trial-balance", "/api/v1/reports/financial-statements", "/api/v1/reports/aging?kind=sale",
             "/api/v1/reports/margins", "/api/v1/reports/inventory", "/api/v1/reports/export?kind=receivables", "/api/v1/reports/export?kind=trial-balance",
             "/api/v1/reports/export?kind=profit", "/api/v1/journals", "/api/v1/contacts", "/api/v1/bank-statements", "/api/v1/insights"]
    expected = {path: owner_view(client, path, w["pkr"]) for path in paths}
    company = {path: client.get(path) for path in paths}
    add_member(client, "Viewer", "viewer@test.np", w["pkr"])
    sign_in(client, "viewer@test.np")
    for path in paths:
        for asked in ["", w["ktm"]]:
            r = owner_view(client, path, asked) if asked else client.get(path)
            assert r.status_code == 200, (path, r.text)
            if path.endswith("insights") or path.endswith("summary"):
                strip = lambda x: {k: v for k, v in x.json().items() if k != "as_of"}
                assert strip(r) == strip(expected[path]), path
            else:
                assert r.content == expected[path].content, path
    for path in ["/api/v1/reports/trial-balance", "/api/v1/reports/aging?kind=sale", "/api/v1/contacts", "/api/v1/journals"]:
        assert company[path].content != expected[path].content, path


def test_contact_balance_is_what_they_owe_this_warehouse(client, books):
    w = books
    owed = lambda r: {x["id"]: x["balance"] for x in r.json()}[w["customer"]]
    assert owed(client.get("/api/v1/contacts")) == "6000.00"
    assert owed(owner_view(client, "/api/v1/contacts", w["pkr"])) == "3000.00"
    add_member(client, "Sales", "sales@test.np", w["pkr"])
    sign_in(client, "sales@test.np")
    assert owed(client.get(f"/api/v1/contacts?warehouse={w['ktm']}")) == "3000.00"
    assert {x["id"] for x in client.get(f"/api/v1/reports/aging?kind=sale&warehouse={w['ktm']}").json()} == {w["pkr_sale"]["id"]}


def test_owner_narrows_journals_and_bank_rows(client, books):
    w = books
    pkr_move = post(client, {"kind": "cash_transfer", "date": w["date"], "warehouse_id": w["pkr"], "from_account": "1000", "to_account": "1010", "amount": "500"})
    ktm_move = post(client, {"kind": "cash_transfer", "date": w["date"], "warehouse_id": w["ktm"], "from_account": "1000", "to_account": "1010", "amount": "700"})
    csv = f"date,description,amount\n{w['date']},Pokhara deposit,500\n{w['date']},Kathmandu deposit,700\n{w['date']},Not matched yet,99\n"
    rows = {x["description"]: x["id"] for x in client.post("/api/v1/bank-statements", json={"account": "1010", "csv": csv}).json()}
    for name, doc in [("Pokhara deposit", pkr_move), ("Kathmandu deposit", ktm_move)]:
        assert client.post(f"/api/v1/bank-statements/{rows[name]}/match", json={"document_id": doc["id"]}).status_code == 200
    assert {x["description"] for x in client.get("/api/v1/bank-statements").json()} == set(rows)
    assert {x["description"] for x in owner_view(client, "/api/v1/bank-statements", w["pkr"]).json()} == {"Pokhara deposit"}
    journals = owner_view(client, "/api/v1/journals", w["pkr"]).json()
    assert journals and w["ktm_sale"]["id"] not in {x["document_id"] for x in journals}
    assert {w["ktm_sale"]["id"], w["pkr_sale"]["id"]} <= {x["document_id"] for x in client.get("/api/v1/journals").json()}


@pytest.mark.parametrize("role", ["Owner", "Accountant"])
def test_owner_and_accountant_with_a_warehouse_see_company_reports(client, books, role):
    w = books
    company = {path: client.get(path).content for path in ["/api/v1/reports/trial-balance", "/api/v1/reports/aging?kind=sale", "/api/v1/contacts"]}
    pokhara = {path: owner_view(client, path, w["pkr"]).content for path in company}
    add_member(client, role, "boss@test.np", w["pkr"])
    sign_in(client, "boss@test.np")
    for path in company:
        assert client.get(path).content == company[path], path
        assert owner_view(client, path, w["pkr"]).content == pokhara[path], path
    assert client.get(f"/api/v1/exports/workbook?warehouse={w['ktm']}").headers["content-disposition"].count("Kathmandu warehouse") == 1


def test_insights_job_uses_the_requesters_warehouse(client, books):
    w = books
    expected = owner_view(client, "/api/v1/insights", w["pkr"]).json()["metrics"]
    company = client.get("/api/v1/insights").json()["metrics"]
    assert expected != company
    narrowed = client.post(f"/api/v1/jobs?warehouse={w['ktm']}", json={"kind": "insights"}).json()["id"]
    add_member(client, "Viewer", "viewer@test.np", w["pkr"])
    sign_in(client, "viewer@test.np")
    own = client.post(f"/api/v1/jobs?warehouse={w['ktm']}", json={"kind": "insights"}).json()["id"]
    while run_one(client.app.state.session_factory):
        pass
    assert client.get(f"/api/v1/jobs/{own}").json()["result"]["metrics"] == expected
    as_owner(client)
    assert client.get(f"/api/v1/jobs/{narrowed}").json()["result"]["metrics"] == owner_view(client, "/api/v1/insights", w["ktm"]).json()["metrics"]


@pytest.mark.parametrize("before", [None, "ktm"])
def test_insights_result_is_not_shown_after_moving_warehouse(client, books, before):
    w = books
    member = add_member(client, "Viewer", "viewer@test.np", w[before] if before else None)
    sign_in(client, "viewer@test.np")
    job = client.post("/api/v1/jobs", json={"kind": "insights"}).json()["id"]
    while run_one(client.app.state.session_factory):
        pass
    assert client.get(f"/api/v1/jobs/{job}").json()["result"]["metrics"]
    as_owner(client)
    client.patch(f"/api/v1/users/{member}", json={"warehouse_id": w["pkr"]})
    sign_in(client, "viewer@test.np")
    r = client.get(f"/api/v1/jobs/{job}")
    assert r.status_code == 404 and "metrics" not in r.text
    # A job run after the move is theirs to read.
    fresh = client.post("/api/v1/jobs", json={"kind": "insights"}).json()["id"]
    while run_one(client.app.state.session_factory):
        pass
    assert client.get(f"/api/v1/jobs/{fresh}").json()["result"]["warehouse_id"] == w["pkr"]
