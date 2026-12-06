import io

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select

from api import models as m
from tests.conftest import post_doc

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHEETS = ["About this backup", "Contacts", "Products", "Stock", "Transactions", "Transaction lines", "Journal",
          "Trial balance", "Profit and loss", "Balance sheet", "Receivables", "Payables"]


def download(client):
    r = client.get("/api/v1/exports/workbook")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == XLSX
    assert r.headers["content-disposition"].startswith('attachment; filename="hisaab-backup-')
    return load_workbook(io.BytesIO(r.content))


def rows(ws):
    return [list(r) for r in ws.iter_rows(min_row=2, values_only=True)]


def test_workbook_contains_records_and_balanced_books(client, trading):
    post_doc(client, "opening_stock", trading, [{"product_id": trading["product"], "quantity": "10", "unit_price": "1000"}])
    post_doc(client, "sale", trading, [{"product_id": trading["product"], "quantity": "2", "unit_price": "1500"}], contact_id=trading["customer"])
    wb = download(client)
    assert wb.sheetnames == SHEETS
    assert ["Company", "Test Traders"] in [list(r) for r in wb["About this backup"].iter_rows(values_only=True)]

    contacts = {r[0]: r for r in rows(wb["Contacts"])}
    assert contacts["Pokhara Stores"][7] == 3000  # balance is a number, not text
    assert rows(wb["Products"])[0][:2] == ["Rice 25kg", "RICE25"]
    stock = rows(wb["Stock"])
    assert stock[0][4] == 8 and stock[-1][0] == "Total"

    sale = next(r for r in rows(wb["Transactions"]) if r[3] == "Sales invoice")
    assert sale[2].startswith("INV-") and sale[4] == "Posted" and sale[5] == "Pokhara Stores" and sale[8] == 3000
    assert sale[0].date().isoformat() == trading["date"] and sale[1]  # AD date (Excel stores date-times) and BS date
    line = next(r for r in rows(wb["Transaction lines"]) if r[2] == "Sales invoice")
    assert line[4] == "Rice 25kg" and line[6] == 2 and line[8] == 1500

    journal_total = rows(wb["Journal"])[-1]
    assert journal_total[0] == "Total" and journal_total[6] == journal_total[7] > 0
    trial_total = rows(wb["Trial balance"])[-1]
    assert trial_total[3] == trial_total[4]
    assert rows(wb["Receivables"])[0][1] == "Pokhara Stores"
    assert wb["Journal"]["G2"].number_format == "#,##0.00"


def test_text_from_records_is_never_a_formula(client):
    r = client.post("/api/v1/contacts", json={"name": '=HYPERLINK("http://evil.example","Click")', "kind": "customer"})
    assert r.status_code == 201, r.text
    cell = next(c for c in download(client)["Contacts"]["A"] if c.value and str(c.value).startswith("=HYPERLINK"))
    assert cell.data_type == "s"


def test_export_only_includes_own_company(client, trading):
    client.post("/api/v1/auth/logout")
    r = client.post("/api/v1/auth/register", json={"company": "Other company", "name": "Other", "email": "other@test.np", "password": "Other-password-2026!"})
    assert r.status_code == 201
    wb = download(client)
    assert rows(wb["Contacts"]) == [] and rows(wb["Products"]) == []


def test_only_owner_and_accountant_can_export(client):
    for role in ["Accountant", "Sales", "Warehouse", "Viewer"]:
        email = f"{role.lower()}@test.np"
        assert client.post("/api/v1/users", json={"name": role, "email": email, "password": "Staff-password-2026!", "role": role}).status_code == 201
        staff = TestClient(client.app)
        assert staff.post("/api/v1/auth/login", json={"email": email, "password": "Staff-password-2026!"}).status_code == 200
        expected = 200 if role == "Accountant" else 403
        assert staff.get("/api/v1/exports/workbook").status_code == expected, role
    assert TestClient(client.app).get("/api/v1/exports/workbook").status_code == 401


def test_each_export_is_audited(client):
    download(client)
    actions = client.app.state.session_factory().scalars(select(m.Audit.action)).all()
    assert "export.workbook" in actions
