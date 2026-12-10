"""Fill a demo company with two months of print-shop trading, for showing Hisaab to people.

    python -m api.admin fill-print-demo --email owner-of-the-demo@example.com

Everything is posted through the same code as the app (create_document / post_document),
so the books balance exactly as they would after real use. Run it once per company: it
refuses a company that already has the demo customers, and it only works on companies
marked as a demo, so real books are never touched.
"""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from . import models as m
from .accounting import create_document, post_document
from .calendar import today
from .schemas import DocumentIn

MARKER = "Gyanodaya Secondary School"


class NotADemo(ValueError):
    pass


def fill_print_demo(db, owner, rename=None):
    tenant = db.get(m.Tenant, owner.tenant_id)
    if not tenant.demo:
        raise NotADemo(f"{tenant.name} is not marked as a demo company; refusing to add sample data")
    if db.scalar(select(m.Contact.id).where(m.Contact.tenant_id == tenant.id, m.Contact.name == MARKER)):
        raise NotADemo(f"{tenant.name} already has the print-shop demo data")
    if tenant.last_stock_date or db.scalar(select(m.Document.id).where(m.Document.tenant_id == tenant.id).limit(1)):
        raise NotADemo(f"{tenant.name} already has entries; sample history needs a new, empty demo company")
    if rename:
        tenant.name = rename
    tenant.address = tenant.address or "Bagbazar, Kathmandu"
    tenant.phone = tenant.phone or "01-4250000"
    tenant.invoice_note = tenant.invoice_note or "Sample company for demonstrations. Bank: Demo Bank Ltd, A/C 0000000000"
    warehouse = db.scalars(select(m.Warehouse).where(m.Warehouse.tenant_id == tenant.id).order_by(m.Warehouse.name)).first()
    if not warehouse:
        warehouse = m.Warehouse(tenant_id=tenant.id, name="Main warehouse", branch="Main branch")
        db.add(warehouse)
        db.flush()

    customers = [m.Contact(tenant_id=tenant.id, kind="customer", name=name, address=address, phone=phone, credit_days=days)
                 for name, address, phone, days in [
                     (MARKER, "Baneshwor, Kathmandu", "9841000001", 30),
                     ("Himal Tea House", "Thamel, Kathmandu", "9841000002", 0),
                     ("Bagmati Women's Cooperative", "Lalitpur", "9841000003", 15),
                     ("Everest Builders Pvt. Ltd.", "Bhaktapur", "9841000004", 30),
                     ("Nabil Electronics", "New Road, Kathmandu", "9841000005", 15),
                     ("Lumbini Health Clinic", "Butwal", "9841000006", 15)]]
    suppliers = [m.Contact(tenant_id=tenant.id, kind="supplier", name=name, address=address, phone=phone, credit_days=30)
                 for name, address, phone in [("Nepal Paper House", "Teku, Kathmandu", "9851000001"),
                                              ("Flex & Ink Suppliers", "Kalimati, Kathmandu", "9851000002")]]
    # Stocked materials, then the jobs sold to customers (made to order, so no stock).
    def product(name, sku, category, unit, price, stock=True, pricing=None, reorder=0):
        return m.Product(tenant_id=tenant.id, name=name, sku=sku, category=category, unit=unit, sale_price=Decimal(price),
                         track_stock=stock, pricing=pricing, reorder_level=Decimal(reorder), pack_unit="pack", pack_size=Decimal(1))
    paper = product("Art paper A3 300 gsm", "DEMO-PAP-A3", "Paper", "sheet", "30", reorder=400)
    flex_roll = product("Flex roll 5 ft", "DEMO-FLX-ROLL", "Flex and vinyl", "sq ft", "18", reorder=300)
    ink = product("Eco-solvent ink set", "DEMO-INK", "Ink", "set", "9500", reorder=1)
    banner = product("Flex banner printing", "DEMO-BANNER", "Large format", "sq ft", "25", stock=False, pricing={"method": "area", "area_unit": "sqft", "tiers": []})
    cards = product("Visiting cards", "DEMO-CARDS", "Cards", "piece", "3", stock=False,
                    pricing={"method": "tiers", "tiers": [{"min_quantity": "100", "unit_price": "2"}, {"min_quantity": "500", "unit_price": "1.6"}, {"min_quantity": "1000", "unit_price": "1.2"}]})
    letterhead = product("Letterhead pad (100 sheets)", "DEMO-LH", "Stationery printing", "piece", "650", stock=False)
    billbook = product("Bill book (3 copies)", "DEMO-BILL", "Stationery printing", "piece", "450", stock=False)
    design = product("Design charge", "DEMO-DESIGN", "Services", "job", "1500", stock=False)
    lamination = product("Lamination", "DEMO-LAM", "Services", "sheet", "20", stock=False)
    db.add_all(customers + suppliers + [paper, flex_roll, ink, banner, cards, letterhead, billbook, design, lamination])
    db.flush()

    counter = 0
    def post(kind, day, **payload):
        nonlocal counter
        counter += 1
        doc = create_document(db, owner, DocumentIn.model_validate({"kind": kind, "date": str(day), "warehouse_id": warehouse.id, **payload}))
        return post_document(db, owner, doc.id, f"print-demo-{tenant.id[:8]}-{counter:04d}")

    # Stock may not be backdated, so steps are queued and run in date order.
    queue = []
    def later(day, step):
        queue.append((day, len(queue), step))

    def draft(kind, day, **payload):
        return create_document(db, owner, DocumentIn.model_validate({"kind": kind, "date": str(day), "warehouse_id": warehouse.id, **payload}))

    def job(doc, status, due):
        doc.job_status, doc.delivery_date = status, due

    def line(p, quantity, price=None, description=""):
        return {"product_id": p.id, "quantity": str(quantity), "unit_price": str(price if price is not None else p.sale_price), "description": description}

    now = today()
    start = now - timedelta(days=60)
    later(start, lambda: post("opening_balance", start, entries=[{"account": "1000", "debit": "60000"}, {"account": "1010", "debit": "350000"}, {"account": "3000", "credit": "410000"}]))
    later(start, lambda: post("opening_stock", start, lines=[line(paper, 2000, 18), line(flex_roll, 1500, 11), line(ink, 3, 7200)]))

    # Supplier restocks, billed and paid.
    for offset, supplier, lines in [(5, suppliers[0], [line(paper, 1000, 18)]), (25, suppliers[1], [line(flex_roll, 1000, 11), line(ink, 2, 7200)]), (45, suppliers[0], [line(paper, 1500, 18)])]:
        day = start + timedelta(days=offset)
        def restock(day=day, supplier=supplier, lines=lines, paid=offset < 45):
            receipt = post("goods_receipt", day, contact_id=supplier.id, lines=lines)
            bill = post("purchase_bill", day, contact_id=supplier.id, reference_id=receipt.id)
            if paid:
                later(day + timedelta(days=10), lambda: post("payment", day + timedelta(days=10), contact_id=supplier.id, amount=str(bill.total), account="1010",
                                                            allocations=[{"document_id": bill.id, "amount": str(bill.total)}]))
        later(day, restock)

    # Two months of finished jobs. Each line carries the job details the shop writes on the ticket.
    work = [
        (2, 0, [line(cards, 500, 1.6, "Principal and staff, 2-sided, matte"), line(design, 1)], "paid"),
        (6, 1, [line(banner, 24, None, "6 × 4 ft, menu board, eyelets")], "paid"),
        (9, 3, [line(letterhead, 10), line(billbook, 20)], "half"),
        (13, 2, [line(banner, 80, None, "10 × 4 ft, 2 copies, AGM backdrop")], "paid"),
        (17, 4, [line(cards, 1000, 1.2, "Shop cards, glossy"), line(lamination, 50)], "paid"),
        (21, 5, [line(banner, 18, None, "6 × 3 ft, health camp")], "unpaid"),
        (26, 0, [line(billbook, 30, None, "Fee receipt books, numbered 1-3000")], "paid"),
        (31, 1, [line(cards, 200, 2, "Menu cards"), line(lamination, 200)], "paid"),
        (36, 3, [line(banner, 120, None, "12 × 5 ft, 2 copies, site hoarding"), line(design, 1)], "half"),
        (41, 2, [line(letterhead, 5), line(cards, 300, 2)], "paid"),
        (46, 4, [line(banner, 40, None, "8 × 5 ft, Dashain offer")], "unpaid"),
        (50, 0, [line(cards, 1200, 1.2, "Student ID cards, laminated"), line(lamination, 1200)], "half"),
    ]
    for offset, who, lines, paid in work:
        day = start + timedelta(days=offset)
        def sell(day=day, who=who, lines=lines, paid=paid):
            invoice = post("sale", day, contact_id=customers[who].id, lines=lines)
            job(invoice, "delivered", day + timedelta(days=2))
            # Flex used on the job leaves stock the same day.
            used = sum((Decimal(x["quantity"]) for x in lines if x["product_id"] == banner.id), Decimal(0))
            if used:
                post("stock_adjustment", day, adjustment="decrease", notes=f"Flex used on {invoice.number}", lines=[{"product_id": flex_roll.id, "quantity": str(used)}])
            if paid != "unpaid":
                amount = invoice.total if paid == "paid" else (invoice.total / 2).quantize(Decimal("0.01"))
                later(day + timedelta(days=3), lambda: post("receipt", day + timedelta(days=3), contact_id=customers[who].id, amount=str(amount),
                                                           account="1000" if who == 1 else "1010", allocations=[{"document_id": invoice.id, "amount": str(amount)}]))
        later(day, sell)

    # Open jobs on the board, one in each stage; the one ready for pickup is a day late.
    for days_ago, who, lines, status, due_in in [
        (6, 5, [line(banner, 60, None, "10 × 3 ft, 2 copies, clinic opening")], "ready", -1),
        (4, 3, [line(letterhead, 20), line(design, 1)], "printing", 1),
        (2, 4, [line(cards, 1000, 1.2, "New branch cards, glossy")], "designing", 3),
        (0, 2, [line(billbook, 15, None, "Savings passbook covers")], "received", 5),
    ]:
        day = now - timedelta(days=days_ago)
        def open_job(day=day, who=who, lines=lines, status=status, due_in=due_in):
            job(post("sale", day, contact_id=customers[who].id, lines=lines), status, now + timedelta(days=due_in))
        later(day, open_job)

    # A quotation with an advance, converted to an invoice that the advance partly settles,
    # and an open quotation still waiting on the customer.
    def quotation():
        quote = post("quotation", now - timedelta(days=12), contact_id=customers[0].id, notes="Annual function: backdrop and invitation cards",
                     lines=[line(banner, 150, None, "15 × 10 ft stage backdrop"), line(cards, 500, 1.6, "Invitation cards"), line(design, 2)])
        later(now - timedelta(days=11), lambda: post("receipt", now - timedelta(days=11), contact_id=customers[0].id, amount="3000", account="1010",
                                                     reference_id=quote.id, notes=f"Advance for {quote.number}"))
        def convert():
            invoice = post("sale", now - timedelta(days=3), contact_id=customers[0].id, reference_id=quote.id, notes=quote.payload.get("notes", ""),
                           lines=[{k: v for k, v in x.items() if k in {"product_id", "quantity", "unit_price", "description"}} for x in quote.payload["lines"]])
            job(invoice, "printing", now + timedelta(days=2))
        later(now - timedelta(days=3), convert)
    later(now - timedelta(days=12), quotation)
    later(now - timedelta(days=1), lambda: job(post("quotation", now - timedelta(days=1), contact_id=customers[3].id, lines=[line(banner, 400, 22, "Site hoardings, 4 × 100 sq ft")]),
                                               "received", now + timedelta(days=10)))
    later(now, lambda: draft("sale", now, contact_id=customers[1].id, lines=[line(cards, 200, 2, "Reprint, new phone number")]))

    for days_ago, amount, account_from, expense_account, note in [(30, "35000", "1010", "6100", "Shop rent"), (28, "6200", "1000", "6100", "Electricity"),
                                                                  (8, "2400", "1000", "6200", "Banner delivery and fitting"), (2, "35000", "1010", "6100", "Shop rent")]:
        day = now - timedelta(days=days_ago)
        later(day, lambda day=day, amount=amount, a=account_from, e=expense_account, note=note: post("expense", day, amount=amount, expense_account=e, account=a, notes=note))

    # Steps add follow-ups (payments) while running, so keep taking the earliest.
    while queue:
        queue.sort(key=lambda x: (x[0], x[1]))
        _, _, step = queue.pop(0)
        step()
    db.flush()
    return {"customers": len(customers), "products": 9, "entries": counter}
