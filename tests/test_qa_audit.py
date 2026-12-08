"""QA audit: accounting invariants on a realistic dataset, plus regression tests for audit findings.

Every test builds its own throwaway company (SQLite file, or a fresh PostgreSQL database when
HISAAB_TEST_DATABASE_URL is set), so nothing here touches real data.
Tests marked xfail(strict=True) reproduce a confirmed bug from QA_REPORT.md: they fail today and
will start "passing unexpectedly" (and so fail the run) once the bug is fixed, which is the cue
to delete the marker.
"""
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_HALF_UP

import nepali_datetime as nd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from api.calendar import today

CENT = D("0.01")


def q(value):
    return D(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def make(client, path, payload):
    r = client.post(f"/api/v1/{path}", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def draft(client, data):
    r = client.post("/api/v1/documents", json=data)
    assert r.status_code == 201, r.text
    return r.json()


def post(client, data):
    doc = draft(client, data)
    r = client.post(f"/api/v1/documents/{doc['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 200, (data["kind"], data["date"], r.text)
    return r.json()


def vat_on(client):
    me = client.get("/api/v1/me").json()["company"]
    r = client.put("/api/v1/company", json={"name": me["name"], "pan": me["pan"] or "", "address": me["address"] or "", "phone": me["phone"] or "", "email": me["email"] or "", "invoice_note": me["invoice_note"] or "", "vat_registered": True})
    assert r.status_code == 200, r.text


def second_company(client, name="Rival Traders", email="owner@rival.np"):
    other = TestClient(client.app)
    r = other.post("/api/v1/auth/register", json={"company": name, "name": "Rival Owner", "email": email, "password": "Rival-password-2026!"})
    assert r.status_code == 201, r.text
    return other


# ---------------------------------------------------------------- realistic dataset

@pytest.fixture
def books(client):
    """50+ mixed postings from 1 Oct to today: opening balances, stock, purchases, VAT and non-VAT sales,
    partial payments, an over-payment, expenses, returns (refunds), a reversed (voided) journal."""
    end = today()
    start = date(2026, 10, 1)
    assert end >= date(2026, 12, 8), "dataset needs the clock at or after 8 Dec 2026"
    vat_on(client)
    rice = make(client, "products", {"name": "Rice 25kg", "sku": "RICE", "unit": "bag", "sale_price": "1500"})["id"]
    oil = make(client, "products", {"name": "Oil 1L", "sku": "OIL", "unit": "bottle", "sale_price": "265"})["id"]
    delivery = make(client, "products", {"name": "Delivery", "sku": "DLV", "unit": "trip", "sale_price": "300", "track_stock": False})["id"]
    c1 = make(client, "contacts", {"name": "Pokhara Stores", "kind": "customer", "credit_days": 30})["id"]
    c2 = make(client, "contacts", {"name": "Lalitpur Mart", "kind": "customer", "credit_days": 15})["id"]
    supplier = make(client, "contacts", {"name": "Nepal Supply", "kind": "supplier"})["id"]
    wh = client.get("/api/v1/warehouses").json()[0]["id"]

    post(client, {"kind": "opening_balance", "date": str(start), "entries": [
        {"account": "1000", "debit": "50000"}, {"account": "1010", "debit": "100000"}, {"account": "3000", "credit": "150000"}]})
    post(client, {"kind": "opening_stock", "date": str(start), "warehouse_id": wh, "lines": [
        {"product_id": rice, "quantity": "100", "unit_price": "1200"}, {"product_id": oil, "quantity": "400", "unit_price": "200"}]})
    gr = post(client, {"kind": "goods_receipt", "date": "2026-10-03", "contact_id": supplier, "warehouse_id": wh, "lines": [
        {"product_id": rice, "quantity": "60", "unit_price": "1250"}]})
    bill = post(client, {"kind": "purchase_bill", "date": "2026-10-04", "contact_id": supplier, "reference_id": gr["id"]})
    post(client, {"kind": "payment", "date": "2026-10-10", "contact_id": supplier, "amount": "30000", "account": "1010",
                  "allocations": [{"document_id": bill["id"], "amount": "30000"}]})
    post(client, {"kind": "payment", "date": "2026-11-02", "contact_id": supplier, "amount": "45000", "account": "1010",
                  "allocations": [{"document_id": bill["id"], "amount": "45000"}]})

    credit_sales, cash_sales = [], []
    day, n = date(2026, 10, 5), 0
    while day <= end and n < 34:
        n += 1
        customer = c1 if n % 2 else c2
        lines = [{"product_id": rice, "quantity": str(1 + n % 3), "unit_price": "1500", "discount": str(n % 4 * 25)},
                 {"product_id": oil, "quantity": str(2 + n % 5), "unit_price": "265.50"}]
        if n % 6 == 0:
            lines.append({"product_id": delivery, "quantity": "1", "unit_price": "300", "tax_rate": "0"})
        vat = n % 3 != 0
        for line in lines:
            line.setdefault("tax_rate", "13" if vat else "0")
        data = {"kind": "sale", "date": str(day), "contact_id": customer, "warehouse_id": wh, "lines": lines,
                "prices_include_vat": vat and n % 4 == 0, "cash_sale": n % 5 == 0, "account": "1010" if n % 10 == 0 else "1000"}
        (cash_sales if data["cash_sale"] else credit_sales).append(post(client, data))
        day += timedelta(days=2)

    # Partial payments, a full payment and one over-payment that stays as an advance.
    for i, sale in enumerate(credit_sales[:14]):
        pay_day = date.fromisoformat(sale["date"]) + timedelta(days=1)
        if pay_day > end:
            break
        amount = q(D(sale["total"]) / 2) if i % 3 else D(sale["total"])
        post(client, {"kind": "receipt", "date": str(pay_day), "contact_id": sale["contact_id"], "amount": str(amount), "account": "1000",
                      "allocations": [{"document_id": sale["id"], "amount": str(amount)}]})
    post(client, {"kind": "receipt", "date": "2026-11-20", "contact_id": c1, "amount": "5000", "account": "1010"})

    for month_day in ["2026-10-28", "2026-11-28"]:
        post(client, {"kind": "expense", "date": month_day, "amount": "25000", "expense_account": "6100", "account": "1010"})
        post(client, {"kind": "expense", "date": month_day, "amount": "1840.50", "expense_account": "6200", "account": "1000"})

    # Returns (refunds): a partial return on an unpaid credit sale and a full return of a cash sale.
    unpaid = credit_sales[-1]
    post(client, {"kind": "sale_return", "date": str(end), "contact_id": unpaid["contact_id"], "warehouse_id": wh, "reference_id": unpaid["id"],
                  "lines": [{"product_id": rice, "quantity": "1"}]})
    cash = cash_sales[-1]
    post(client, {"kind": "sale_return", "date": str(end), "contact_id": cash["contact_id"], "warehouse_id": wh, "reference_id": cash["id"],
                  "lines": [{"product_id": x["product_id"], "quantity": x["quantity"]} for x in cash["payload"]["lines"]]})

    # A wrong journal, then its reversal: the "voided" entry.
    wrong = post(client, {"kind": "journal", "date": "2026-11-15", "entries": [{"account": "6000", "debit": "999.99"}, {"account": "1000", "credit": "999.99"}]})
    post(client, {"kind": "journal", "date": "2026-11-16", "reference_id": wrong["id"], "entries": [{"account": "6000", "credit": "999.99"}, {"account": "1000", "debit": "999.99"}]})
    post(client, {"kind": "stock_adjustment", "date": str(end), "warehouse_id": wh, "adjustment": "decrease", "lines": [{"product_id": oil, "quantity": "3"}]})
    docs = client.get("/api/v1/documents?limit=1000").json()
    return {"start": start, "end": end, "docs": [x for x in docs if x["status"] == "posted"], "c1": c1, "c2": c2}


def statements(client, start, end):
    r = client.get(f"/api/v1/reports/financial-statements?start={start}&end={end}")
    assert r.status_code == 200, r.text
    return r.json()


def test_dataset_is_realistic(books):
    kinds = defaultdict(int)
    for doc in books["docs"]:
        kinds[doc["kind"]] += 1
    assert len(books["docs"]) >= 50, len(books["docs"])
    assert {"sale", "receipt", "payment", "expense", "sale_return", "journal", "purchase_bill", "goods_receipt"} <= set(kinds)
    months = {doc["date"][:7] for doc in books["docs"]}
    assert len(months) >= 2


def test_every_journal_balances_to_the_paisa(client, books):
    journals = client.get("/api/v1/journals").json()
    assert len(journals) >= 50
    for journal in journals:
        debit = sum(D(x["debit"]) for x in journal["entries"])
        credit = sum(D(x["credit"]) for x in journal["entries"])
        assert debit == credit, journal


def test_trial_balance_balances_and_matches_an_independent_recompute(client, books):
    tb = client.get(f"/api/v1/reports/trial-balance?end={books['end']}").json()
    assert sum(D(x["debit"]) for x in tb) == sum(D(x["credit"]) for x in tb)
    recomputed = defaultdict(D)
    for journal in client.get("/api/v1/journals").json():
        for x in journal["entries"]:
            recomputed[x["account"]] += D(x["debit"]) - D(x["credit"])
    for row in tb:
        assert D(row["debit"]) - D(row["credit"]) == recomputed[row["account"]], row


def test_balance_sheet_balances(client, books):
    bs = statements(client, books["start"], books["end"])["balance_sheet"]
    assert bs["balanced"] is True
    assert D(bs["total_assets"]) == D(bs["total_liabilities_equity"])
    assert sum(D(x["amount"]) for x in bs["assets"]) == D(bs["total_assets"])


def test_net_profit_equals_change_in_retained_earnings(client, books):
    before = statements(client, books["start"] - timedelta(days=30), books["start"] - timedelta(days=1))["balance_sheet"]["retained_earnings"]
    now = statements(client, books["start"], books["end"])
    assert D(now["profit_loss"]["net_profit"]) == D(now["balance_sheet"]["retained_earnings"]) - D(before)


def test_report_periods_add_up_and_repeat(client, books):
    whole = statements(client, "2026-10-01", "2026-11-30")
    oct_, nov = statements(client, "2026-10-01", "2026-10-31"), statements(client, "2026-11-01", "2026-11-30")
    assert D(oct_["profit_loss"]["net_profit"]) + D(nov["profit_loss"]["net_profit"]) == D(whole["profit_loss"]["net_profit"])
    for group in ["income", "expenses"]:
        for a, b, w in zip(oct_["profit_loss"][group], nov["profit_loss"][group], whole["profit_loss"][group]):
            assert D(a["amount"]) + D(b["amount"]) == D(w["amount"]), w
    tb = lambda s, e: {x["account"]: D(x["debit"]) - D(x["credit"]) for x in client.get(f"/api/v1/reports/trial-balance?start={s}&end={e}").json()}
    o, n, w = tb("2026-10-01", "2026-10-31"), tb("2026-11-01", "2026-11-30"), tb("2026-10-01", "2026-11-30")
    assert all(o[k] + n[k] == w[k] for k in w)
    assert statements(client, "2026-10-01", "2026-11-30") == whole
    assert client.get("/api/v1/reports/trial-balance").json() == client.get("/api/v1/reports/trial-balance").json()


def test_cash_flow_rolls_forward(client, books):
    for s, e in [("2026-10-01", "2026-10-31"), ("2026-11-01", str(books["end"])), ("2026-10-01", str(books["end"]))]:
        cf = statements(client, s, e)["cash_flow"]
        assert D(cf["opening"]) + D(cf["net_change"]) == D(cf["closing"]), (s, e, cf)
        assert D(cf["inflows"]) - D(cf["outflows"]) == D(cf["net_change"])


def test_invoice_totals_equal_lines_plus_vat_minus_discounts(books):
    sales = [x for x in books["docs"] if x["kind"] == "sale"]
    assert len(sales) >= 30
    for sale in sales:
        lines, payload = sale["payload"]["lines"], sale["payload"]
        assert sum(D(x["net"]) for x in lines) == D(payload["net"])
        assert sum(D(x["tax"]) for x in lines) == D(payload["tax"])
        assert D(payload["net"]) + D(payload["tax"]) == D(sale["total"])
        assert sum(D(x["total"]) for x in lines) == D(sale["total"])
        gross = [q(D(x["quantity"]) * D(x["unit_price"]) - D(x["discount"])) for x in lines]
        taxed = [g for g, x in zip(gross, lines) if D(x["tax_rate"]) == 13]
        if payload.get("prices_include_vat"):
            # Inclusive: the customer pays exactly what was typed; VAT is carved out of it.
            assert D(sale["total"]) == sum(gross)
            assert D(payload["tax"]) == sum(taxed) - q(sum(taxed) * 100 / 113)
        else:
            assert D(payload["net"]) == sum(gross)
            assert D(payload["tax"]) == q(sum(taxed) * D("0.13"))


def test_summary_self_checks_and_vat_ties_to_ledger(client, books):
    summary = client.get(f"/api/v1/reports/summary?start={books['start']}&end={books['end']}").json()
    assert summary["checks"] == {"journal_balanced": True, "inventory_reconciled": True}
    tb = {x["account"]: D(x["credit"]) - D(x["debit"]) for x in client.get(f"/api/v1/reports/trial-balance?start={books['start']}&end={books['end']}").json()}
    assert D(summary["vat_collected"]) == tb["2200"]
    sales = [x for x in books["docs"] if x["kind"] == "sale"]
    returns = [x for x in books["docs"] if x["kind"] == "sale_return"]
    assert tb["2200"] == sum(D(x["payload"]["tax"]) for x in sales) - sum(D(x["payload"]["tax"]) for x in returns)


def test_receivables_ledger_ties_to_open_invoices(client, books):
    """1100 balance = what open invoices still owe − unallocated customer receipts."""
    tb = {x["account"]: D(x["debit"]) - D(x["credit"]) for x in client.get("/api/v1/reports/trial-balance").json()}
    open_invoices = sum(D(x["outstanding"]) for x in books["docs"] if x["kind"] == "sale")
    statements_ = [client.get(f"/api/v1/contacts/{c}/statement").json() for c in [books["c1"], books["c2"]]]
    unallocated = sum(D(x["unallocated"]) for x in statements_)
    assert tb["1100"] == open_invoices - unallocated
    assert sum(D(x["balance"]) for x in statements_) == tb["1100"]


def test_every_posting_is_in_the_audit_trail(client, books):
    audit = client.get("/api/v1/audit").json()
    posted = {x["record_id"] for x in audit if x["action"] == "transaction.posted"}
    assert {x["id"] for x in books["docs"]} <= posted


def test_no_invoice_is_allocated_more_than_its_total(client, books):
    for doc in books["docs"]:
        if doc["kind"] == "sale":
            assert D(doc["outstanding"]) >= 0
            assert D(doc["outstanding"]) <= D(doc["total"])


# ---------------------------------------------------------------- money precision and validation

def test_money_is_decimal_exact(client, trading):
    vat_on(client)
    post(client, {"kind": "opening_stock", "date": trading["date"], "warehouse_id": trading["warehouse"], "lines": [{"product_id": trading["product"], "quantity": "10", "unit_price": "1000"}]})
    sale = post(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                         "lines": [{"product_id": trading["product"], "quantity": "3", "unit_price": "33.33", "tax_rate": "13"}]})
    assert (sale["payload"]["net"], sale["payload"]["tax"], sale["total"]) == ("99.99", "13.00", "112.99")
    tenth = make(client, "products", {"name": "Tenth", "sku": "T1", "sale_price": "0.1", "track_stock": False})["id"]
    fifth = make(client, "products", {"name": "Fifth", "sku": "T2", "sale_price": "0.2", "track_stock": False})["id"]
    small = post(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                          "lines": [{"product_id": tenth, "quantity": "1", "unit_price": "0.1"}, {"product_id": fifth, "quantity": "1", "unit_price": "0.2"}]})
    assert small["total"] == "0.30"


@pytest.mark.parametrize("bad", [
    {"unit_price": "-1"}, {"unit_price": "1.001"}, {"quantity": "0"}, {"quantity": "-2"}, {"discount": "-5"},
    {"unit_price": "NaN"}, {"unit_price": "Infinity"}, {"unit_price": "abc"}, {"quantity": "1e400"}, {"tax_rate": "101"},
])
def test_bad_line_values_are_rejected(client, trading, bad):
    line = {"product_id": trading["product"], "quantity": "1", "unit_price": "10", **bad}
    r = client.post("/api/v1/documents", json={"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"], "lines": [line]})
    assert r.status_code == 422, r.text


def test_largest_allowed_line_posts_or_fails_cleanly(client, trading):
    """Quantity ≤ 999,999,999 and price ≤ 99,999,999,999 are each allowed, but their product overflows NUMERIC(20,2)."""
    service = make(client, "products", {"name": "Big job", "sku": "BIG", "track_stock": False})["id"]
    doc = draft(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                         "lines": [{"product_id": service, "quantity": "999999999", "unit_price": "99999999999"}]})
    try:
        r = client.post(f"/api/v1/documents/{doc['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())})
    except Exception as exc:  # TestClient re-raises unhandled server errors: that is a 500 for a real client
        pytest.fail(f"server error instead of a validation message: {type(exc).__name__}: {exc}")
    assert r.status_code == 422, r.text  # BUG-004: refused with a message on every database
    assert "too large" in r.json()["detail"]


def test_text_is_trimmed_and_unicode_kept(client):
    c = make(client, "contacts", {"name": "  राम किराना & Sons <b>  ", "kind": "customer"})
    assert c["name"] == "राम किराना & Sons <b>"


# ---------------------------------------------------------------- dates

def test_leap_day_and_fiscal_year_boundary_numbering(client, trading):
    leap = post(client, {"kind": "expense", "date": "2024-02-29", "amount": "10", "account": "1000"})
    assert leap["date"] == "2024-02-29"
    new_year = nd.date(2083, 4, 1).to_datetime_date()  # 1 Shrawan 2083 BS: FY 2083/84 starts
    last = post(client, {"kind": "expense", "date": str(new_year - timedelta(days=1)), "amount": "10", "account": "1000"})
    first = post(client, {"kind": "expense", "date": str(new_year), "amount": "10", "account": "1000"})
    assert last["number"].startswith("EXP-2082/83-")
    assert first["number"] == "EXP-2083/84-00001"


def test_future_date_rejected_today_accepted(client, trading):
    ok = post(client, {"kind": "expense", "date": str(today()), "amount": "10", "account": "1000"})
    assert ok["status"] == "posted"
    doc = draft(client, {"kind": "expense", "date": str(today() + timedelta(days=1)), "amount": "10", "account": "1000"})
    r = client.post(f"/api/v1/documents/{doc['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 422


def test_locked_period_blocks_posting_and_imports(client, trading):
    locked = today() - timedelta(days=1)
    assert client.post("/api/v1/periods/lock", json={"through": str(locked)}).status_code == 200
    doc = draft(client, {"kind": "expense", "date": str(locked), "amount": "10", "account": "1000"})
    assert client.post(f"/api/v1/documents/{doc['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())}).status_code == 409
    batch = client.post("/api/v1/imports/preview", json={"kind": "opening_balances", "csv": f"date,account,debit,credit\n{locked},1000,10,0\n{locked},3000,0,10\n"}).json()
    assert batch["valid"]
    assert client.post(f"/api/v1/imports/{batch['id']}/commit", headers={"Idempotency-Key": str(uuid.uuid4())}).status_code == 409
    assert client.post("/api/v1/periods/lock", json={"through": str(locked - timedelta(days=5))}).status_code == 422


# ---------------------------------------------------------------- state transitions and resubmission

def test_double_submit_posts_once(client, trading):
    doc = draft(client, {"kind": "expense", "date": trading["date"], "amount": "250", "account": "1000"})
    path = f"/api/v1/documents/{doc['id']}/post"
    first = client.post(path, headers={"Idempotency-Key": "double-click-1"})
    again = client.post(path, headers={"Idempotency-Key": "double-click-1"})
    other = client.post(path, headers={"Idempotency-Key": "double-click-2"})
    assert first.status_code == again.status_code == 200
    assert first.json()["number"] == again.json()["number"]
    assert other.status_code == 409
    assert len([j for j in client.get("/api/v1/journals").json() if j["document_id"] == doc["id"]]) == 1


def test_posted_records_cannot_be_patched(client, trading):
    doc = post(client, {"kind": "expense", "date": trading["date"], "amount": "250", "account": "1000"})
    r = client.patch(f"/api/v1/documents/{doc['id']}", json={"amount": "1"}, headers={"If-Match": str(doc["version"])})
    assert r.status_code == 409


@pytest.mark.parametrize("field", [{"status": "posted"}, {"number": "INV-FAKE"}, {"total": "1"}, {"tenant_id": "x"}])
def test_draft_patch_cannot_mass_assign(client, trading, field):
    doc = draft(client, {"kind": "expense", "date": trading["date"], "amount": "250", "account": "1000"})
    r = client.patch(f"/api/v1/documents/{doc['id']}", json=field, headers={"If-Match": str(doc["version"])})
    assert r.status_code == 422
    assert client.get(f"/api/v1/documents/{doc['id']}").json()["status"] == "draft"


def test_overpayment_cannot_be_allocated_beyond_invoice(client, trading):
    post(client, {"kind": "opening_stock", "date": trading["date"], "warehouse_id": trading["warehouse"], "lines": [{"product_id": trading["product"], "quantity": "10", "unit_price": "1000"}]})
    sale = post(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                         "lines": [{"product_id": trading["product"], "quantity": "1", "unit_price": "500"}]})
    doc = draft(client, {"kind": "receipt", "date": trading["date"], "contact_id": trading["customer"], "amount": "800", "account": "1000",
                         "allocations": [{"document_id": sale["id"], "amount": "800"}]})
    assert client.post(f"/api/v1/documents/{doc['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())}).status_code == 422
    receipt = post(client, {"kind": "receipt", "date": trading["date"], "contact_id": trading["customer"], "amount": "800", "account": "1000",
                            "allocations": [{"document_id": sale["id"], "amount": "500"}]})
    assert client.get(f"/api/v1/documents/{sale['id']}").json()["outstanding"] == "0.00"
    assert client.get(f"/api/v1/contacts/{trading['customer']}/statement").json()["unallocated"] == "300.00"
    assert client.post(f"/api/v1/payments/{receipt['id']}/allocate", json={"allocations": [{"document_id": sale["id"], "amount": "1"}]}).status_code == 422


# ---------------------------------------------------------------- confirmed bugs

def test_bug_001_vat_draft_can_be_edited(client, trading):
    vat_on(client)
    service = make(client, "products", {"name": "Printing", "sku": "PRN", "track_stock": False})["id"]
    doc = draft(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                         "lines": [{"product_id": service, "quantity": "1", "unit_price": "1000", "tax_rate": "13"}]})
    r = client.patch(f"/api/v1/documents/{doc['id']}", json={"notes": "Deliver on Friday"}, headers={"If-Match": str(doc["version"])})
    assert r.status_code == 200, r.text


def test_bug_002_customer_refund_after_paid_return(client, trading):
    post(client, {"kind": "opening_stock", "date": trading["date"], "warehouse_id": trading["warehouse"], "lines": [{"product_id": trading["product"], "quantity": "10", "unit_price": "1000"}]})
    sale = post(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                         "lines": [{"product_id": trading["product"], "quantity": "1", "unit_price": "1500"}]})
    post(client, {"kind": "receipt", "date": trading["date"], "contact_id": trading["customer"], "amount": "1500", "account": "1000",
                  "allocations": [{"document_id": sale["id"], "amount": "1500"}]})
    post(client, {"kind": "sale_return", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                  "reference_id": sale["id"], "lines": [{"product_id": trading["product"], "quantity": "1"}]})
    statement = client.get(f"/api/v1/contacts/{trading['customer']}/statement").json()
    assert statement["balance"] == "-1500.00"  # we owe the customer Rs. 1,500
    # A plain payment to a customer is still refused: it must be marked as a refund.
    plain = client.post("/api/v1/documents", json={"kind": "payment", "date": trading["date"], "contact_id": trading["customer"], "amount": "1500", "account": "1000"})
    assert plain.status_code == 422, plain.text
    too_much = draft(client, {"kind": "payment", "refund": True, "date": trading["date"], "contact_id": trading["customer"], "amount": "1600", "account": "1000"})
    r = client.post(f"/api/v1/documents/{too_much['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 422 and "1,500.00" in r.json()["detail"], r.text
    post(client, {"kind": "payment", "refund": True, "date": trading["date"], "contact_id": trading["customer"], "amount": "1500", "account": "1000"})
    statement = client.get(f"/api/v1/contacts/{trading['customer']}/statement").json()
    assert statement["balance"] == "0.00"
    assert statement["unallocated"] == "0.00"  # the refund is not an unapplied payment
    assert client.get("/api/v1/reports/summary").json()["checks"]["inventory_reconciled"]


def test_supplier_refund_after_paid_bill_is_returned(client, trading):
    """The mirror of BUG-002: a supplier who owes us money after a return pays it back."""
    gr = post(client, {"kind": "goods_receipt", "date": trading["date"], "contact_id": trading["supplier"], "warehouse_id": trading["warehouse"],
                       "lines": [{"product_id": trading["product"], "quantity": "2", "unit_price": "500"}]})
    bill = post(client, {"kind": "purchase_bill", "date": trading["date"], "contact_id": trading["supplier"], "reference_id": gr["id"]})
    post(client, {"kind": "payment", "date": trading["date"], "contact_id": trading["supplier"], "amount": "1000", "account": "1010",
                  "allocations": [{"document_id": bill["id"], "amount": "1000"}]})
    post(client, {"kind": "purchase_return", "date": trading["date"], "contact_id": trading["supplier"], "warehouse_id": trading["warehouse"],
                  "reference_id": gr["id"], "lines": [{"product_id": trading["product"], "quantity": "1"}]})
    assert client.get(f"/api/v1/contacts/{trading['supplier']}/statement").json()["balance"] == "-500.00"  # the supplier owes us
    post(client, {"kind": "receipt", "refund": True, "date": trading["date"], "contact_id": trading["supplier"], "amount": "500", "account": "1010"})
    assert client.get(f"/api/v1/contacts/{trading['supplier']}/statement").json()["balance"] == "0.00"


def test_refund_rules(client, trading):
    """Refunds need something owed, a finance role, and no invoice link."""
    nothing = draft(client, {"kind": "payment", "refund": True, "date": trading["date"], "contact_id": trading["customer"], "amount": "10", "account": "1000"})
    r = client.post(f"/api/v1/documents/{nothing['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 422 and "nothing to refund" in r.json()["detail"], r.text
    assert client.post("/api/v1/documents", json={"kind": "sale", "refund": True, "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                                                  "lines": [{"product_id": trading["product"], "quantity": "1", "unit_price": "10"}]}).status_code == 422
    sale = post(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"], "lines": [{"product_id": make(client, "products", {"name": "Fee", "sku": "FEE", "track_stock": False})["id"], "quantity": "1", "unit_price": "10"}]})
    linked = client.post("/api/v1/documents", json={"kind": "payment", "refund": True, "date": trading["date"], "contact_id": trading["customer"], "amount": "10", "account": "1000",
                                                    "allocations": [{"document_id": sale["id"], "amount": "10"}]})
    assert linked.status_code == 422, linked.text


# ---------------------------------------------------------------- security: isolation, roles, injection

def test_other_company_cannot_touch_records_by_id(client, trading):
    post(client, {"kind": "opening_stock", "date": trading["date"], "warehouse_id": trading["warehouse"], "lines": [{"product_id": trading["product"], "quantity": "10", "unit_price": "1000"}]})
    sale = post(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                         "lines": [{"product_id": trading["product"], "quantity": "1", "unit_price": "1500"}]})
    receipt = post(client, {"kind": "receipt", "date": trading["date"], "contact_id": trading["customer"], "amount": "100", "account": "1000"})
    open_draft = draft(client, {"kind": "expense", "date": trading["date"], "amount": "10", "account": "1000"})
    rival = second_company(client)
    key = {"Idempotency-Key": str(uuid.uuid4())}
    checks = [
        rival.get(f"/api/v1/documents/{sale['id']}"),
        rival.get(f"/api/v1/documents/{sale['id']}/pdf"),
        rival.get(f"/api/v1/documents/{sale['id']}/ticket"),
        rival.patch(f"/api/v1/documents/{open_draft['id']}", json={"notes": "x"}, headers={"If-Match": "1"}),
        rival.post(f"/api/v1/documents/{open_draft['id']}/post", headers=key),
        rival.put(f"/api/v1/documents/{sale['id']}/job", json={"status": "printing"}),
        rival.post(f"/api/v1/payments/{receipt['id']}/allocate", json={"allocations": [{"document_id": sale["id"], "amount": "1"}]}),
        rival.get(f"/api/v1/contacts/{trading['customer']}/statement"),
        rival.put(f"/api/v1/products/{trading['product']}", json={"name": "Stolen", "sku": "X"}),
        rival.get(f"/api/v1/stock/movements?product_id={trading['product']}"),
        rival.post("/api/v1/jobs", json={"kind": "pdf", "document_id": sale["id"]}),
        rival.post("/api/v1/documents", json={"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "lines": []}),
    ]
    assert [r.status_code for r in checks] == [404] * len(checks), [(r.request.url.path, r.status_code) for r in checks]
    lists = [rival.get(p).json() for p in ["/api/v1/documents", "/api/v1/contacts", "/api/v1/products", "/api/v1/journals", "/api/v1/audit", "/api/v1/stock"]]
    assert not any(sale["id"] in str(x) or trading["customer"] in str(x) or trading["product"] in str(x) for x in lists)
    assert client.get(f"/api/v1/documents/{open_draft['id']}").json()["status"] == "draft"


@pytest.mark.parametrize("role", ["Viewer", "Warehouse", "Sales"])
def test_roles_cannot_do_owner_or_finance_work(client, trading, role):
    email = f"{role.lower()}@test.np"
    assert client.post("/api/v1/users", json={"name": role, "email": email, "password": "Role-password-2026!", "role": role}).status_code == 201
    staff = TestClient(client.app)
    assert staff.post("/api/v1/auth/login", json={"email": email, "password": "Role-password-2026!"}).status_code == 200
    forbidden = [
        staff.put("/api/v1/company", json={"name": "Hijack", "vat_registered": True}),
        staff.put("/api/v1/company/accounting-style", json={"advanced": True}),
        staff.post("/api/v1/users", json={"name": "Extra", "email": f"x{role}@test.np", "password": "Role-password-2026!", "role": "Owner"}),
        staff.get("/api/v1/users"),
        staff.post("/api/v1/periods/lock", json={"through": trading["date"]}),
        staff.post("/api/v1/documents", json={"kind": "journal", "date": trading["date"], "entries": []}),
        staff.post("/api/v1/documents", json={"kind": "expense", "date": trading["date"], "amount": "10"}),
        staff.post("/api/v1/imports/preview", json={"kind": "contacts", "csv": "name,kind\nAb,customer\n"}),
        staff.post("/api/v1/bank-statements", json={"csv": "date,description,amount\n2026-12-01,x,10\n"}),
        staff.get("/api/v1/exports/workbook"),
    ] + ([] if role == "Viewer" else [  # Viewers are read-only finance users by design (READ_COSTS)
        staff.get("/api/v1/journals"),
        staff.get("/api/v1/reports/trial-balance"),
    ])
    allowed = [(r.request.method, r.request.url.path, r.status_code) for r in forbidden if r.status_code != 403]
    assert not allowed, allowed


def test_viewer_cannot_change_anything(client, trading):
    assert client.post("/api/v1/users", json={"name": "Viewer", "email": "v@test.np", "password": "Role-password-2026!", "role": "Viewer"}).status_code == 201
    viewer = TestClient(client.app)
    assert viewer.post("/api/v1/auth/login", json={"email": "v@test.np", "password": "Role-password-2026!"}).status_code == 200
    doc = draft(client, {"kind": "expense", "date": trading["date"], "amount": "10", "account": "1000"})
    attempts = [
        viewer.post("/api/v1/contacts", json={"name": "Viewer Co", "kind": "customer"}),
        viewer.post("/api/v1/products", json={"name": "Viewer item", "sku": "VW"}),
        viewer.put(f"/api/v1/products/{trading['product']}", json={"name": "Renamed", "sku": "RICE25"}),
        viewer.post("/api/v1/warehouses", json={"name": "Viewer store"}),
        viewer.post("/api/v1/contacts/walk-in"),
        viewer.patch(f"/api/v1/documents/{doc['id']}", json={"notes": "x"}, headers={"If-Match": str(doc["version"])}),
        viewer.post(f"/api/v1/documents/{doc['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())}),
        viewer.post("/api/v1/documents", json={"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "lines": []}),
    ]
    assert all(r.status_code == 403 for r in attempts), [(r.request.method, r.request.url.path, r.status_code) for r in attempts]


def test_sql_injection_strings_are_data(client, trading):
    evil = "x'); DROP TABLE documents; --"
    c = make(client, "contacts", {"name": evil, "kind": "customer"})
    assert any(x["name"] == evil for x in client.get("/api/v1/contacts").json())
    assert client.get(f"/api/v1/documents?kind={evil}").status_code == 200
    assert client.get(f"/api/v1/documents/{evil}").status_code == 404
    assert client.get("/api/v1/documents").status_code == 200
    assert c["id"]


def test_markup_in_text_renders_in_pdf(client, trading):
    c = make(client, "contacts", {"name": "<script>alert(1)</script> & <b", "kind": "customer"})
    service = make(client, "products", {"name": "Print <i>job", "sku": "PJ", "track_stock": False})["id"]
    sale = post(client, {"kind": "sale", "date": trading["date"], "contact_id": c["id"], "warehouse_id": trading["warehouse"], "lines": [
        {"product_id": service, "quantity": "1", "unit_price": "10", "description": "</para><font size=99>"}], "notes": "<br/><img src=x>"})
    r = client.get(f"/api/v1/documents/{sale['id']}/pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_csv_export_neutralises_formulas(client, trading):
    c = make(client, "contacts", {"name": "=HYPERLINK(\"http://evil\")", "kind": "customer"})
    post(client, {"kind": "opening_stock", "date": trading["date"], "warehouse_id": trading["warehouse"], "lines": [{"product_id": trading["product"], "quantity": "10", "unit_price": "1000"}]})
    post(client, {"kind": "sale", "date": trading["date"], "contact_id": c["id"], "warehouse_id": trading["warehouse"], "lines": [{"product_id": trading["product"], "quantity": "1", "unit_price": "10"}]})
    text = client.get("/api/v1/reports/export?kind=receivables").text
    assert "'=HYPERLINK" in text and ",=HYPERLINK" not in text


def test_duplicate_user_email_across_companies_is_a_clean_conflict(client):
    second_company(client, "Other Co", "taken@other.np")
    r = client.post("/api/v1/users", json={"name": "Clash", "email": "TAKEN@other.np", "password": "Role-password-2026!", "role": "Sales"})
    assert r.status_code == 409, r.text


def test_session_ends_on_logout(client):
    cookie = client.cookies.get("hisaab_session")
    assert client.post("/api/v1/auth/logout").status_code == 200
    replay = TestClient(client.app)
    replay.cookies.set("hisaab_session", cookie)
    assert replay.get("/api/v1/me").status_code == 401


# ---------------------------------------------------------------- performance

def count_queries(client, call):
    engine, seen = client.app.state.engine, []
    listener = lambda *args: seen.append(1)
    event.listen(engine, "before_cursor_execute", listener)
    try:
        assert call().status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    return len(seen)


def test_report_query_count_does_not_grow_with_invoices(client, trading):
    """Records the query count for the overview summary at 5 and 40 open invoices."""
    service = make(client, "products", {"name": "Service", "sku": "SV", "track_stock": False})["id"]
    def invoices(n):
        for _ in range(n):
            post(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"], "lines": [{"product_id": service, "quantity": "1", "unit_price": "10"}]})
    invoices(5)
    small = count_queries(client, lambda: client.get("/api/v1/reports/summary"))
    invoices(35)
    large = count_queries(client, lambda: client.get("/api/v1/reports/summary"))
    print(f"summary queries: 5 invoices -> {small}, 40 invoices -> {large}")
    assert large <= small + 5, f"N+1: {small} queries at 5 invoices, {large} at 40"


# ---------------------------------------------------------------- concurrency (PostgreSQL only)

import os
from concurrent.futures import ThreadPoolExecutor


@pytest.mark.skipif(not os.getenv("HISAAB_TEST_DATABASE_URL"), reason="PostgreSQL-only concurrency test")
def test_two_cashiers_paying_one_invoice_at_once(client, trading):
    """Two receipts, each for the full invoice, posted at the same moment: only one may settle it."""
    service = make(client, "products", {"name": "Service", "sku": "SVC", "track_stock": False})["id"]
    sale = post(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                         "lines": [{"product_id": service, "quantity": "1", "unit_price": "1000"}]})
    ids = [draft(client, {"kind": "receipt", "date": trading["date"], "contact_id": trading["customer"], "amount": "1000", "account": "1000",
                          "allocations": [{"document_id": sale["id"], "amount": "1000"}]})["id"] for _ in range(2)]
    def pay(i):
        return client.post(f"/api/v1/documents/{ids[i]}/post", headers={"Idempotency-Key": f"cashier-{i}-{uuid.uuid4()}"}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(pay, [0, 1]))
    assert codes == [200, 422], codes
    assert client.get(f"/api/v1/documents/{sale['id']}").json()["outstanding"] == "0.00"
    assert client.get("/api/v1/reports/summary").json()["cash"] == "1000.00"


@pytest.mark.skipif(not os.getenv("HISAAB_TEST_DATABASE_URL"), reason="PostgreSQL-only concurrency test")
def test_two_people_editing_one_draft(client, trading):
    """Optimistic locking: the second save with a stale version is refused, not silently overwritten."""
    doc = draft(client, {"kind": "expense", "date": trading["date"], "amount": "100", "account": "1000"})
    def save(i):
        return client.patch(f"/api/v1/documents/{doc['id']}", json={"amount": str(200 + i)}, headers={"If-Match": str(doc["version"])}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save, [0, 1])) == [200, 412]


# ---------------------------------------------------------------- exports match the screen

def test_exports_match_on_screen_numbers(client, books):
    import csv, io
    from openpyxl import load_workbook
    from pypdf import PdfReader
    tb = client.get("/api/v1/reports/trial-balance").json()
    exported = list(csv.DictReader(io.StringIO(client.get("/api/v1/reports/export?kind=trial-balance").text)))
    assert [(r["account"], r["debit"], r["credit"]) for r in exported] == [(r["account"], r["debit"], r["credit"]) for r in tb]
    wb = load_workbook(io.BytesIO(client.get("/api/v1/exports/workbook").content), data_only=True)
    sheet_rows = {str(r[0]): (D(str(r[3] or 0)), D(str(r[4] or 0))) for r in wb["Trial balance"].iter_rows(values_only=True) if r[0] and str(r[0]).isdigit()}
    assert sheet_rows == {r["account"]: (D(r["debit"]), D(r["credit"])) for r in tb}
    vat_sale = next(x for x in books["docs"] if x["kind"] == "sale" and D(x["payload"]["tax"]) > 0)
    text = "".join(page.extract_text() for page in PdfReader(io.BytesIO(client.get(f"/api/v1/documents/{vat_sale['id']}/pdf").content)).pages)
    flat = text.replace(",", "")
    for amount in [vat_sale["total"], vat_sale["payload"]["tax"]]:
        assert amount in flat, (amount, text[-400:])


def test_bug_005_negative_amounts_export_as_numbers(client, trading):
    import csv, io
    post(client, {"kind": "expense", "date": trading["date"], "amount": "750", "account": "1000"})  # a loss for the month
    pl = client.get("/api/v1/reports/financial-statements").json()["profit_loss"]["net_profit"]
    assert pl == "-750.00"
    rows = list(csv.DictReader(io.StringIO(client.get("/api/v1/reports/export?kind=profit").text)))
    assert rows[-1]["amount"] == "-750.00", rows[-1]


# ---------------------------------------------------------------- round 2: remaining areas

def test_bug_009_reversed_receipt_reopens_the_invoice(client, trading):
    """A bounced cheque: reversing the receipt with a linked journal makes the invoice due again."""
    service = make(client, "products", {"name": "Service", "sku": "SVR", "track_stock": False})["id"]
    sale = post(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                         "lines": [{"product_id": service, "quantity": "1", "unit_price": "1000"}]})
    receipt = post(client, {"kind": "receipt", "date": trading["date"], "contact_id": trading["customer"], "amount": "1000", "account": "1000",
                            "allocations": [{"document_id": sale["id"], "amount": "1000"}]})
    # The cheque bounced: the accountant reverses the receipt.
    key = str(uuid.uuid4())
    r = client.post(f"/api/v1/documents/{receipt['id']}/reverse", headers={"Idempotency-Key": key})
    assert r.status_code == 200, r.text
    assert r.json()["kind"] == "journal" and r.json()["reference_id"] == receipt["id"]
    again = client.post(f"/api/v1/documents/{receipt['id']}/reverse", headers={"Idempotency-Key": key})
    assert again.status_code == 200 and again.json()["id"] == r.json()["id"]  # a retried click returns the same reversal
    assert client.post(f"/api/v1/documents/{receipt['id']}/reverse", headers={"Idempotency-Key": str(uuid.uuid4())}).status_code == 409
    assert client.get(f"/api/v1/documents/{receipt['id']}").json()["reversed_by"] == r.json()["id"]
    ledger_owes = client.get(f"/api/v1/contacts/{trading['customer']}/statement").json()["balance"]
    invoice_owes = client.get(f"/api/v1/documents/{sale['id']}").json()["outstanding"]
    collections = client.get("/api/v1/reports/aging?kind=sale").json()
    print(f"ledger says customer owes {ledger_owes}; invoice outstanding {invoice_owes}; collections rows {len(collections)}")
    assert ledger_owes == "1000.00"
    assert invoice_owes == ledger_owes, "the invoice reads as paid while the customer still owes the money"
    assert [x["id"] for x in collections] == [sale["id"]]
    # The reversed receipt can't be allocated again.
    assert client.post(f"/api/v1/payments/{receipt['id']}/allocate", json={"allocations": [{"document_id": sale["id"], "amount": "1000"}]}).status_code == 409
    assert client.get("/api/v1/reports/summary").json()["checks"]["inventory_reconciled"]


def test_reversal_journal_entered_by_hand_also_reopens_the_invoice(client, trading):
    """The same reversal typed as a journal linked to the receipt works like the button."""
    service = make(client, "products", {"name": "Service", "sku": "SVR", "track_stock": False})["id"]
    sale = post(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                         "lines": [{"product_id": service, "quantity": "1", "unit_price": "400"}]})
    receipt = post(client, {"kind": "receipt", "date": trading["date"], "contact_id": trading["customer"], "amount": "400", "account": "1010",
                            "allocations": [{"document_id": sale["id"], "amount": "400"}]})
    wrong = draft(client, {"kind": "journal", "date": trading["date"], "reference_id": receipt["id"], "entries": [
        {"account": "1100", "debit": "300", "contact_id": trading["customer"]}, {"account": "1010", "credit": "300"}]})
    assert client.post(f"/api/v1/documents/{wrong['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())}).status_code == 422  # must mirror it exactly
    post(client, {"kind": "journal", "date": trading["date"], "reference_id": receipt["id"], "entries": [
        {"account": "1100", "debit": "400", "contact_id": trading["customer"]}, {"account": "1010", "credit": "400"}]})
    assert client.get(f"/api/v1/documents/{sale['id']}").json()["outstanding"] == "400.00"


def test_bug_012_dev_origin_only_for_a_local_install(client, monkeypatch):
    """The Vite dev server's origin is trusted only when the app's public address is local."""
    from api.config import settings
    dev = {"Origin": "http://localhost:5188"}
    assert client.post("/api/v1/contacts", json={"name": "From dev origin", "kind": "customer"}, headers=dev).status_code == 201
    assert client.post("/api/v1/contacts", json={"name": "From evil", "kind": "customer"}, headers={"Origin": "https://evil.test"}).status_code == 403
    monkeypatch.setattr(settings, "app_url", "https://books.example.np")
    assert client.post("/api/v1/contacts", json={"name": "Dev on a live server", "kind": "customer"}, headers=dev).status_code == 403
    assert client.post("/api/v1/contacts", json={"name": "From the site", "kind": "customer"}, headers={"Origin": "https://books.example.np"}).status_code == 201


def test_bug_006_audit_log_names_the_user_with_a_zoned_time(client):
    from datetime import datetime
    make(client, "contacts", {"name": "Audited", "kind": "customer"})
    row = client.get("/api/v1/audit").json()[0]
    assert row["action"] == "contact.created"
    assert row["user_name"] == "Owner" and row["user_id"]
    assert datetime.fromisoformat(row["created_at"]).utcoffset() is not None


def test_pack_quantities_beyond_four_decimals_keep_stock_consistent(client, trading):
    pack = make(client, "products", {"name": "Spice", "sku": "SPC", "unit": "kg", "pack_unit": "sachet", "pack_size": "0.125"})["id"]
    post(client, {"kind": "opening_stock", "date": trading["date"], "warehouse_id": trading["warehouse"], "lines": [{"product_id": pack, "quantity": "1", "unit_price": "800"}]})
    sale = post(client, {"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                         "lines": [{"product_id": pack, "quantity": "0.125", "unit": "pack", "unit_price": "100"}]})
    stock = next(x for x in client.get("/api/v1/stock").json() if x["product_id"] == pack)
    print("invoice base quantity", sale["payload"]["lines"][0]["quantity"], "stock left", stock["quantity"])
    assert D("1") - D(sale["payload"]["lines"][0]["quantity"]) == D(stock["quantity"])
    assert client.get("/api/v1/reports/summary").json()["checks"]["inventory_reconciled"]


def test_bank_reconciliation_rules(client, trading):
    receipt = post(client, {"kind": "receipt", "date": trading["date"], "contact_id": trading["customer"], "amount": "2500", "account": "1010"})
    paid = post(client, {"kind": "expense", "date": trading["date"], "amount": "400", "account": "1010"})
    cash_only = post(client, {"kind": "expense", "date": trading["date"], "amount": "75", "account": "1000"})
    csv_text = f"date,description,amount\n{trading['date']},Deposit,2500\n{trading['date']},Rent,-400\n{trading['date']},Petty,-75\n"
    rows = client.post("/api/v1/bank-statements", json={"csv": csv_text})
    assert rows.status_code == 201, rows.text
    deposit, rent, petty = rows.json()
    assert client.post("/api/v1/bank-statements", json={"csv": csv_text}).status_code == 409  # same file twice
    assert client.post(f"/api/v1/bank-statements/{rent['id']}/match", json={"document_id": receipt["id"]}).status_code == 422  # wrong amount
    assert client.post(f"/api/v1/bank-statements/{petty['id']}/match", json={"document_id": cash_only["id"]}).status_code == 422  # cash, not bank
    assert client.post(f"/api/v1/bank-statements/{deposit['id']}/match", json={"document_id": receipt["id"]}).status_code == 200
    assert client.post(f"/api/v1/bank-statements/{deposit['id']}/match", json={"document_id": receipt["id"]}).status_code == 409  # already matched
    assert client.post(f"/api/v1/bank-statements/{rent['id']}/match", json={"document_id": paid["id"]}).status_code == 200
    assert client.post(f"/api/v1/bank-statements/{petty['id']}/match", json={"document_id": receipt["id"]}).status_code in {409, 422}  # doc used once
    for bad in ["date,description,amount\n2026-13-01,x,10\n", "date,description,amount\n2026-12-01,x,abc\n", "date,description,amount\n2026-12-01,x,0\n", "when,what\n1,2\n"]:
        assert client.post("/api/v1/bank-statements", json={"csv": bad}).status_code == 422, bad
    listed = client.get("/api/v1/bank-statements").json()
    assert sorted(x["document_id"] is not None for x in listed) == [False, True, True]


def test_insights_without_ai_provider(client, trading):
    snap = client.get("/api/v1/insights")
    assert snap.status_code == 200
    for language in ["en", "ne"]:
        r = client.post("/api/v1/insights/ask", json={"question": "How much cash do I have?", "language": language})
        assert r.status_code == 200, r.text
        assert r.json().get("provider_status") == "deterministic"  # no AI provider configured in tests
        assert r.json()["answer"]
    assert client.post("/api/v1/insights/ask", json={"question": "hi"}).status_code == 422  # too short
    assert client.post("/api/v1/insights/ask", json={"question": "x" * 501}).status_code == 422
    limit = 25  # settings.ai_daily_limit default
    used = 2
    codes = [client.post("/api/v1/insights/ask", json={"question": "What did I sell?"}).status_code for _ in range(limit - used + 1)]
    assert codes[:-1] == [200] * (limit - used) and codes[-1] == 429, codes
    assert client.get("/api/v1/insights").status_code == 200  # numbers stay available after the limit
