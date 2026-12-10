"""QA audit, round 3 (10 Dec 2026): warehouse books, warehouse-scoped staff, and product setup.

Every test builds its own throwaway company (SQLite file, or a fresh PostgreSQL database when
HISAAB_TEST_DATABASE_URL is set). Tests marked xfail(strict=True) reproduce a bug listed in
QA_REPORT.md; they start failing the run once the bug is fixed, as a cue to remove the marker.
"""
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from api import models as m
from api.calendar import today
from tests.test_qa_audit import make, post, draft, q, second_company
from tests.test_team import STAFF_PASSWORD, sign_in

ZERO = D("0")


def try_post(client, doc_id):
    return client.post(f"/api/v1/documents/{doc_id}/post", headers={"Idempotency-Key": str(uuid.uuid4())})


def staff(client, role, warehouse_id, email):
    r = client.post("/api/v1/users", json={"name": f"{role} staff", "email": email, "password": STAFF_PASSWORD, "role": role, "warehouse_id": warehouse_id})
    assert r.status_code == 201, r.text
    other = TestClient(client.app)
    assert sign_in(other, email, STAFF_PASSWORD).status_code == 200
    return other


def ledger(client):
    """Every ledger line as (warehouse, account, contact, debit - credit), read straight from the database."""
    with client.app.state.session_factory() as db:
        return [(x.warehouse_id, x.account, x.contact_id, x.debit - x.credit) for x in db.scalars(select(m.LedgerLine))]


# ---------------------------------------------------------------- two-warehouse dataset

@pytest.fixture
def shops(client):
    """A company trading from two warehouses, 1 Oct to today: opening balances in each, stock bought
    and moved between them, credit and cash sales in both, part and full receipts, an advance, money
    moved between warehouses, expenses, a return with a refund, a reversed receipt and a
    two-warehouse journal (Advanced style)."""
    end = today()
    start = date(2026, 10, 1)
    assert end >= date(2026, 12, 9)
    assert client.put("/api/v1/company/accounting-style", json={"advanced": True}).status_code == 200
    ktm = client.get("/api/v1/warehouses").json()[0]["id"]
    pkr = make(client, "warehouses", {"name": "Pokhara warehouse", "branch": "Pokhara"})["id"]
    rice = make(client, "products", {"name": "Rice 25kg", "sku": "RICE", "unit": "bag", "sale_price": "1500"})["id"]
    oil = make(client, "products", {"name": "Oil 1L", "sku": "OIL", "unit": "bottle", "sale_price": "265"})["id"]
    c1 = make(client, "contacts", {"name": "Pokhara Stores", "kind": "customer", "credit_days": 30})["id"]
    c2 = make(client, "contacts", {"name": "Lalitpur Mart", "kind": "customer", "credit_days": 15})["id"]
    supplier = make(client, "contacts", {"name": "Nepal Supply", "kind": "supplier"})["id"]

    for wh, cash in ((ktm, "60000"), (pkr, "25000")):
        post(client, {"kind": "opening_balance", "date": str(start), "warehouse_id": wh, "entries": [
            {"account": "1000", "debit": cash}, {"account": "3000", "credit": cash}]})
    post(client, {"kind": "opening_stock", "date": str(start), "warehouse_id": ktm, "lines": [
        {"product_id": rice, "quantity": "120", "unit_price": "1200"}, {"product_id": oil, "quantity": "300", "unit_price": "200"}]})
    gr = post(client, {"kind": "goods_receipt", "date": "2026-10-03", "contact_id": supplier, "warehouse_id": pkr, "lines": [
        {"product_id": rice, "quantity": "40", "unit_price": "1250"}]})
    bill = post(client, {"kind": "purchase_bill", "date": "2026-10-04", "contact_id": supplier, "reference_id": gr["id"]})
    post(client, {"kind": "payment", "date": "2026-10-05", "contact_id": supplier, "amount": "20000", "account": "1000",
                  "allocations": [{"document_id": bill["id"], "amount": "20000"}]})
    post(client, {"kind": "transfer", "date": "2026-10-05", "warehouse_id": ktm, "destination_id": pkr, "lines": [{"product_id": oil, "quantity": "80"}]})

    sales = {ktm: [], pkr: []}
    day, n = date(2026, 10, 6), 0
    while day <= end and n < 30:
        n += 1
        wh = ktm if n % 2 else pkr
        lines = [{"product_id": rice, "quantity": str(1 + n % 3), "unit_price": "1500", "discount": str(n % 4 * 25)},
                 {"product_id": oil, "quantity": str(1 + n % 4), "unit_price": "265.50"}]
        sales[wh].append(post(client, {"kind": "sale", "date": str(day), "contact_id": c1 if n % 3 else c2, "warehouse_id": wh,
                                       "lines": lines, "cash_sale": n % 5 == 0, "account": "1000"}))
        day += timedelta(days=2)
    receipts = []
    for wh in (ktm, pkr):
        for i, sale in enumerate([s for s in sales[wh] if not s["payload"].get("cash_sale")][:5]):
            pay_day = date.fromisoformat(sale["date"]) + timedelta(days=1)
            amount = q(D(sale["total"]) / 2) if i % 2 else D(sale["total"])
            # The receipt is entered from the other warehouse's screen: it must still land with the invoice.
            other = pkr if wh == ktm else ktm
            receipts.append(post(client, {"kind": "receipt", "date": str(pay_day), "contact_id": sale["contact_id"], "warehouse_id": other,
                                          "amount": str(amount), "account": "1000", "allocations": [{"document_id": sale["id"], "amount": str(amount)}]}))
    advance = post(client, {"kind": "receipt", "date": "2026-11-20", "contact_id": c1, "warehouse_id": pkr, "amount": "4000", "account": "1000"})
    post(client, {"kind": "cash_transfer", "date": "2026-11-21", "warehouse_id": pkr, "destination_id": ktm, "amount": "3000",
                  "from_account": "1000", "to_account": "1000"})
    for wh, rent in ((ktm, "15000"), (pkr, "8000")):
        post(client, {"kind": "expense", "date": "2026-11-28", "warehouse_id": wh, "amount": rent, "expense_account": "6100", "account": "1000"})
    # A one-off customer pays a Pokhara credit sale in full, returns it, and is refunded there.
    c3 = make(client, "contacts", {"name": "Butwal Traders", "kind": "customer"})["id"]
    paid = post(client, {"kind": "sale", "date": str(end), "contact_id": c3, "warehouse_id": pkr, "lines": [{"product_id": rice, "quantity": "2", "unit_price": "1550"}]})
    post(client, {"kind": "receipt", "date": str(end), "contact_id": c3, "amount": paid["total"], "account": "1010", "allocations": [{"document_id": paid["id"], "amount": paid["total"]}]})
    ret = post(client, {"kind": "sale_return", "date": str(end), "contact_id": c3, "reference_id": paid["id"], "lines": [{"product_id": rice, "quantity": "2"}]})
    refund = post(client, {"kind": "payment", "date": str(end), "contact_id": c3, "warehouse_id": pkr, "refund": True, "amount": ret["total"], "account": "1010"})
    # A receipt that bounced, reversed with the app's own action.
    bounced = receipts[1]
    r = client.post(f"/api/v1/documents/{bounced['id']}/reverse", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 200, r.text
    # An accountant's journal that touches both warehouses, each half balanced on its own.
    post(client, {"kind": "journal", "date": str(end), "warehouse_id": ktm, "entries": [
        {"account": "6200", "debit": "500", "warehouse_id": ktm}, {"account": "1000", "credit": "500", "warehouse_id": ktm},
        {"account": "6200", "debit": "250.25", "warehouse_id": pkr}, {"account": "1000", "credit": "250.25", "warehouse_id": pkr}]})
    post(client, {"kind": "stock_adjustment", "date": str(end), "warehouse_id": pkr, "adjustment": "decrease", "lines": [{"product_id": oil, "quantity": "2"}]})
    docs = [x for x in client.get("/api/v1/documents?limit=1000").json() if x["status"] == "posted"]
    return {"start": start, "end": end, "ktm": ktm, "pkr": pkr, "rice": rice, "oil": oil, "c1": c1, "c2": c2, "supplier": supplier,
            "sales": sales, "receipts": receipts, "advance": advance, "bounced": bounced, "refund": refund, "docs": docs}


def test_dataset_spans_both_warehouses_and_two_months(shops):
    docs = shops["docs"]
    assert len(docs) >= 50
    assert {d["warehouse_id"] for d in docs} >= {shops["ktm"], shops["pkr"]}
    assert {d["date"][:7] for d in docs} >= {"2026-10", "2026-11", "2026-12"}


def test_receipt_lands_in_its_invoices_warehouse(client, shops):
    for receipt in shops["receipts"]:
        invoice = client.get(f"/api/v1/documents/{receipt['payload']['allocations'][0]['document_id']}").json()
        assert receipt["warehouse_id"] == invoice["warehouse_id"]


def test_each_warehouses_ledger_balances(client, shops):
    per = defaultdict(D)
    for wh, *_rest, amount in ledger(client):
        assert wh, "every line has a warehouse"
        per[wh] += amount
    assert set(per) == {shops["ktm"], shops["pkr"]}
    assert all(v == 0 for v in per.values()), dict(per)


def test_between_warehouses_account_nets_to_zero_for_the_company(client, shops):
    assert sum((amt for _wh, account, _c, amt in ledger(client) if account == "1900"), ZERO) == 0


@pytest.mark.parametrize("which", ["ktm", "pkr", None])
def test_trial_balance_per_warehouse_balances_and_matches_ledger(client, shops, which):
    wh = shops[which] if which else None
    tb = client.get("/api/v1/reports/trial-balance", params={"end": str(shops["end"]), **({"warehouse": wh} if wh else {})}).json()
    assert sum(D(x["debit"]) for x in tb) == sum(D(x["credit"]) for x in tb)
    recomputed = defaultdict(D)
    for line_wh, account, _c, amount in ledger(client):
        if wh in (None, line_wh):
            recomputed[account] += amount
    for row in tb:
        assert D(row["debit"]) - D(row["credit"]) == recomputed[row["account"]], row
    assert {r["account"] for r in tb if D(r["debit"]) or D(r["credit"])} == {a for a, v in recomputed.items() if v}


def test_warehouse_trial_balances_add_up_to_the_company(client, shops):
    def tb(params):
        return {x["account"]: D(x["debit"]) - D(x["credit"]) for x in client.get("/api/v1/reports/trial-balance", params={"end": str(shops["end"]), **params}).json()}
    whole, ktm, pkr = tb({}), tb({"warehouse": shops["ktm"]}), tb({"warehouse": shops["pkr"]})
    for account in set(whole) | set(ktm) | set(pkr):
        assert whole.get(account, ZERO) == ktm.get(account, ZERO) + pkr.get(account, ZERO), account


@pytest.mark.parametrize("which", ["ktm", "pkr", None])
def test_balance_sheet_per_warehouse_balances(client, shops, which):
    params = {"start": str(shops["start"]), "end": str(shops["end"]), **({"warehouse": shops[which]} if which else {})}
    fs = client.get("/api/v1/reports/financial-statements", params=params).json()
    bs = fs["balance_sheet"]
    assert bs["balanced"] is True
    assert D(bs["total_assets"]) == D(bs["total_liabilities_equity"])


def test_warehouse_profits_add_up_to_the_company(client, shops):
    def net(extra):
        return D(client.get("/api/v1/reports/financial-statements", params={"start": str(shops["start"]), "end": str(shops["end"]), **extra}).json()["profit_loss"]["net_profit"])
    assert net({}) == net({"warehouse": shops["ktm"]}) + net({"warehouse": shops["pkr"]})


def test_stock_value_ties_to_inventory_ledger_in_each_warehouse(client, shops):
    stock = defaultdict(D)
    with client.app.state.session_factory() as db:
        for row in db.scalars(select(m.Stock)):
            stock[row.warehouse_id] += row.value
    books = defaultdict(D)
    for wh, account, _c, amount in ledger(client):
        if account == "1200":
            books[wh] += amount
    for wh in (shops["ktm"], shops["pkr"]):
        assert q(stock[wh]) == books[wh], (wh, stock[wh], books[wh])


def test_receivables_tie_to_open_invoices_in_each_warehouse(client, shops):
    for wh in (shops["ktm"], shops["pkr"]):
        books = sum((amt for line_wh, account, _c, amt in ledger(client) if account == "1100" and line_wh == wh), ZERO)
        aging = client.get("/api/v1/reports/aging", params={"warehouse": wh, "kind": "sale"}).json()
        open_total = sum((D(x["amount"]) for x in (aging["rows"] if isinstance(aging, dict) else aging)), ZERO)
        unallocated = ZERO
        for contact in (shops["c1"], shops["c2"]):
            unallocated += D(client.get(f"/api/v1/contacts/{contact}/statement", params={"warehouse": wh}).json()["unallocated"])
        assert books == open_total - unallocated, (wh, books, open_total, unallocated)


def test_summary_self_checks_pass_per_warehouse(client, shops):
    for wh in (shops["ktm"], shops["pkr"], None):
        checks = client.get("/api/v1/reports/summary", params={"warehouse": wh} if wh else {}).json()["checks"]
        assert all(checks.values()), (wh, checks)


def test_bounced_receipt_reversed_in_its_own_warehouse(client, shops):
    with client.app.state.session_factory() as db:
        original = db.get(m.Document, shops["bounced"]["id"])
        reversal = db.scalar(select(m.Document).where(m.Document.reference_id == original.id, m.Document.kind == "journal"))
        lines = db.scalars(select(m.LedgerLine).join(m.Journal).where(m.Journal.document_id == reversal.id)).all()
        assert reversal.warehouse_id == original.warehouse_id
        assert {x.warehouse_id for x in lines} == {original.warehouse_id}
    invoice_id = shops["bounced"]["payload"]["allocations"][0]["document_id"]
    assert D(client.get(f"/api/v1/documents/{invoice_id}").json()["outstanding"]) > 0


def test_periods_add_up_per_warehouse(client, shops):
    def pl(start, end):
        return D(client.get("/api/v1/reports/financial-statements", params={"start": start, "end": end, "warehouse": shops["pkr"]}).json()["profit_loss"]["net_profit"])
    assert pl("2026-10-01", "2026-10-31") + pl("2026-11-01", "2026-11-30") == pl("2026-10-01", "2026-11-30")
    assert pl("2026-10-01", "2026-11-30") == pl("2026-10-01", "2026-11-30")


# ---------------------------------------------------------------- warehouse rules on money

def test_advance_cannot_settle_another_warehouses_invoice(client, shops):
    target = next(s for s in shops["sales"][shops["ktm"]] if s["contact_id"] == shops["c1"] and not s["payload"].get("cash_sale"))
    r = client.post(f"/api/v1/payments/{shops['advance']['id']}/allocate", json={"allocations": [{"document_id": target["id"], "amount": "100"}]})
    assert r.status_code == 409, r.text


def test_one_receipt_for_invoices_in_two_warehouses_is_refused_whole(client, shops):
    a = next(s for s in shops["sales"][shops["ktm"]] if s["contact_id"] == shops["c1"] and not s["payload"].get("cash_sale"))
    b = next(s for s in shops["sales"][shops["pkr"]] if s["contact_id"] == shops["c1"] and not s["payload"].get("cash_sale"))
    before = len(ledger(client))
    doc = draft(client, {"kind": "receipt", "date": str(shops["end"]), "contact_id": shops["c1"], "amount": "20", "account": "1000",
                         "allocations": [{"document_id": a["id"], "amount": "10"}, {"document_id": b["id"], "amount": "10"}]})
    r = try_post(client, doc["id"])
    assert r.status_code in (409, 422), r.text
    assert len(ledger(client)) == before


@pytest.mark.parametrize("bad", [
    {"amount": "0"}, {"amount": "-100"}, {"destination_id": "same"}, {"to_account": "1200"}, {"from_account": "4000"},
])
def test_moving_money_rejects_bad_input(client, shops, bad):
    data = {"kind": "cash_transfer", "date": str(shops["end"]), "warehouse_id": shops["ktm"], "destination_id": shops["pkr"],
            "amount": "100", "from_account": "1000", "to_account": "1000", **bad}
    if data["destination_id"] == "same":
        data["destination_id"] = shops["ktm"]
    before = len(ledger(client))
    r = client.post("/api/v1/documents", json=data)
    if r.status_code == 201:
        r = try_post(client, r.json()["id"])
    assert r.status_code in (403, 409, 422), (bad, r.status_code, r.text)
    assert len(ledger(client)) == before


def test_money_without_a_warehouse_is_not_guessed(client, shops):
    doc = draft(client, {"kind": "expense", "date": str(shops["end"]), "amount": "100", "expense_account": "6200", "account": "1000"})
    r = try_post(client, doc["id"])
    assert r.status_code == 422 and "warehouse" in r.text.lower(), r.text


def test_owner_cannot_view_another_companys_warehouse(client, shops):
    rival = second_company(client)
    foreign = rival.get("/api/v1/warehouses").json()[0]["id"]
    for path in ["/api/v1/documents", "/api/v1/stock", "/api/v1/reports/trial-balance", "/api/v1/contacts"]:
        assert client.get(path, params={"warehouse": foreign}).status_code == 404, path


# ---------------------------------------------------------------- staff held to their warehouse

@pytest.fixture
def pkr_staff(client, shops):
    return {role: staff(client, role, shops["pkr"], f"{role.lower()}@pkr.np") for role in ("Sales", "Warehouse", "Viewer")}


def ktm_numbers(shops):
    return {d["number"] for d in shops["docs"] if d["warehouse_id"] == shops["ktm"] and d["kind"] not in ("transfer", "cash_transfer")}


@pytest.mark.parametrize("role", ["Sales", "Warehouse", "Viewer"])
def test_staff_lists_hold_nothing_from_the_other_warehouse(client, shops, pkr_staff, role):
    who = pkr_staff[role]
    numbers = ktm_numbers(shops)
    docs = who.get("/api/v1/documents", params={"limit": 1000, "warehouse": shops["ktm"]})
    assert docs.status_code == 200
    assert not numbers & {d["number"] for d in docs.json()}
    stock = who.get("/api/v1/stock", params={"warehouse": shops["ktm"]}).json()
    assert {x["warehouse_id"] for x in stock} <= {shops["pkr"]}
    moves = who.get("/api/v1/stock/movements", params={"warehouse": shops["ktm"]}).json()
    assert {x["warehouse_id"] for x in moves} <= {shops["pkr"]}


@pytest.mark.parametrize("role", ["Sales", "Viewer"])
def test_staff_money_views_are_their_warehouses(client, shops, pkr_staff, role):
    who = pkr_staff[role]
    mine = {c["id"]: c["balance"] for c in who.get("/api/v1/contacts", params={"warehouse": shops["ktm"]}).json() if "balance" in c}
    owner_view = {c["id"]: c["balance"] for c in client.get("/api/v1/contacts", params={"warehouse": shops["pkr"]}).json()}
    assert mine and all(owner_view[k] == v for k, v in mine.items())
    aging = who.get("/api/v1/reports/aging", params={"kind": "sale", "warehouse": shops["ktm"]})
    if aging.status_code == 200:
        body = aging.json()
        rows = body["rows"] if isinstance(body, dict) else body
        assert not ktm_numbers(shops) & {x.get("number") for x in rows}
    st = who.get(f"/api/v1/contacts/{shops['c1']}/statement", params={"warehouse": shops["ktm"]}).json()
    assert not ktm_numbers(shops) & {d["number"] for d in st["documents"]}


def test_viewer_reports_are_their_warehouses(client, shops, pkr_staff):
    viewer = pkr_staff["Viewer"]
    for path in ["/api/v1/reports/trial-balance", "/api/v1/reports/financial-statements", "/api/v1/reports/summary", "/api/v1/journals",
                 "/api/v1/reports/margins", "/api/v1/reports/inventory"]:
        as_viewer = viewer.get(path, params={"warehouse": shops["ktm"]})
        as_owner = client.get(path, params={"warehouse": shops["pkr"]})
        assert as_viewer.status_code == 200, (path, as_viewer.text)
        a, b = as_viewer.json(), as_owner.json()
        if isinstance(a, dict):
            a.pop("as_of", None); b.pop("as_of", None)  # a timestamp, different on every call
        assert a == b, path


def test_viewer_gets_no_workbook_and_insights_are_their_warehouse(client, shops, pkr_staff):
    viewer = pkr_staff["Viewer"]
    # The workbook is for Owners and Accountants; a Viewer is refused outright, which leaks nothing.
    assert viewer.get("/api/v1/exports/workbook", params={"warehouse": shops["ktm"]}).status_code == 403
    mine, owners = viewer.get("/api/v1/insights").json(), client.get("/api/v1/insights", params={"warehouse": shops["pkr"]}).json()
    mine.pop("as_of", None); owners.pop("as_of", None)  # a timestamp, different on every call
    assert mine == owners


@pytest.mark.parametrize("role", ["Sales", "Warehouse", "Viewer"])
def test_staff_cannot_open_the_other_warehouses_records(client, shops, pkr_staff, role):
    who = pkr_staff[role]
    sale = shops["sales"][shops["ktm"]][0]
    for path in [f"/api/v1/documents/{sale['id']}", f"/api/v1/documents/{sale['id']}/pdf", f"/api/v1/documents/{sale['id']}/ticket"]:
        assert who.get(path).status_code == 404, (role, path)
    assert who.post("/api/v1/jobs", json={"kind": "pdf", "document_id": sale["id"]}).status_code in (403, 404)


def test_sales_staff_cannot_record_or_change_in_the_other_warehouse(client, shops, pkr_staff):
    sales = pkr_staff["Sales"]
    r = sales.post("/api/v1/documents", json={"kind": "sale", "date": str(shops["end"]), "warehouse_id": shops["ktm"], "contact_id": shops["c1"],
                                              "lines": [{"product_id": shops["rice"], "quantity": "1", "unit_price": "1500"}]})
    assert r.status_code == 403
    ktm_draft = draft(client, {"kind": "sale", "date": str(shops["end"]), "warehouse_id": shops["ktm"], "contact_id": shops["c1"],
                               "lines": [{"product_id": shops["rice"], "quantity": "1", "unit_price": "1500"}]})
    assert sales.patch(f"/api/v1/documents/{ktm_draft['id']}", json={"notes": "x"}, headers={"If-Match": "1"}).status_code == 404
    assert try_post(sales, ktm_draft["id"]).status_code == 404
    ktm_receipt = next(x for x in shops["receipts"] if x["warehouse_id"] == shops["ktm"] and x["id"] != shops["bounced"]["id"])
    assert sales.post(f"/api/v1/documents/{ktm_receipt['id']}/reverse", headers={"Idempotency-Key": str(uuid.uuid4())}).status_code == 404
    # A receipt in their own warehouse that settles the other warehouse's invoice is refused.
    target = next(s for s in shops["sales"][shops["ktm"]] if not s["payload"].get("cash_sale"))
    r = sales.post("/api/v1/documents", json={"kind": "receipt", "date": str(shops["end"]), "contact_id": target["contact_id"], "amount": "10",
                                              "account": "1000", "allocations": [{"document_id": target["id"], "amount": "10"}]})
    assert r.status_code in (403, 404)


def test_sales_staff_cannot_reverse_a_receipt_even_in_their_warehouse(client, shops, pkr_staff):
    own = next(x for x in shops["receipts"] if x["warehouse_id"] == shops["pkr"] and x["id"] != shops["bounced"]["id"])
    before = len(ledger(client))
    r = pkr_staff["Sales"].post(f"/api/v1/documents/{own['id']}/reverse", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 403, r.text
    assert len(ledger(client)) == before


def test_warehouse_staff_moves_stock_out_but_not_in(client, shops, pkr_staff):
    keeper = pkr_staff["Warehouse"]
    out = keeper.post("/api/v1/documents", json={"kind": "transfer", "date": str(shops["end"]), "warehouse_id": shops["pkr"], "destination_id": shops["ktm"],
                                                 "lines": [{"product_id": shops["oil"], "quantity": "1"}]})
    assert out.status_code == 201, out.text
    pull = keeper.post("/api/v1/documents", json={"kind": "transfer", "date": str(shops["end"]), "warehouse_id": shops["ktm"], "destination_id": shops["pkr"],
                                                  "lines": [{"product_id": shops["oil"], "quantity": "1"}]})
    assert pull.status_code == 403
    assert keeper.post("/api/v1/documents", json={"kind": "cash_transfer", "date": str(shops["end"]), "warehouse_id": shops["pkr"], "destination_id": shops["ktm"],
                                                  "amount": "10", "from_account": "1000", "to_account": "1000"}).status_code == 403


def test_staff_cannot_reassign_themselves(client, shops, pkr_staff):
    sales = pkr_staff["Sales"]
    me = sales.get("/api/v1/me").json()
    assert sales.patch(f"/api/v1/users/{me['id']}", json={"warehouse_id": None}).status_code == 403
    assert sales.get("/api/v1/me").json()["warehouse_id"] == shops["pkr"]


# ---------------------------------------------------------------- product setup (units, SKU, category)

def test_import_whose_generated_sku_is_taken_before_commit_fails_cleanly(client):
    preview = client.post("/api/v1/imports/preview", json={"kind": "products", "csv": "name,category\nWhite tile,Tiles\n"}).json()
    assert preview["rows"][0]["sku"] == "TIL-0001"
    assert make(client, "products", {"name": "Grey tile", "category": "Tiles"})["sku"] == "TIL-0001"
    r = client.post(f"/api/v1/imports/{preview['id']}/commit", headers={"Idempotency-Key": "commit-taken-sku"})
    assert r.status_code in (409, 422), r.text
    assert [p["name"] for p in client.get("/api/v1/products").json()] == ["Grey tile"]


def test_unit_removed_after_preview_is_not_imported(client):
    assert client.put("/api/v1/company/units", json={"units": ["piece", "kg", "quintal", "sq ft", "sq m"], "default_unit": "piece"}).status_code == 200
    preview = client.post("/api/v1/imports/preview", json={"kind": "products", "csv": "name,unit\nCement,quintal\n"}).json()
    assert preview["valid"], preview
    assert client.put("/api/v1/company/units", json={"units": ["piece", "kg", "sq ft", "sq m"], "default_unit": "piece"}).status_code == 200
    r = client.post(f"/api/v1/imports/{preview['id']}/commit", headers={"Idempotency-Key": "commit-removed-unit"})
    listed = [p["unit"] for p in client.get("/api/v1/products").json()]
    units = client.get("/api/v1/me").json()["company"]["units"]
    assert r.status_code == 422 and "quintal" in r.json()["detail"], (r.status_code, r.text)
    assert listed == [] and "quintal" not in units, (listed, units)


def test_sku_and_category_input_edges(client):
    assert client.post("/api/v1/products", json={"name": "Tile", "category": "   "}).status_code == 422
    assert client.post("/api/v1/products", json={"name": "Tile", "sku": "x" * 61}).status_code == 422
    r = client.post("/api/v1/products", json={"name": "Tile", "category": "<b>Tiles</b>", "sku": "  "})
    assert r.status_code == 201 and r.json()["sku"] == "BTI-0001" and r.json()["category"] == "<b>Tiles</b>"
    assert client.get("/api/v1/products/next-sku", params={"category": "x" * 81}).status_code == 422


def test_sixty_one_units_are_refused(client):
    many = [f"u{i}" for i in range(59)] + ["sq ft", "sq m"]
    assert client.put("/api/v1/company/units", json={"units": many, "default_unit": "u0"}).status_code == 422


@pytest.mark.parametrize("role", ["Sales", "Viewer"])
def test_roles_without_product_rights_cannot_see_next_sku_or_change_units(client, role):
    r = client.post("/api/v1/users", json={"name": "Someone", "email": f"{role}@x.np", "password": STAFF_PASSWORD, "role": role})
    assert r.status_code == 201
    other = TestClient(client.app)
    sign_in(other, f"{role}@x.np", STAFF_PASSWORD)
    assert other.get("/api/v1/products/next-sku").status_code == 403
    assert other.put("/api/v1/company/units", json={"units": ["piece", "sq ft", "sq m"], "default_unit": "piece"}).status_code == 403
    assert other.post("/api/v1/products", json={"name": "Tile"}).status_code == 403


# ---------------------------------------------------------------- moving stock and money: edges

@pytest.fixture
def two(client):
    """Small two-warehouse company: 10 bags of rice and Rs. 5,000 cash in Kathmandu, nothing in Pokhara."""
    ktm = client.get("/api/v1/warehouses").json()[0]["id"]
    pkr = make(client, "warehouses", {"name": "Pokhara warehouse", "branch": "Pokhara"})["id"]
    rice = make(client, "products", {"name": "Rice 25kg", "sku": "RICE", "unit": "bag", "sale_price": "1500"})["id"]
    day = str(today())
    post(client, {"kind": "opening_balance", "date": day, "warehouse_id": ktm, "entries": [{"account": "1000", "debit": "5000"}, {"account": "3000", "credit": "5000"}]})
    post(client, {"kind": "opening_stock", "date": day, "warehouse_id": ktm, "lines": [{"product_id": rice, "quantity": "10", "unit_price": "1200"}]})
    return {"ktm": ktm, "pkr": pkr, "rice": rice, "day": day}


def stock_of(client, product, warehouse):
    rows = [r for r in client.get("/api/v1/stock").json() if r["product_id"] == product and r["warehouse_id"] == warehouse]
    return D(rows[0]["quantity"]) if rows else ZERO


def test_moving_more_stock_than_held_is_refused_and_changes_nothing(client, two):
    doc = draft(client, {"kind": "transfer", "date": two["day"], "warehouse_id": two["ktm"], "destination_id": two["pkr"],
                         "lines": [{"product_id": two["rice"], "quantity": "11"}]})
    r = try_post(client, doc["id"])
    assert r.status_code == 409, r.text
    assert stock_of(client, two["rice"], two["ktm"]) == 10 and stock_of(client, two["rice"], two["pkr"]) == 0
    assert client.get(f"/api/v1/documents/{doc['id']}").json()["status"] == "draft"


def test_moving_stock_to_the_same_warehouse_is_refused(client, two):
    r = client.post("/api/v1/documents", json={"kind": "transfer", "date": two["day"], "warehouse_id": two["ktm"], "destination_id": two["ktm"],
                                                "lines": [{"product_id": two["rice"], "quantity": "1"}]}, headers={"Idempotency-Key": str(uuid.uuid4())})
    if r.status_code in (200, 201):
        r = try_post(client, r.json()["id"])
    assert r.status_code == 422, r.text
    assert stock_of(client, two["rice"], two["ktm"]) == 10


@pytest.mark.parametrize("kind", ["transfer", "cash_transfer"])
def test_cannot_move_into_another_companys_warehouse(client, two, kind):
    rival = second_company(client)
    theirs = rival.get("/api/v1/warehouses").json()[0]["id"]
    body = {"kind": kind, "date": two["day"], "warehouse_id": two["ktm"], "destination_id": theirs}
    body.update({"lines": [{"product_id": two["rice"], "quantity": "1"}]} if kind == "transfer" else {"amount": "100", "from_account": "1000", "to_account": "1000"})
    r = client.post("/api/v1/documents", json=body, headers={"Idempotency-Key": str(uuid.uuid4())})
    if r.status_code in (200, 201):
        r = try_post(client, r.json()["id"])
    assert r.status_code == 404, r.text
    assert rival.get("/api/v1/stock").json() == []
    assert rival.get("/api/v1/reports/summary").json()["cash"] == "0.00"


@pytest.mark.parametrize("kind", ["transfer", "cash_transfer"])
def test_locked_period_refuses_moves_between_warehouses(client, two, kind):
    locked = today() - timedelta(days=1)
    assert client.post("/api/v1/periods/lock", json={"through": str(locked)}).status_code == 200
    body = {"kind": kind, "date": str(locked), "warehouse_id": two["ktm"], "destination_id": two["pkr"]}
    body.update({"lines": [{"product_id": two["rice"], "quantity": "1"}]} if kind == "transfer" else {"amount": "100", "from_account": "1000", "to_account": "1000"})
    r = client.post("/api/v1/documents", json=body, headers={"Idempotency-Key": str(uuid.uuid4())})
    if r.status_code in (200, 201):
        r = try_post(client, r.json()["id"])
    assert r.status_code in (409, 422), r.text
    assert stock_of(client, two["rice"], two["pkr"]) == 0


def test_moved_money_and_stock_balance_in_both_warehouses(client, two):
    post(client, {"kind": "transfer", "date": two["day"], "warehouse_id": two["ktm"], "destination_id": two["pkr"], "lines": [{"product_id": two["rice"], "quantity": "3.3333"}]})
    post(client, {"kind": "cash_transfer", "date": two["day"], "warehouse_id": two["ktm"], "destination_id": two["pkr"], "amount": "1234.56", "from_account": "1000", "to_account": "1000"})
    totals = defaultdict(lambda: ZERO)
    by_account = defaultdict(lambda: ZERO)
    for wh, account, _, amount in ledger(client):
        totals[wh] += amount
        by_account[(wh, account)] += amount
    assert all(v == 0 for v in totals.values()), dict(totals)
    assert by_account[(two["pkr"], "1000")] == D("1234.56")
    assert by_account[(two["ktm"], "1900")] + by_account[(two["pkr"], "1900")] == 0
    # The stock value booked in each warehouse equals what the stock screen says it holds there.
    for wh in (two["ktm"], two["pkr"]):
        held = sum(D(r["value"]) for r in client.get("/api/v1/stock").json() if r["warehouse_id"] == wh)
        assert by_account[(wh, "1200")] == held, wh


def test_warehouse_name_rules(client):
    blank = client.post("/api/v1/warehouses", json={"name": "   ", "branch": "Pokhara"})
    assert blank.status_code == 422, blank.text
    first = client.post("/api/v1/warehouses", json={"name": "Pokhara warehouse", "branch": "Pokhara"})
    again = client.post("/api/v1/warehouses", json={"name": "pokhara warehouse ", "branch": "Pokhara"})
    assert first.status_code == 201
    # A second name that differs only in capitals or spacing would make every warehouse picker ambiguous.
    assert again.status_code == 409 and "Pokhara warehouse" in again.json()["detail"], again.text
    spaced = client.post("/api/v1/warehouses", json={"name": "Pokhara   Warehouse", "branch": "Pokhara"})
    assert spaced.status_code == 409, spaced.text
    names = [w["name"] for w in client.get("/api/v1/warehouses").json()]
    assert sum(n.lower() == "pokhara warehouse" for n in names) == 1, names


@pytest.mark.skipif(not __import__("os").getenv("HISAAB_TEST_DATABASE_URL"), reason="PostgreSQL-only concurrency test")
def test_two_people_adding_products_without_skus_at_once(client):
    from concurrent.futures import ThreadPoolExecutor
    def add(i):
        return client.post("/api/v1/products", json={"name": f"Tile {i}", "category": "Tiles", "sale_price": "10"})
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(add, range(4)))
    assert [r.status_code for r in results] == [201] * 4, [r.text for r in results]
    skus = sorted(r.json()["sku"] for r in results)
    assert skus == ["TIL-0001", "TIL-0002", "TIL-0003", "TIL-0004"], skus


@pytest.mark.skipif(not __import__("os").getenv("HISAAB_TEST_DATABASE_URL"), reason="PostgreSQL-only concurrency test")
def test_two_transfers_draining_one_stock_at_once(client, two):
    from concurrent.futures import ThreadPoolExecutor
    ids = [draft(client, {"kind": "transfer", "date": two["day"], "warehouse_id": two["ktm"], "destination_id": two["pkr"],
                          "lines": [{"product_id": two["rice"], "quantity": "7"}]})["id"] for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(lambda i: try_post(client, i).status_code, ids))
    assert codes == [200, 409], codes
    assert stock_of(client, two["rice"], two["ktm"]) == 3 and stock_of(client, two["rice"], two["pkr"]) == 7


def test_category_spelling_can_be_corrected(client):
    tile = make(client, "products", {"name": "Grey tile", "category": "tiles", "sale_price": "10"})
    body = {k: v for k, v in tile.items() if k != "id"}
    r = client.put(f"/api/v1/products/{tile['id']}", json={**body, "category": "Tiles"})
    assert r.status_code == 200, r.text
    assert [p["category"] for p in client.get("/api/v1/products").json()] == ["Tiles"]


def test_one_import_with_two_spellings_of_a_new_category_makes_one(client):
    preview = client.post("/api/v1/imports/preview", json={"kind": "products", "csv": "name,category\nWhite tile,Tiles\nGrey tile,tiles\n"}).json()
    assert preview["valid"], preview
    assert client.post(f"/api/v1/imports/{preview['id']}/commit", headers={"Idempotency-Key": "commit-two-spellings"}).status_code == 200
    assert {p["category"] for p in client.get("/api/v1/products").json()} == {"Tiles"}


def test_conflict_message_when_generated_sku_is_taken_at_commit(client):
    preview = client.post("/api/v1/imports/preview", json={"kind": "products", "csv": "name,category\nWhite tile,Tiles\n"}).json()
    make(client, "products", {"name": "Grey tile", "category": "Tiles"})
    r = client.post(f"/api/v1/imports/{preview['id']}/commit", headers={"Idempotency-Key": "commit-taken-sku-msg"})
    assert r.status_code == 409, r.text
    assert "TIL-0001" in r.json()["detail"] and "again" in r.json()["detail"], r.text
