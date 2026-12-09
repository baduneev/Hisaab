"""Follow-ups from the whole-branch review of warehouse books."""
import uuid
import pytest
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import select
from api import models as m
from tests.test_warehouse_books import draft, post, two_warehouses, import_opening  # noqa: F401  (fixture)
from tests.test_warehouse_scope import add_member, sign_in, as_owner, PASSWORD
from tests.test_warehouse_migration import old_books, migration  # noqa: F401  (fixture)


def test_audit_history_is_for_the_owner_only(client, two_warehouses):
    w = two_warehouses
    assert client.get("/api/v1/audit").status_code == 200
    add_member(client, "Viewer", "viewer@test.np", w["pkr"])
    add_member(client, "Accountant", "accountant@test.np")
    for email in ("viewer@test.np", "accountant@test.np"):
        sign_in(client, email)
        assert client.get("/api/v1/audit").status_code == 403, email
    as_owner(client)
    assert client.get("/api/v1/audit").status_code == 200


def test_me_reports_the_effective_warehouse(client, two_warehouses):
    w = two_warehouses
    owner = client.get("/api/v1/me").json()
    assert owner["warehouse_id"] is None
    add_member(client, "Viewer", "viewer@test.np", w["pkr"])
    assert sign_in(client, "viewer@test.np")["warehouse_id"] == w["pkr"]
    # A stored warehouse on an Owner or Accountant does nothing, so /me does not claim it.
    with client.app.state.session_factory() as db:
        accountant = db.scalar(select(m.User).where(m.User.email == "viewer@test.np"))
        accountant.role = "Accountant"
        db.commit()
    assert client.get("/api/v1/me").json()["warehouse_id"] is None


def test_changing_role_to_owner_or_accountant_clears_the_warehouse(client, two_warehouses):
    w = two_warehouses
    for role in ("Owner", "Accountant"):
        member = add_member(client, "Sales", f"{role.lower()}.staff@test.np", w["pkr"])
        r = client.patch(f"/api/v1/users/{member}", json={"role": role})
        assert r.status_code == 200 and r.json()["warehouse_id"] is None, r.text
        # And a warehouse cannot be put back on them.
        r = client.patch(f"/api/v1/users/{member}", json={"warehouse_id": w["pkr"]})
        assert r.json()["warehouse_id"] is None


def test_add_member_with_works_in(client, two_warehouses):
    w = two_warehouses
    r = client.post("/api/v1/users", json={"name": "Sita Sales", "email": "sita@test.np", "password": PASSWORD, "role": "Sales", "warehouse_id": w["pkr"]})
    assert r.status_code == 201 and r.json()["warehouse_id"] == w["pkr"], r.text
    assert sign_in(client, "sita@test.np")["warehouse_id"] == w["pkr"]
    as_owner(client)
    r = client.post("/api/v1/users", json={"name": "Ram Accountant", "email": "ram@test.np", "password": PASSWORD, "role": "Accountant", "warehouse_id": w["pkr"]})
    assert r.status_code == 201 and r.json()["warehouse_id"] is None
    r = client.post("/api/v1/users", json={"name": "Bad Sales", "email": "bad@test.np", "password": PASSWORD, "role": "Sales", "warehouse_id": "nope"})
    assert r.status_code == 404


def test_opening_balance_preview_names_the_warehouse(client, two_warehouses):
    w = two_warehouses
    batch = import_opening(client, w["date"], warehouse_id=w["pkr"])
    assert batch["warehouse_id"] == w["pkr"] and batch["warehouse"] == "Pokhara warehouse"


def test_csv_export_file_name_says_the_warehouse(client, two_warehouses):
    w = two_warehouses
    r = client.get("/api/v1/reports/export?kind=profit")
    assert 'filename="profit.csv"' in r.headers["content-disposition"]
    r = client.get(f"/api/v1/reports/export?kind=profit&warehouse={w['pkr']}")
    assert 'filename="profit - Pokhara warehouse.csv"' in r.headers["content-disposition"]


# --- the owner's one-time notice after the migration ---

def notice(client):
    return client.get("/api/v1/me").json().get("warehouse_notice")


def test_backfill_records_where_older_entries_went(old_books):
    b = old_books
    with b["client"].app.state.session_factory() as db:
        rows = db.scalars(select(m.Audit).where(m.Audit.action == "warehouse.backfill")).all()
        assert len(rows) == 1
        assert rows[0].tenant_id == b["tid"]
        # The unallocated receipt and the expense had no warehouse and settled nothing.
        assert rows[0].details == {"warehouse": "Kathmandu warehouse", "count": 2}
        assert rows[0].record_id == b["kathmandu"]


def test_owner_sees_the_notice_until_dismissed(old_books):
    client = old_books["client"]
    assert notice(client) == {"warehouse": "Kathmandu warehouse", "count": 2}
    r = client.post("/api/v1/company/warehouse-notice/dismiss")
    assert r.status_code == 200
    assert notice(client) is None
    assert client.post("/api/v1/company/warehouse-notice/dismiss").status_code == 200


def test_only_the_owner_gets_the_notice(old_books):
    client = old_books["client"]
    add_member(client, "Accountant", "accountant@test.np")
    sign_in(client, "accountant@test.np")
    assert notice(client) is None
    assert client.post("/api/v1/company/warehouse-notice/dismiss").status_code == 403


def test_no_notice_when_nothing_was_guessed(client, two_warehouses):
    assert notice(client) is None


# --- downgrade ---

def downgrade(client):
    with client.app.state.engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()


def test_downgrade_refuses_once_money_moved_between_warehouses(client, two_warehouses):
    w = two_warehouses
    post(client, {"kind": "cash_transfer", "date": w["date"], "warehouse_id": w["ktm"], "destination_id": w["pkr"], "from_account": "1000", "to_account": "1000", "amount": "100"})
    with pytest.raises(RuntimeError, match="Move money between warehouses"):
        downgrade(client)
    with client.app.state.session_factory() as db:
        assert db.scalar(select(sa.func.count()).select_from(m.LedgerLine).where(m.LedgerLine.warehouse_id.is_not(None)))


def test_downgrade_refuses_for_other_1900_lines(client, two_warehouses):
    w = two_warehouses
    post(client, {"kind": "transfer", "date": w["date"], "warehouse_id": w["ktm"], "destination_id": w["pkr"], "lines": [{"product_id": w["product"], "quantity": "2"}]})
    with pytest.raises(RuntimeError, match="Between warehouses"):
        downgrade(client)


def test_downgrade_allows_the_migration_own_transfer_journals(old_books):
    # old_books has only the backfilled transfer journal in 1900: the one thing downgrade removes.
    with old_books["client"].app.state.engine.begin() as conn:
        migration._refuse_if_in_use(conn)
