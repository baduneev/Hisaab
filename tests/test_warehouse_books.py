"""Posting rules: every ledger line lands in the books of the warehouse where it happened."""
import uuid
from collections import defaultdict
from decimal import Decimal as D
import pytest
from sqlalchemy import select
from api import models as m


def draft(client, payload):
    r = client.post("/api/v1/documents", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def try_post(client, doc_id):
    return client.post(f"/api/v1/documents/{doc_id}/post", headers={"Idempotency-Key": str(uuid.uuid4())})


def post(client, payload):
    r = try_post(client, draft(client, payload)["id"])
    assert r.status_code == 200, r.text
    return r.json()


def lines_of(client, document_id):
    with client.app.state.session_factory() as db:
        journal = db.scalar(select(m.Journal).where(m.Journal.document_id == document_id))
        if journal is None:
            return []
        return [(x.account, x.debit, x.credit, x.warehouse_id) for x in db.scalars(select(m.LedgerLine).where(m.LedgerLine.journal_id == journal.id))]


def warehouse_totals(client):
    """Debits minus credits per warehouse, and per (warehouse, account)."""
    totals, accounts = defaultdict(D), defaultdict(D)
    with client.app.state.session_factory() as db:
        for x in db.scalars(select(m.LedgerLine)):
            totals[x.warehouse_id] += x.debit - x.credit
            accounts[(x.warehouse_id, x.account)] += x.debit - x.credit
    return totals, accounts


@pytest.fixture
def two_warehouses(client, trading):
    t = trading
    ktm = client.post("/api/v1/warehouses", json={"name": "Kathmandu warehouse", "branch": "Kathmandu"}).json()["id"]
    pkr = client.post("/api/v1/warehouses", json={"name": "Pokhara warehouse", "branch": "Pokhara"}).json()["id"]
    for warehouse in (ktm, pkr):
        post(client, {"kind": "opening_stock", "date": t["date"], "warehouse_id": warehouse, "lines": [{"product_id": t["product"], "quantity": "20", "unit_price": "215"}]})
    return {**t, "ktm": ktm, "pkr": pkr}


def sale(client, w, warehouse, quantity="2"):
    return post(client, {"kind": "sale", "date": w["date"], "warehouse_id": warehouse, "contact_id": w["customer"], "lines": [{"product_id": w["product"], "quantity": quantity, "unit_price": "1500"}]})


def test_sale_lines_belong_to_its_warehouse(client, two_warehouses):
    w = two_warehouses
    invoice = sale(client, w, w["pkr"])
    lines = lines_of(client, invoice["id"])
    assert lines and {x[3] for x in lines} == {w["pkr"]}


def test_receipt_takes_the_invoice_warehouse(client, two_warehouses):
    w = two_warehouses
    invoice = sale(client, w, w["pkr"])
    receipt = post(client, {"kind": "receipt", "date": w["date"], "warehouse_id": w["ktm"], "contact_id": w["customer"], "amount": "1000", "account": "1000",
                            "allocations": [{"document_id": invoice["id"], "amount": "1000"}]})
    assert receipt["warehouse_id"] == w["pkr"]
    assert {x[3] for x in lines_of(client, receipt["id"])} == {w["pkr"]}


def test_receipt_without_warehouse_takes_the_invoice_warehouse(client, two_warehouses):
    w = two_warehouses
    invoice = sale(client, w, w["pkr"])
    receipt = post(client, {"kind": "receipt", "date": w["date"], "contact_id": w["customer"], "amount": "1000", "account": "1000", "reference_id": invoice["id"]})
    assert {x[3] for x in lines_of(client, receipt["id"])} == {w["pkr"]}


def test_transfer_moves_inventory_value_between_books(client, two_warehouses):
    w = two_warehouses
    transfer = post(client, {"kind": "transfer", "date": w["date"], "warehouse_id": w["ktm"], "destination_id": w["pkr"], "lines": [{"product_id": w["product"], "quantity": "10"}]})
    lines = lines_of(client, transfer["id"])
    by_side = defaultdict(D)
    for account, debit, credit, warehouse in lines:
        by_side[(warehouse, account)] += debit - credit
    assert by_side == {(w["ktm"], "1200"): D("-2150.00"), (w["ktm"], "1900"): D("2150.00"),
                       (w["pkr"], "1200"): D("2150.00"), (w["pkr"], "1900"): D("-2150.00")}
    with client.app.state.session_factory() as db:
        journal = db.scalar(select(m.Journal).where(m.Journal.document_id == transfer["id"]))
        assert journal.description.startswith("Stock moved ")
    totals, accounts = warehouse_totals(client)
    assert sum((v for (_, account), v in accounts.items() if account == "1900"), D(0)) == 0
    assert all(v == 0 for v in totals.values())


def test_advance_cannot_be_allocated_across_warehouses(client, two_warehouses):
    w = two_warehouses
    invoice = sale(client, w, w["ktm"])
    advance = post(client, {"kind": "receipt", "date": w["date"], "warehouse_id": w["pkr"], "contact_id": w["customer"], "amount": "1000", "account": "1000"})
    r = client.post(f"/api/v1/payments/{advance['id']}/allocate", json={"allocations": [{"document_id": invoice["id"], "amount": "1000"}]})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "This advance was received in Pokhara warehouse. Move it with Move money between warehouses, or allocate it to a Pokhara invoice."


def test_journal_lines_must_balance_per_warehouse(client, two_warehouses):
    w = two_warehouses
    doc = draft(client, {"kind": "journal", "date": w["date"], "warehouse_id": w["ktm"], "entries": [
        {"account": "1000", "debit": "500", "warehouse_id": w["ktm"]},
        {"account": "4000", "credit": "500", "warehouse_id": w["pkr"]}]})
    r = try_post(client, doc["id"])
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == "This entry doesn't balance in Kathmandu warehouse."


def test_journal_lines_default_to_the_form_warehouse(client, two_warehouses):
    w = two_warehouses
    journal = post(client, {"kind": "journal", "date": w["date"], "warehouse_id": w["pkr"], "entries": [
        {"account": "6000", "debit": "300"}, {"account": "1000", "credit": "300"}]})
    assert {x[3] for x in lines_of(client, journal["id"])} == {w["pkr"]}


def test_documents_without_warehouse_are_refused(client, two_warehouses):
    w = two_warehouses
    doc = draft(client, {"kind": "expense", "date": w["date"], "amount": "450", "account": "1000", "expense_account": "6200"})
    r = try_post(client, doc["id"])
    assert r.status_code == 422, r.text
    assert "Choose a warehouse" in r.json()["detail"]


def test_one_warehouse_company_is_never_asked(client, trading):
    t = trading
    expense = post(client, {"kind": "expense", "date": t["date"], "amount": "450", "account": "1000", "expense_account": "6200"})
    assert expense["warehouse_id"] == t["warehouse"]
    assert {x[3] for x in lines_of(client, expense["id"])} == {t["warehouse"]}


def test_reversal_lands_in_the_original_warehouse(client, two_warehouses):
    w = two_warehouses
    invoice = sale(client, w, w["pkr"])
    receipt = post(client, {"kind": "receipt", "date": w["date"], "contact_id": w["customer"], "amount": "1000", "account": "1000",
                            "allocations": [{"document_id": invoice["id"], "amount": "1000"}]})
    r = client.post(f"/api/v1/documents/{receipt['id']}/reverse", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 200, r.text
    assert {x[3] for x in lines_of(client, r.json()["id"])} == {w["pkr"]}


def test_refund_uses_only_credit_held_in_its_warehouse(client, two_warehouses):
    w = two_warehouses
    invoice = sale(client, w, w["pkr"])
    post(client, {"kind": "receipt", "date": w["date"], "contact_id": w["customer"], "amount": "3000", "account": "1000",
                  "allocations": [{"document_id": invoice["id"], "amount": "3000"}]})
    # Returned in Pokhara: the customer's Rs. 1,500 credit sits in Pokhara's books.
    returned = post(client, {"kind": "sale_return", "date": w["date"], "contact_id": w["customer"], "reference_id": invoice["id"],
                             "lines": [{"product_id": w["product"], "quantity": "1"}]})
    assert returned["warehouse_id"] == w["pkr"]
    at_ktm = draft(client, {"kind": "payment", "refund": True, "date": w["date"], "warehouse_id": w["ktm"], "contact_id": w["customer"], "amount": "1500", "account": "1000"})
    r = try_post(client, at_ktm["id"])
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == "There is nothing to refund: you owe this customer nothing in Kathmandu warehouse."
    refund = post(client, {"kind": "payment", "refund": True, "date": w["date"], "warehouse_id": w["pkr"], "contact_id": w["customer"], "amount": "1500", "account": "1000"})
    assert {x[3] for x in lines_of(client, refund["id"])} == {w["pkr"]}


def test_return_without_warehouse_takes_the_original(client, two_warehouses):
    w = two_warehouses
    invoice = sale(client, w, w["pkr"])
    returned = post(client, {"kind": "sale_return", "date": w["date"], "contact_id": w["customer"], "reference_id": invoice["id"],
                             "lines": [{"product_id": w["product"], "quantity": "1"}]})
    assert returned["warehouse_id"] == returned["payload"]["warehouse_id"] == w["pkr"]
    assert {x[3] for x in lines_of(client, returned["id"])} == {w["pkr"]}


def test_filled_in_warehouse_is_kept_in_the_payload(client, two_warehouses):
    w = two_warehouses
    invoice = sale(client, w, w["pkr"])
    receipt = post(client, {"kind": "receipt", "date": w["date"], "warehouse_id": w["ktm"], "contact_id": w["customer"], "amount": "1000", "account": "1000",
                            "allocations": [{"document_id": invoice["id"], "amount": "1000"}]})
    assert receipt["payload"]["warehouse_id"] == receipt["warehouse_id"] == w["pkr"]


OPENING = "date,account,debit,credit\n{day},1000,10000,0\n{day},3000,0,10000\n"


def import_opening(client, day, **extra):
    preview = client.post("/api/v1/imports/preview", json={"kind": "opening_balances", "csv": OPENING.format(day=day), **extra})
    assert preview.status_code == 200, preview.text
    return preview.json()


def opening_warehouses(client):
    with client.app.state.session_factory() as db:
        doc = db.scalar(select(m.Document).where(m.Document.kind == "opening_balance"))
        journal = db.scalar(select(m.Journal).where(m.Journal.document_id == doc.id))
        return doc.warehouse_id, {x.warehouse_id for x in db.scalars(select(m.LedgerLine).where(m.LedgerLine.journal_id == journal.id))}


def test_opening_balance_import_defaults_to_the_first_warehouse(client, two_warehouses):
    w = two_warehouses
    first = client.get("/api/v1/warehouses").json()[0]["id"]
    batch = import_opening(client, w["date"])
    assert batch["valid"], batch
    r = client.post(f"/api/v1/imports/{batch['id']}/commit", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 200, r.text
    assert opening_warehouses(client) == (first, {first})


def test_opening_balance_import_into_a_chosen_warehouse(client, two_warehouses):
    w = two_warehouses
    batch = import_opening(client, w["date"], warehouse_id=w["pkr"])
    assert batch["valid"], batch
    r = client.post(f"/api/v1/imports/{batch['id']}/commit", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 200, r.text
    assert opening_warehouses(client) == (w["pkr"], {w["pkr"]})


def test_opening_balance_import_refuses_an_unknown_warehouse_in_preview(client, two_warehouses):
    w = two_warehouses
    batch = import_opening(client, w["date"], warehouse_id=str(uuid.uuid4()))
    assert not batch["valid"]
    assert batch["errors"] == [{"row": 0, "message": "Choose a warehouse of this company"}]


def cash_move(w, **extra):
    return {"kind": "cash_transfer", "date": w["date"], "warehouse_id": w["ktm"], "destination_id": w["pkr"], "from_account": "1000", "to_account": "1000", "amount": "10000", **extra}


def test_cash_move_between_warehouses(client, two_warehouses):
    w = two_warehouses
    move = post(client, cash_move(w))
    assert move["number"].startswith("MV-")
    by_side = defaultdict(D)
    for account, debit, credit, warehouse in lines_of(client, move["id"]):
        by_side[(warehouse, account)] += debit - credit
    assert by_side == {(w["ktm"], "1000"): D("-10000.00"), (w["ktm"], "1900"): D("10000.00"),
                       (w["pkr"], "1000"): D("10000.00"), (w["pkr"], "1900"): D("-10000.00")}
    totals, accounts = warehouse_totals(client)
    assert all(v == 0 for v in totals.values())
    assert sum((v for (_, account), v in accounts.items() if account == "1900"), D(0)) == 0


def test_cash_deposit_inside_a_warehouse(client, two_warehouses):
    w = two_warehouses
    move = post(client, {"kind": "cash_transfer", "date": w["date"], "warehouse_id": w["pkr"], "from_account": "1000", "to_account": "1010", "amount": "2500"})
    lines = lines_of(client, move["id"])
    assert sorted(lines) == sorted([("1010", D("2500.00"), D("0.00"), w["pkr"]), ("1000", D("0.00"), D("2500.00"), w["pkr"])])
    assert all(x[0] != "1900" for x in lines)


def test_cash_move_same_account_same_warehouse_refused(client, two_warehouses):
    w = two_warehouses
    doc = draft(client, cash_move(w, destination_id=w["ktm"]))
    r = try_post(client, doc["id"])
    assert r.status_code == 422, r.text
    assert "Choose where the money goes" in r.json()["detail"]


def test_sales_staff_cannot_move_money(client, two_warehouses):
    w = two_warehouses
    assert client.post("/api/v1/users", json={"name": "Desk", "email": "desk@test.np", "password": "Role-password-2026!", "role": "Sales"}).status_code == 201
    client.post("/api/v1/auth/logout")
    client.post("/api/v1/auth/login", json={"email": "desk@test.np", "password": "Role-password-2026!"})
    r = client.post("/api/v1/documents", json=cash_move(w))
    assert r.status_code == 403, r.text
