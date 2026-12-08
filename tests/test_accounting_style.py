from tests.conftest import post_doc
from tests.test_team import STAFF_PASSWORD, add_member, second_client, sign_in


def style(client, advanced):
    return client.put("/api/v1/company/accounting-style", json={"advanced": advanced})


def test_new_company_is_simple(client):
    assert client.get("/api/v1/me").json()["company"]["advanced_accounting"] is False


def test_owner_turns_advanced_on_and_off(client):
    r = style(client, True)
    assert r.status_code == 200, r.text
    assert r.json()["company"]["advanced_accounting"] is True
    assert client.get("/api/v1/me").json()["company"]["advanced_accounting"] is True
    assert style(client, False).json()["company"]["advanced_accounting"] is False


def test_company_save_keeps_accounting_style(client):
    style(client, True)
    r = client.put("/api/v1/company", json={"name": "Himal Traders"})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/me").json()["company"]["advanced_accounting"] is True


def test_staff_cannot_change_accounting_style(client):
    add_member(client, role="Accountant")
    staff = second_client(client)
    assert sign_in(staff, "staff@test.np", STAFF_PASSWORD).status_code == 200
    assert style(staff, True).status_code == 403
    assert staff.get("/api/v1/me").json()["company"]["advanced_accounting"] is False


def test_summary_reports_bank_in_and_out(client, trading):
    post_doc(client, "receipt", trading, contact_id=trading["customer"], amount="5000", account="1010")
    post_doc(client, "expense", trading, amount="1200", account="1010", expense_account="6100")
    post_doc(client, "receipt", trading, contact_id=trading["customer"], amount="700", account="1000")
    summary = client.get("/api/v1/reports/summary").json()
    assert summary["bank_received"] == "5000.00"
    assert summary["bank_paid"] == "1200.00"
