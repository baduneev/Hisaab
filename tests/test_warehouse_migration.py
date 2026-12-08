"""Migration 011: every ledger line is put in the warehouse where it happened."""
import importlib
import uuid
from collections import defaultdict
from decimal import Decimal as D
import pytest
import sqlalchemy as sa
from alembic.runtime.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import select
from api import models as m
from api.accounting import first_warehouse
from api.reports import balances

migration = importlib.import_module("migrations.versions.011_warehouse_books")


def post(client, payload):
    r = client.post("/api/v1/documents", json=payload)
    assert r.status_code == 201, r.text
    r = client.post(f"/api/v1/documents/{r.json()['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def old_books(client, trading):
    """A company with two warehouses, migrated back to the shape before warehouse books."""
    t = trading
    kathmandu = client.post("/api/v1/warehouses", json={"name": "Kathmandu warehouse", "branch": "Kathmandu"}).json()["id"]
    pokhara = client.post("/api/v1/warehouses", json={"name": "Pokhara warehouse", "branch": "Pokhara"}).json()["id"]
    day, customer, product = t["date"], t["customer"], t["product"]
    post(client, {"kind": "opening_stock", "date": day, "warehouse_id": kathmandu, "lines": [{"product_id": product, "quantity": "20", "unit_price": "100"}]})
    transfer = post(client, {"kind": "transfer", "date": day, "warehouse_id": kathmandu, "destination_id": pokhara, "lines": [{"product_id": product, "quantity": "8"}]})
    ktm_sale = post(client, {"kind": "sale", "date": day, "warehouse_id": kathmandu, "contact_id": customer, "lines": [{"product_id": product, "quantity": "3", "unit_price": "1500"}]})
    pkr_sale = post(client, {"kind": "sale", "date": day, "warehouse_id": pokhara, "contact_id": customer, "lines": [{"product_id": product, "quantity": "2", "unit_price": "1500"}]})
    allocated = post(client, {"kind": "receipt", "date": day, "contact_id": customer, "amount": "2000", "account": "1000", "allocations": [{"document_id": pkr_sale["id"], "amount": "2000"}]})
    unallocated = post(client, {"kind": "receipt", "date": day, "contact_id": customer, "amount": "700", "account": "1010"})
    expense = post(client, {"kind": "expense", "date": day, "amount": "450", "account": "1000", "expense_account": "6200"})
    engine = client.app.state.engine
    with client.app.state.session_factory() as db:
        tid = db.scalar(select(m.Warehouse.tenant_id).where(m.Warehouse.id == kathmandu))
        before = dict(balances(db, tid))
    with engine.begin() as conn:
        # Back to the shape before warehouse books: no warehouse on ledger lines, receipts or
        # expenses, and no journal for the transfer.
        with Operations.context(MigrationContext.configure(conn)) as op:
            with op.batch_alter_table("ledger_lines", table_args=migration.LINE_CHECKS) as batch:
                batch.alter_column("warehouse_id", existing_type=sa.String(36), nullable=True)
        guarded = ("documents", "journals", "ledger_lines")
        if conn.dialect.name == "postgresql":
            for table in guarded:
                conn.execute(sa.text(f"ALTER TABLE {table} DISABLE TRIGGER immutable_guard"))
        conn.execute(sa.text("UPDATE ledger_lines SET warehouse_id=NULL"))
        conn.execute(sa.text("UPDATE documents SET warehouse_id=NULL WHERE kind IN ('receipt','expense')"))
        old = sa.select(m.Journal.id).where(m.Journal.document_id == transfer["id"])
        conn.execute(sa.delete(m.LedgerLine).where(m.LedgerLine.journal_id.in_(old)))
        conn.execute(sa.delete(m.Journal).where(m.Journal.document_id == transfer["id"]))
        if conn.dialect.name == "postgresql":
            for table in guarded:
                conn.execute(sa.text(f"ALTER TABLE {table} ENABLE TRIGGER immutable_guard"))
        migration.backfill(conn)
    return {"client": client, "tid": tid, "before": before, "kathmandu": kathmandu, "pokhara": pokhara, "transfer": transfer,
            "ktm_sale": ktm_sale, "pkr_sale": pkr_sale, "allocated": allocated, "unallocated": unallocated, "expense": expense}


def line_warehouses(db, document_id):
    journal = db.scalar(select(m.Journal).where(m.Journal.document_id == document_id))
    return {x.warehouse_id for x in db.scalars(select(m.LedgerLine).where(m.LedgerLine.journal_id == journal.id))}


def test_backfill_keeps_company_totals(old_books):
    b = old_books
    with b["client"].app.state.session_factory() as db:
        after = {k: v for k, v in balances(db, b["tid"]).items() if v}
    assert after == {k: v for k, v in b["before"].items() if v}


def test_backfill_puts_lines_where_they_happened(old_books):
    b = old_books
    first = b["client"].get("/api/v1/warehouses").json()[0]["id"]
    with b["client"].app.state.session_factory() as db:
        assert first_warehouse(db, b["tid"]) == first == b["kathmandu"]
        assert line_warehouses(db, b["ktm_sale"]["id"]) == {b["kathmandu"]}
        assert line_warehouses(db, b["pkr_sale"]["id"]) == {b["pokhara"]}
        assert line_warehouses(db, b["allocated"]["id"]) == {b["pokhara"]}
        assert line_warehouses(db, b["unallocated"]["id"]) == {first}
        assert line_warehouses(db, b["expense"]["id"]) == {first}
        assert db.get(m.Document, b["allocated"]["id"]).warehouse_id == b["pokhara"]
        assert db.get(m.Document, b["unallocated"]["id"]).warehouse_id == first
        assert db.get(m.Document, b["expense"]["id"]).warehouse_id == first
        assert not db.scalar(select(sa.func.count()).select_from(m.LedgerLine).where(m.LedgerLine.warehouse_id.is_(None)))


def test_backfill_posts_missing_transfer_journal(old_books):
    b = old_books
    with b["client"].app.state.session_factory() as db:
        moved = db.scalar(select(sa.func.sum(m.StockMovement.value)).where(m.StockMovement.document_id == b["transfer"]["id"], m.StockMovement.warehouse_id == b["pokhara"]))
        assert moved == D("800")
        journal = db.scalar(select(m.Journal).where(m.Journal.document_id == b["transfer"]["id"]))
        assert journal.description.startswith("Stock moved ")
        lines = db.scalars(select(m.LedgerLine).where(m.LedgerLine.journal_id == journal.id)).all()
        side = {(x.warehouse_id, x.account): (x.debit, x.credit) for x in lines}
        assert side == {(b["kathmandu"], "1200"): (0, moved), (b["kathmandu"], "1900"): (moved, 0),
                        (b["pokhara"], "1200"): (moved, 0), (b["pokhara"], "1900"): (0, moved)}
        assert balances(db, b["tid"])["1900"] == 0


def test_every_warehouse_balances_after_backfill(old_books):
    b = old_books
    with b["client"].app.state.session_factory() as db:
        totals = defaultdict(lambda: [D(0), D(0)])
        for line in db.scalars(select(m.LedgerLine).where(m.LedgerLine.tenant_id == b["tid"])):
            totals[line.warehouse_id][0] += line.debit
            totals[line.warehouse_id][1] += line.credit
        assert set(totals) == {b["kathmandu"], b["pokhara"]}
        for debit, credit in totals.values():
            assert debit == credit
