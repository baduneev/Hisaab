from decimal import Decimal
import pytest
from sqlalchemy import func, select
from api import models as m
from api.admin import create_company
from api.print_demo import NotADemo, fill_print_demo
from api.reports import summary
from api.calendar import today
from api.schemas import Register


@pytest.fixture()
def db(tmp_path):
    engine, factory = m.database(f"sqlite:///{tmp_path / 'demo.db'}")
    m.Base.metadata.create_all(engine)
    with factory() as session:
        yield session
    engine.dispose()


def owner(db, demo=True):
    user = create_company(db, Register(company="Old name", name="Demo Owner", email="demo@example.com", password="a-long-test-password"))
    db.get(m.Tenant, user.tenant_id).demo = demo
    db.flush()
    return user


def test_print_demo_fills_balanced_books_with_jobs_quotes_and_advances(db):
    user = owner(db)
    fill_print_demo(db, user, rename="Sagarmatha Printers (Demo)")
    tenant = db.get(m.Tenant, user.tenant_id)
    assert tenant.name == "Sagarmatha Printers (Demo)"
    checks = summary(db, tenant.id)["checks"]
    assert checks["journal_balanced"] and checks["inventory_reconciled"], checks
    docs = db.scalars(select(m.Document).where(m.Document.tenant_id == tenant.id)).all()
    kinds = {d.kind for d in docs}
    assert {"sale", "receipt", "quotation", "purchase_bill", "payment", "expense", "stock_adjustment"} <= kinds
    # Every stage of the job board has something on it, and one job is late.
    stages = {d.job_status for d in docs if d.job_status}
    assert {"received", "designing", "printing", "ready", "delivered"} <= stages
    assert any(d.job_status == "ready" and d.delivery_date < today() for d in docs)
    # The converted quotation's advance settles part of its invoice.
    converted = next(d for d in docs if d.kind == "sale" and d.reference_id)
    paid = db.scalar(select(func.sum(m.Allocation.amount)).where(m.Allocation.document_id == converted.id))
    assert Decimal(paid) == Decimal("3000")
    # Size and quantity pricing are both on show.
    methods = {p.pricing["method"] for p in db.scalars(select(m.Product).where(m.Product.tenant_id == tenant.id)) if p.pricing}
    assert methods == {"area", "tiers"}


def test_print_demo_refuses_real_companies_and_second_runs(db):
    real = owner(db, demo=False)
    with pytest.raises(NotADemo):
        fill_print_demo(db, real)
    db.get(m.Tenant, real.tenant_id).demo = True
    fill_print_demo(db, real)
    with pytest.raises(NotADemo):
        fill_print_demo(db, real)
