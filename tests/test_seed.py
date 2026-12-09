"""The demo company trades in both warehouses, and each warehouse's books balance on their own."""
from decimal import Decimal as D
from sqlalchemy import select, func
from api import models as m, reports
from api.seed import seed_demo

ZERO = D("0")


def test_demo_has_trading_in_both_warehouses(client):
    with client.app.state.session_factory.begin() as db:
        seed_demo(db)
    with client.app.state.session_factory() as db:
        tid = db.scalar(select(m.User.tenant_id).where(m.User.email == "owner@hisaab.demo"))
        kathmandu, pokhara = (db.scalar(select(m.Warehouse).where(m.Warehouse.tenant_id == tid, m.Warehouse.branch == b)) for b in ("Kathmandu", "Pokhara"))
        for wh in (kathmandu, pokhara):
            sales = db.scalar(select(func.count()).select_from(m.Document).where(m.Document.tenant_id == tid, m.Document.kind == "sale", m.Document.status == "posted", m.Document.warehouse_id == wh.id))
            assert sales > 0, wh.name
            bal = reports.balances(db, tid, warehouse_id=wh.id)
            assert bal["1000"] + bal["1010"] > 0, wh.name
            assert sum(bal.values(), ZERO) == 0, wh.name
            assert reports.summary(db, tid, warehouse_id=wh.id)
        moves = list(db.scalars(select(m.Document).where(m.Document.tenant_id == tid, m.Document.kind == "cash_transfer", m.Document.status == "posted")))
        assert len(moves) == 1
        assert moves[0].warehouse_id == pokhara.id and moves[0].payload["destination_id"] == kathmandu.id
        assert reports.balances(db, tid)["1900"] == 0
        # No stock position goes negative in either warehouse.
        rows = db.execute(select(m.StockMovement.warehouse_id, m.StockMovement.product_id, func.sum(m.StockMovement.quantity)).where(m.StockMovement.tenant_id == tid).group_by(m.StockMovement.warehouse_id, m.StockMovement.product_id)).all()
        assert all(q >= 0 for _, _, q in rows)
