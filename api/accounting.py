"""Transactional posting engine. All postings serialize on the tenant row in PostgreSQL."""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from fastapi import HTTPException
from sqlalchemy import select, func
from . import models as m
from .calendar import fiscal_year, today, calendar_info
from .schemas import DocumentIn
from .security import allow_document, can_read_document, READ_COSTS, FINANCE
from .vat import ALLOWED_RATES, split_vat

D = Decimal
ZERO = D("0")
CENT = D("0.01")
QTY = D("0.0001")  # stock quantities are stored to 4 decimals
# The largest bill one document may hold. Ledger and stock columns are NUMERIC(20,2), so this leaves room for totals to add up.
MAX_BILL = D("1000000000000000")
ACCOUNTS = {
    "1000": ("Cash in hand", "asset"), "1010": ("Bank account", "asset"),
    "1100": ("Accounts receivable", "asset"), "1200": ("Inventory", "asset"),
    "1300": ("Input VAT", "asset"), "1900": ("Between warehouses", "asset"),
    "2000": ("Accounts payable", "liability"),
    "2100": ("Goods received, not billed", "liability"), "2200": ("Output VAT", "liability"),
    "3000": ("Owner equity / opening balance", "equity"),
    "4000": ("Sales revenue", "income"), "5000": ("Cost of goods sold", "expense"),
    "6000": ("Operating expenses", "expense"), "6100": ("Rent and utilities", "expense"),
    "6200": ("Transport and delivery", "expense"), "6300": ("Stock adjustment expense", "expense"),
}
STOCK_KINDS = {"sale", "goods_receipt", "sale_return", "purchase_return", "opening_stock", "stock_adjustment", "transfer"}
PREFIX = {"sale": "INV", "quotation": "QUO", "purchase_order": "PO", "goods_receipt": "GR", "purchase_bill": "BILL", "sale_return": "CN", "purchase_return": "PR", "receipt": "REC", "payment": "PAY", "expense": "EXP", "journal": "JV", "opening_balance": "OB", "opening_stock": "OS", "stock_adjustment": "ADJ", "transfer": "TR", "cash_transfer": "MV"}


def money(value):
    return D(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def first_warehouse(db, tenant_id):
    """The company's first warehouse, in the order the warehouse list shows them."""
    return db.scalar(select(m.Warehouse.id).where(m.Warehouse.tenant_id == tenant_id).order_by(m.Warehouse.name).limit(1))


def warehouse_names(db, ids):
    ids = {x for x in ids if x}
    return dict(db.execute(select(m.Warehouse.id, m.Warehouse.name).where(m.Warehouse.id.in_(ids))).all()) if ids else {}


def check_warehouse_balance(lines, db=None):
    """Every warehouse's share of an entry must balance on its own, so each warehouse's books balance."""
    difference = {}
    for line in lines:
        difference[line["warehouse_id"]] = difference.get(line["warehouse_id"], ZERO) + money(line["debit"]) - money(line["credit"])
    unbalanced = [warehouse_id for warehouse_id, value in difference.items() if value]
    if unbalanced:
        names = warehouse_names(db, unbalanced) if db is not None else {}
        raise HTTPException(422, f"This entry doesn't balance in {names.get(unbalanced[0], 'one warehouse')}.")


def settle_warehouse(db, tenant_id, doc, data):
    """The warehouse whose books a receipt or payment belongs to: that of the invoice or bill it settles."""
    for allocation in data.allocations:
        target = owned(db, m.Document, allocation.document_id, tenant_id)
        if target.warehouse_id:
            return target.warehouse_id
    if doc.reference_id:
        reference = owned(db, m.Document, doc.reference_id, tenant_id)
        if reference.warehouse_id:
            return reference.warehouse_id
        invoice = converted_invoice(db, reference) if reference.kind == "quotation" else None
        if invoice and invoice.warehouse_id:
            return invoice.warehouse_id
    return doc.warehouse_id


def require_warehouse(db, tenant_id, doc):
    """Fill in the only warehouse for one-warehouse companies; ask when there is a choice."""
    if doc.warehouse_id:
        return
    ids = db.scalars(select(m.Warehouse.id).where(m.Warehouse.tenant_id == tenant_id).limit(2)).all()
    if not ids:
        raise HTTPException(409, "Add a warehouse before recording transactions")
    if len(ids) > 1:
        raise HTTPException(422, "Choose a warehouse")
    doc.warehouse_id = ids[0]


def owned(db, model, record_id, tenant_id):
    record = db.scalar(select(model).where(model.id == record_id, model.tenant_id == tenant_id))
    if not record:
        raise HTTPException(404, "Record was not found in your company")
    return record


def tenant_lock(db, tenant_id):
    return db.scalar(select(m.Tenant).where(m.Tenant.id == tenant_id).with_for_update().execution_options(populate_existing=True))


def audit(db, user, action, record_id, details=None):
    db.add(m.Audit(tenant_id=user.tenant_id, user_id=user.id, action=action, record_id=record_id, details=details or {}))


def reversal_query(tenant_id, as_of=None):
    """Ids of documents undone by a linked reversal journal, such as a receipt whose cheque bounced."""
    query = select(m.Document.reference_id).where(m.Document.tenant_id == tenant_id, m.Document.kind == "journal", m.Document.status == "posted", m.Document.reference_id.is_not(None))
    return query.where(m.Document.date <= as_of) if as_of else query


def reversal_of(db, doc):
    """The posted journal that reverses this document, if any."""
    return db.scalar(select(m.Document.id).where(m.Document.tenant_id == doc.tenant_id, m.Document.kind == "journal", m.Document.status == "posted", m.Document.reference_id == doc.id))


def outstanding_many(db, tenant_id, docs, as_of=None):
    """What is still owed on each document, keyed by id: two grouped queries however many documents there are."""
    ids = [doc.id for doc in docs]
    if not ids:
        return {}
    allocation_query = (select(m.Allocation.document_id, func.sum(m.Allocation.amount)).join(m.Document, m.Allocation.payment_id == m.Document.id)
                        .where(m.Allocation.tenant_id == tenant_id, m.Allocation.document_id.in_(ids), m.Allocation.payment_id.not_in(reversal_query(tenant_id, as_of)))
                        .group_by(m.Allocation.document_id))
    # A supplier bill also drops by returns made against the goods receipt it bills.
    references = set(ids) | {doc.reference_id for doc in docs if doc.kind == "purchase_bill" and doc.reference_id}
    return_query = (select(m.Document.reference_id, func.sum(m.Document.total))
                    .where(m.Document.tenant_id == tenant_id, m.Document.reference_id.in_(references), m.Document.status == "posted", m.Document.kind.in_(["sale_return", "purchase_return"]))
                    .group_by(m.Document.reference_id))
    if as_of:
        allocation_query = allocation_query.where(m.Document.date <= as_of, m.Allocation.allocated_on <= as_of)
        return_query = return_query.where(m.Document.date <= as_of)
    allocated = {key: D(str(value)) for key, value in db.execute(allocation_query)}
    returned = {key: D(str(value)) for key, value in db.execute(return_query)}
    result = {}
    for doc in docs:
        if doc.payload.get("cash_sale"):
            result[doc.id] = ZERO
            continue
        less = allocated.get(doc.id, ZERO) + returned.get(doc.id, ZERO)
        if doc.kind == "purchase_bill" and doc.reference_id:
            less += returned.get(doc.reference_id, ZERO)
        result[doc.id] = money(max(ZERO, doc.total - less))
    return result


def outstanding(db, doc, as_of=None):
    return outstanding_many(db, doc.tenant_id, [doc], as_of)[doc.id]


def serialize_docs(db, docs, user):
    """Serialize a list with batched lookups, so long lists don't run queries per row."""
    docs = [doc for doc in docs if can_read_document(user, doc.kind)]
    owed = outstanding_many(db, user.tenant_id, docs)
    contact_ids = {doc.contact_id for doc in docs if doc.contact_id}
    contacts = {c.id: c for c in db.scalars(select(m.Contact).where(m.Contact.tenant_id == user.tenant_id, m.Contact.id.in_(contact_ids)))} if contact_ids else {}
    payments = [doc.id for doc in docs if doc.kind in {"receipt", "payment"} and doc.status == "posted"]
    reversals = dict(db.execute(select(m.Document.reference_id, m.Document.id).where(m.Document.tenant_id == user.tenant_id, m.Document.kind == "journal", m.Document.status == "posted", m.Document.reference_id.in_(payments))).all()) if payments else {}
    return [serialize_doc(db, doc, user, owed=owed[doc.id], contacts=contacts, reversals=reversals) for doc in docs]


def serialize_doc(db, doc, user, owed=None, contacts=None, reversals=None):
    if not can_read_document(user, doc.kind):
        raise HTTPException(403, "This transaction is restricted to your accounting team")
    if doc.contact_id:
        contact = contacts[doc.contact_id] if contacts is not None else owned(db, m.Contact, doc.contact_id, user.tenant_id)
    else:
        contact = None
    payload = dict(doc.payload)
    if user.role not in READ_COSTS:
        payload = {k: v for k, v in payload.items() if k not in {"entries", "cost_total"}}
        payload["lines"] = [{k: v for k, v in line.items() if k not in {"unit_cost", "cost", "inventory_cost"} and not (doc.kind in {"goods_receipt", "purchase_return", "stock_adjustment", "transfer"} and k in {"unit_price", "net", "tax", "total"})} for line in payload.get("lines", [])]
        if user.role == "Warehouse":
            payload.pop("net", None)
            payload.pop("tax", None)
            payload["amount"] = "0.00"
    financial = user.role != "Warehouse"
    links = {}
    if doc.kind == "quotation":
        invoice = converted_invoice(db, doc)
        links["converted_to"] = {"id": invoice.id, "number": invoice.number, "status": invoice.status} if invoice else None
        if financial:
            links["advance_paid"] = str(money(sum((r.total for r in advances_for(db, doc)), ZERO)))
    if doc.kind in {"receipt", "payment"} and doc.status == "posted":
        links["reversed_by"] = reversals.get(doc.id) if reversals is not None else reversal_of(db, doc)
    return {**links, "id": doc.id, "kind": doc.kind, "date": doc.date.isoformat(), "due_date": doc.due_date.isoformat() if doc.due_date else None,
            "contact_id": doc.contact_id, "contact_name": contact.name if contact else None,
            "warehouse_id": doc.warehouse_id, "reference_id": doc.reference_id, "number": doc.number,
            "status": doc.status, "total": str(money(doc.total)) if financial else "0.00",
            "outstanding": str(owed if owed is not None else outstanding(db, doc)) if financial else "0.00", "payload": payload,
            "version": doc.version, "job_status": doc.job_status, "delivery_date": doc.delivery_date.isoformat() if doc.delivery_date else None, "created_at": doc.created_at.isoformat(), "posted_at": doc.posted_at.isoformat() if doc.posted_at else None}


def validate_refs(db, user, data):
    if data.refund:
        if data.kind not in {"receipt", "payment"}:
            raise HTTPException(422, "Only a receipt or a payment can be a refund")
        if user.role not in FINANCE:
            raise HTTPException(403, "Only the owner or an accountant can record a refund")
        if data.allocations or data.reference_id:
            raise HTTPException(422, "A refund isn't set against an invoice. Remove the invoice link.")
    if data.contact_id:
        c = owned(db, m.Contact, data.contact_id, user.tenant_id)
        # A refund turns the money round: a payment back to a customer, or a receipt back from a supplier.
        refund = data.kind in {"receipt", "payment"} and data.refund
        customer_kinds = {"sale", "quotation", "sale_return"} | ({"payment"} if refund else {"receipt"})
        supplier_kinds = {"purchase_order", "goods_receipt", "purchase_bill", "purchase_return"} | ({"receipt"} if refund else {"payment"})
        if (data.kind in customer_kinds and c.kind == "supplier") or (data.kind in supplier_kinds and c.kind == "customer"):
            raise HTTPException(422, "Select a contact of the correct type for this transaction")
    for warehouse_id in [data.warehouse_id, data.destination_id]:
        if warehouse_id:
            owned(db, m.Warehouse, warehouse_id, user.tenant_id)
    if data.reference_id:
        owned(db, m.Document, data.reference_id, user.tenant_id)
    for line in data.lines:
        owned(db, m.Product, line.product_id, user.tenant_id)
    for line in data.entries:
        if line.contact_id:
            owned(db, m.Contact, line.contact_id, user.tenant_id)
        if line.warehouse_id:
            owned(db, m.Warehouse, line.warehouse_id, user.tenant_id)
    for allocation in data.allocations:
        owned(db, m.Document, allocation.document_id, user.tenant_id)


def check_vat(tenant, data: DocumentIn, tax_enabled):
    """Tax invoices stay behind the IRD gate. Internal 13% VAT is allowed for VAT-registered companies on sales and quotations."""
    if data.tax_invoice:
        if not tax_enabled:
            raise HTTPException(403, "Tax invoice issuance is disabled pending IRD verification. Save an internal transaction without VAT.")
        if not tenant.vat_registered or tenant.demo:
            raise HTTPException(403, "This company cannot issue VAT invoices")
    rates = {line.tax_rate for line in data.lines} - {D("0")}
    if not rates or data.kind == "sale_return":
        return  # Returns take their VAT from the original sale.
    if data.kind not in {"sale", "quotation"}:
        raise HTTPException(422, "VAT applies to sales and quotations only.")
    if not tenant.vat_registered:
        raise HTTPException(422, "Turn on 'Company is VAT registered' in Settings to add VAT.")
    if not rates <= ALLOWED_RATES:
        raise HTTPException(422, "VAT can only be 0% or 13%.")


def create_document(db, user, data: DocumentIn, tax_enabled=False):
    allow_document(user, data.kind)
    check_vat(db.get(m.Tenant, user.tenant_id), data, tax_enabled)
    calendar_info(data.date.isoformat())
    validate_refs(db, user, data)
    contact = owned(db, m.Contact, data.contact_id, user.tenant_id) if data.contact_id else None
    doc = m.Document(tenant_id=user.tenant_id, kind=data.kind, date=data.date,
                     due_date=data.due_date or (data.date + timedelta(days=contact.credit_days) if contact and data.kind in {"sale", "purchase_bill"} else None),
                     contact_id=data.contact_id, warehouse_id=data.warehouse_id, reference_id=data.reference_id,
                     created_by=user.id, payload=data.model_dump(mode="json"))
    db.add(doc)
    db.flush()
    audit(db, user, "draft.created", doc.id, {"kind": data.kind})
    return doc


def change_stock(db, tenant_id, doc, product_id, warehouse_id, quantity, value):
    stock = db.scalar(select(m.Stock).where(m.Stock.tenant_id == tenant_id, m.Stock.product_id == product_id, m.Stock.warehouse_id == warehouse_id))
    if stock is None:
        stock = m.Stock(tenant_id=tenant_id, product_id=product_id, warehouse_id=warehouse_id, quantity=ZERO, value=ZERO)
        db.add(stock)
    new_quantity = stock.quantity + quantity
    new_value = money(stock.value + value)
    if new_quantity < 0 or new_value < 0:
        raise HTTPException(409, "Insufficient stock or stock value. Check the warehouse and quantity.")
    if not new_quantity and new_value:
        raise HTTPException(409, "Stock quantity and value would disagree")
    stock.quantity, stock.value = new_quantity, new_value
    db.add(m.StockMovement(tenant_id=tenant_id, document_id=doc.id, product_id=product_id, warehouse_id=warehouse_id, date=doc.date, quantity=quantity, value=money(value)))


def stock_cost(db, tenant_id, product_id, warehouse_id, quantity):
    stock = db.scalar(select(m.Stock).where(m.Stock.tenant_id == tenant_id, m.Stock.product_id == product_id, m.Stock.warehouse_id == warehouse_id))
    if stock is None or stock.quantity < quantity:
        raise HTTPException(409, "Insufficient stock. Receive stock before posting this transaction.")
    return stock.value if stock.quantity == quantity else money(stock.value / stock.quantity * quantity)


def allocate(db, user, payment, allocations):
    if allocations and payment.payload.get("refund"):
        raise HTTPException(422, "A refund isn't set against an invoice")
    if allocations and payment.status == "posted" and reversal_of(db, payment):
        raise HTTPException(409, "This payment was reversed, so it can't settle an invoice")
    already = db.scalar(select(func.coalesce(func.sum(m.Allocation.amount), 0)).where(m.Allocation.tenant_id == user.tenant_id, m.Allocation.payment_id == payment.id)) or ZERO
    if sum((a.amount for a in allocations), ZERO) + already > payment.total:
        raise HTTPException(422, "Allocations exceed the available payment amount")
    for a in allocations:
        target = owned(db, m.Document, a.document_id, user.tenant_id)
        if target.status != "posted" or target.contact_id != payment.contact_id or target.kind != ("sale" if payment.kind == "receipt" else "purchase_bill"):
            raise HTTPException(422, "Allocate only to a posted invoice for the same contact")
        if payment.warehouse_id and target.warehouse_id and target.warehouse_id != payment.warehouse_id:
            # Each warehouse's receivables and payables stay its own: money moves, debts don't.
            name = warehouse_names(db, [payment.warehouse_id]).get(payment.warehouse_id, "another warehouse")
            short = name[:-len(" warehouse")] if name.lower().endswith(" warehouse") else name
            verb, bill = ("received", "invoice") if payment.kind == "receipt" else ("paid", "bill")
            raise HTTPException(409, f"This advance was {verb} in {name}. Move it with Move money between warehouses, or allocate it to a {short} {bill}.")
        effective_date = payment.date if payment.status == "draft" else today()
        if target.date > effective_date:
            raise HTTPException(422, "An allocation cannot precede the invoice date")
        if a.amount > outstanding(db, target):
            raise HTTPException(422, "Allocation exceeds the invoice's remaining balance")
        db.add(m.Allocation(tenant_id=user.tenant_id, payment_id=payment.id, document_id=target.id, amount=money(a.amount), allocated_on=effective_date))
        db.flush()


def converted_invoice(db, quotation, exclude=None):
    """The posted or draft invoice made from this quotation, if any."""
    query = select(m.Document).where(m.Document.tenant_id == quotation.tenant_id, m.Document.kind == "sale", m.Document.reference_id == quotation.id)
    if exclude:
        query = query.where(m.Document.id != exclude)
    return db.scalars(query.order_by(m.Document.created_at)).first()


def unallocated(db, receipt):
    if receipt.status == "posted" and reversal_of(db, receipt):
        return ZERO
    used = db.scalar(select(func.coalesce(func.sum(m.Allocation.amount), 0)).where(m.Allocation.tenant_id == receipt.tenant_id, m.Allocation.payment_id == receipt.id)) or ZERO
    return money(receipt.total - used)


def advances_for(db, quotation):
    """Posted receipts taken as advances against a quotation."""
    return list(db.scalars(select(m.Document).where(m.Document.tenant_id == quotation.tenant_id, m.Document.kind == "receipt", m.Document.status == "posted", m.Document.reference_id == quotation.id, m.Document.id.not_in(reversal_query(quotation.tenant_id))).order_by(m.Document.date, m.Document.created_at)))


def apply_advances(db, user, doc):
    """Settle an invoice from advances paid on its quotation, oldest first.

    Runs when the invoice is posted (advances taken earlier) and when an advance is posted
    against a quotation that has already become an invoice.
    """
    if doc.kind == "sale" and doc.reference_id:
        invoice, receipts = doc, advances_for(db, owned(db, m.Document, doc.reference_id, doc.tenant_id))
    elif doc.kind == "receipt" and doc.reference_id:
        target = owned(db, m.Document, doc.reference_id, doc.tenant_id)
        invoice = target if target.kind == "sale" else converted_invoice(db, target)
        receipts = [doc]
        # A payment made straight against an invoice with no explicit split goes to that invoice.
        if target.kind == "sale" and db.scalar(select(func.count()).select_from(m.Allocation).where(m.Allocation.payment_id == doc.id)):
            return
    else:
        return
    if not invoice or invoice.status != "posted":
        return
    for receipt in receipts:
        if receipt.warehouse_id and invoice.warehouse_id and receipt.warehouse_id != invoice.warehouse_id:
            continue  # An advance taken in another warehouse stays there until the money is moved.
        due, free = outstanding(db, invoice), unallocated(db, receipt)
        amount = min(due, free)
        if amount <= 0:
            continue
        on = max(receipt.date, invoice.date)
        db.add(m.Allocation(tenant_id=doc.tenant_id, payment_id=receipt.id, document_id=invoice.id, amount=amount, allocated_on=on))
        db.flush()
        audit(db, user, "advance.applied", invoice.id, {"receipt": receipt.number, "amount": str(amount)})


def post_document(db, user, doc_id, key, tax_enabled=False):
    tenant = tenant_lock(db, user.tenant_id)
    doc = owned(db, m.Document, doc_id, tenant.id)
    allow_document(user, doc.kind)
    if not key or not 8 <= len(key) <= 128:
        raise HTTPException(422, "An Idempotency-Key of 8–128 characters is required")
    operation = f"post:{doc_id}"
    prior = db.scalar(select(m.Idempotency).where(m.Idempotency.tenant_id == tenant.id, m.Idempotency.key == key))
    if prior:
        if prior.operation != operation:
            raise HTTPException(409, "This idempotency key belongs to a different operation")
        return owned(db, m.Document, prior.result_id, tenant.id)
    if doc.status != "draft":
        raise HTTPException(409, "This transaction is already posted")
    if tenant.locked_through and doc.date <= tenant.locked_through:
        raise HTTPException(409, "This fiscal period is locked")
    if doc.date > today():
        raise HTTPException(422, "Future transactions cannot be posted")
    data = DocumentIn.model_validate(doc.payload)
    validate_refs(db, user, data)
    check_vat(tenant, data, tax_enabled)
    # The warehouse whose books this goes in. Still a draft, so the document may be corrected here.
    if doc.kind in {"receipt", "payment"} and not data.refund:
        doc.warehouse_id = settle_warehouse(db, tenant.id, doc, data)
    elif doc.kind in {"purchase_bill", "journal"} and doc.reference_id:
        # A bill sits with its goods receipt; a reversal undoes the original where it was posted.
        doc.warehouse_id = owned(db, m.Document, doc.reference_id, tenant.id).warehouse_id or doc.warehouse_id
    elif doc.kind in {"sale_return", "purchase_return"} and doc.reference_id and not doc.warehouse_id:
        # Returns go back to the original's warehouse (a different one is refused further down).
        doc.warehouse_id = owned(db, m.Document, doc.reference_id, tenant.id).warehouse_id
    if doc.kind not in {"quotation", "purchase_order"}:
        require_warehouse(db, tenant.id, doc)
    if doc.kind in STOCK_KINDS:
        if tenant.last_stock_date and doc.date < tenant.last_stock_date:
            raise HTTPException(409, "Backdated stock movements are not supported. Use the latest stock date or later.")
        tenant.last_stock_date = doc.date
    reference = owned(db, m.Document, doc.reference_id, tenant.id) if doc.reference_id else None
    if doc.kind == "sale" and reference:
        # An invoice converted from a quotation: same customer, and each quotation becomes one invoice.
        if reference.kind != "quotation" or reference.contact_id != doc.contact_id:
            raise HTTPException(422, "Convert only a quotation for the same customer")
        if converted_invoice(db, reference, exclude=doc.id):
            raise HTTPException(409, "This quotation has already been converted to an invoice")
    if doc.kind == "receipt" and reference:
        # An advance against a quotation, or a payment against an invoice.
        if reference.kind not in {"quotation", "sale"} or reference.contact_id != doc.contact_id:
            raise HTTPException(422, "Link a payment only to a quotation or invoice for the same customer")
    if doc.kind in {"sale_return", "purchase_return", "purchase_bill"}:
        expected = {"sale_return": "sale", "purchase_return": "goods_receipt", "purchase_bill": "goods_receipt"}[doc.kind]
        if not reference or reference.kind != expected or reference.status != "posted" or reference.contact_id != doc.contact_id:
            raise HTTPException(422, f"Select the original posted {expected.replace('_', ' ')} for this contact")
        if doc.date < reference.date:
            raise HTTPException(422, "A correction cannot precede the original transaction")
        if doc.kind.endswith("return") and doc.warehouse_id != reference.warehouse_id:
            raise HTTPException(422, "Return goods to/from the original warehouse")
    if doc.kind == "purchase_bill":
        if db.scalar(select(m.Document.id).where(m.Document.tenant_id == tenant.id, m.Document.reference_id == reference.id, m.Document.kind == "purchase_bill", m.Document.status == "posted")):
            raise HTTPException(409, "This goods receipt has already been billed")
        # Reject billing after an unbilled return; the remaining quantity needs a new receipt.
        if db.scalar(select(m.Document.id).where(m.Document.tenant_id == tenant.id, m.Document.reference_id == reference.id, m.Document.kind == "purchase_return", m.Document.status == "posted")):
            raise HTTPException(409, "This receipt has returns. Resolve with your accountant before billing.")
    financial_lines = []

    def entry(account, debit=ZERO, credit=ZERO, contact_id=None, warehouse_id=None):
        if money(debit) or money(credit):
            financial_lines.append({"account": account, "debit": money(debit), "credit": money(credit), "contact_id": contact_id, "warehouse_id": warehouse_id or doc.warehouse_id})

    lines, net, tax, cost_total = [], ZERO, ZERO, ZERO
    if doc.kind in STOCK_KINDS | {"quotation", "purchase_order"}:
        if not data.lines:
            raise HTTPException(422, "Add at least one product")
        # VAT is worked out on the bill total (like a paper VAT bill), then shared across lines.
        split = None
        if not doc.kind.endswith("return"):
            amounts = [money(x.quantity * x.unit_price - x.discount) for x in data.lines]
            if any(a < 0 for a in amounts):
                raise HTTPException(422, "Discount cannot exceed the line value")
            if sum(amounts, ZERO) * D("1.13") >= MAX_BILL:
                raise HTTPException(422, "This bill is too large to record. Split it into smaller bills.")
            split = split_vat(amounts, [x.tax_rate for x in data.lines], data.prices_include_vat)
        previous_returns = db.scalars(select(m.Document).where(m.Document.tenant_id == tenant.id, m.Document.reference_id == doc.reference_id, m.Document.kind == doc.kind, m.Document.status == "posted")).all() if doc.kind.endswith("return") else []
        for index, item in enumerate(data.lines):
            product = owned(db, m.Product, item.product_id, tenant.id)
            qty = (item.quantity * (product.pack_size if item.unit == "pack" else 1)).quantize(QTY, rounding=ROUND_HALF_UP)
            if qty <= 0:
                raise HTTPException(422, f"{item.quantity} packs of {product.name} is less than 0.0001 {product.unit}. Enter a larger quantity.")
            if qty > MAX_BILL:
                raise HTTPException(422, f"The quantity of {product.name} is too large to record")
            unit_price, discount, rate = item.unit_price, item.discount, item.tax_rate
            original = None
            if doc.kind.endswith("return"):
                original = next((x for x in reference.payload["lines"] if x["product_id"] == item.product_id), None)
                if not original:
                    raise HTTPException(422, "This product is not in the original document")
                returned = sum((D(x["quantity"]) for d in previous_returns for x in d.payload["lines"] if x["product_id"] == item.product_id), ZERO)
                if qty + returned > D(original["quantity"]):
                    raise HTTPException(409, "Return quantity exceeds the quantity remaining from the original transaction")
                # Return net price and original stock cost, including any original line discount.
                line_net = money(D(original["net"]) * qty / D(original["quantity"]))
                line_tax = money(D(original["tax"]) * qty / D(original["quantity"]))
                if qty + returned == D(original["quantity"]):
                    old_net = sum((D(x["net"]) for d in previous_returns for x in d.payload["lines"] if x["product_id"] == item.product_id), ZERO)
                    old_tax = sum((D(x["tax"]) for d in previous_returns for x in d.payload["lines"] if x["product_id"] == item.product_id), ZERO)
                    line_net, line_tax = D(original["net"]) - old_net, D(original["tax"]) - old_tax
                unit_price = D(original["unit_price"])
            else:
                line_net, line_tax = split[index]
            cost = ZERO
            if not product.track_stock:
                # Services carry no stock: they can be sold, quoted, billed and returned, but never received or moved.
                if doc.kind in {"goods_receipt", "opening_stock", "stock_adjustment", "transfer", "purchase_return"}:
                    raise HTTPException(422, f"{product.name} is a service and holds no stock")
            elif doc.kind in {"goods_receipt", "opening_stock"} or (doc.kind == "stock_adjustment" and data.adjustment == "increase"):
                cost = line_net
                if cost <= 0:
                    raise HTTPException(422, "Incoming stock must have a positive purchase cost")
                change_stock(db, tenant.id, doc, product.id, doc.warehouse_id, qty, cost)
            elif doc.kind in {"sale", "transfer"} or (doc.kind == "stock_adjustment" and data.adjustment == "decrease"):
                cost = stock_cost(db, tenant.id, product.id, doc.warehouse_id, qty)
                change_stock(db, tenant.id, doc, product.id, doc.warehouse_id, -qty, -cost)
                if doc.kind == "transfer":
                    if not data.destination_id or data.destination_id == doc.warehouse_id:
                        raise HTTPException(422, "Choose a different destination warehouse")
                    change_stock(db, tenant.id, doc, product.id, data.destination_id, qty, cost)
            elif doc.kind == "sale_return":
                cost = money(D(original["cost"]) * qty / D(original["quantity"]))
                if qty + returned == D(original["quantity"]):
                    cost = D(original["cost"]) - sum((D(x["cost"]) for d in previous_returns for x in d.payload["lines"] if x["product_id"] == item.product_id), ZERO)
                change_stock(db, tenant.id, doc, product.id, doc.warehouse_id, qty, cost)
            elif doc.kind == "purchase_return":
                # Return at the receipt's cost; recognize any difference from current average explicitly.
                cost = stock_cost(db, tenant.id, product.id, doc.warehouse_id, qty)
                change_stock(db, tenant.id, doc, product.id, doc.warehouse_id, -qty, -cost)
            lines.append({"description": item.description.strip(), "product_id": product.id, "name": product.name, "sku": product.sku, "unit": product.unit, "quantity": str(qty), "unit_price": str(unit_price if item.unit == "base" else unit_price / product.pack_size), "discount": str(discount), "tax_rate": str(rate), "net": str(line_net), "tax": str(line_tax), "total": str(line_net + line_tax), "cost": str(cost)})
            net += line_net
            tax += line_tax
            cost_total += cost
            db.flush()
    total = money(net + tax)
    contact_id = doc.contact_id
    if doc.kind in {"sale", "quotation", "purchase_order", "goods_receipt", "purchase_bill", "sale_return", "purchase_return", "receipt", "payment"} and not contact_id:
        raise HTTPException(422, "Choose a customer or supplier")
    if doc.kind == "sale":
        entry(data.account if data.cash_sale else "1100", total, contact_id=contact_id if not data.cash_sale else None)
        entry("4000", credit=net)
        entry("2200", credit=tax)
        entry("5000", cost_total)
        entry("1200", credit=cost_total)
    elif doc.kind == "goods_receipt":
        if tax:
            raise HTTPException(422, "Record supplier VAT on the supplier bill, not the goods receipt")
        entry("1200", net)
        entry("2100", credit=net)
    elif doc.kind == "purchase_bill":
        net = reference.total
        # v1 supplier bills settle one full goods receipt; VAT is a separately reviewed capability.
        if data.lines or data.amount or data.tax_invoice:
            raise HTTPException(422, "Supplier bills inherit the full receipt value; do not add lines, amounts, or VAT")
        total, lines = net, reference.payload["lines"]
        entry("2100", net)
        entry("2000", credit=net, contact_id=contact_id)
    elif doc.kind == "sale_return":
        entry("4000", net)
        entry("2200", tax)
        entry(reference.payload.get("account", "1000") if reference.payload.get("cash_sale") else "1100", credit=total, contact_id=contact_id if not reference.payload.get("cash_sale") else None)
        entry("1200", cost_total)
        entry("5000", credit=cost_total)
    elif doc.kind == "purchase_return":
        bill = db.scalar(select(m.Document).where(m.Document.tenant_id == tenant.id, m.Document.reference_id == reference.id, m.Document.kind == "purchase_bill", m.Document.status == "posted"))
        entry("2000" if bill else "2100", total, contact_id=contact_id if bill else None)
        entry("1200", credit=cost_total)
        difference = cost_total - total
        entry("6300", max(difference, ZERO), max(-difference, ZERO))
    elif doc.kind == "opening_stock":
        entry("1200", net)
        entry("3000", credit=net)
    elif doc.kind == "stock_adjustment":
        if data.adjustment == "increase":
            entry("1200", cost_total)
            entry("6300", credit=cost_total)
        else:
            entry("6300", cost_total)
            entry("1200", credit=cost_total)
        total = cost_total
    elif doc.kind == "transfer":
        # The stock's value leaves one warehouse's books and enters the other's, through 1900.
        entry("1200", credit=cost_total)
        entry("1900", cost_total)
        entry("1200", cost_total, warehouse_id=data.destination_id)
        entry("1900", credit=cost_total, warehouse_id=data.destination_id)
    elif doc.kind == "cash_transfer":
        total = money(data.amount)
        if total <= 0:
            raise HTTPException(422, "Enter a positive amount")
        destination = data.destination_id or doc.warehouse_id
        if destination == doc.warehouse_id:
            if data.from_account == data.to_account:
                raise HTTPException(422, "Choose where the money goes: a different cash or bank account, or another warehouse.")
            entry(data.to_account, total)
            entry(data.from_account, credit=total)
        else:
            # Like a stock transfer: the money leaves one warehouse's books and enters the other's, through 1900.
            entry(data.from_account, credit=total)
            entry("1900", total)
            entry(data.to_account, total, warehouse_id=destination)
            entry("1900", credit=total, warehouse_id=destination)
    elif doc.kind in {"receipt", "payment", "expense"}:
        total = money(data.amount)
        if total <= 0:
            raise HTTPException(422, "Enter a positive amount")
        if data.refund and doc.kind in {"receipt", "payment"}:
            # A refund can only settle money already owed the other way round.
            account = "1100" if doc.kind == "payment" else "2000"
            # Only credit held in this warehouse's books: another warehouse's credit stays there until the money is moved.
            balance = db.scalar(select(func.coalesce(func.sum(m.LedgerLine.debit - m.LedgerLine.credit), 0))
                                .where(m.LedgerLine.tenant_id == tenant.id, m.LedgerLine.account == account, m.LedgerLine.contact_id == contact_id,
                                       m.LedgerLine.warehouse_id == doc.warehouse_id)) or ZERO
            available = money(-D(str(balance)) if account == "1100" else D(str(balance)))
            who = "this customer" if account == "1100" else "this supplier"
            where = warehouse_names(db, [doc.warehouse_id]).get(doc.warehouse_id, "this warehouse")
            if available <= 0:
                raise HTTPException(422, f"There is nothing to refund: {'you owe ' + who if account == '1100' else who + ' owes you'} nothing in {where}.")
            if total > available:
                raise HTTPException(422, f"You can refund at most Rs. {available:,}, the amount {'you owe ' + who if account == '1100' else who + ' owes you'} in {where}.")
        if doc.kind == "receipt":
            entry(data.account, total)
            entry("2000" if data.refund else "1100", credit=total, contact_id=contact_id)
        elif doc.kind == "payment":
            entry("1100" if data.refund else "2000", total, contact_id=contact_id)
            entry(data.account, credit=total)
        else:
            entry(data.expense_account, total)
            entry(data.account, credit=total)
    elif doc.kind in {"journal", "opening_balance"}:
        if len(data.entries) < 2:
            raise HTTPException(422, "A journal needs at least two entries")
        for item in data.entries:
            # "Between warehouses" (1900) is only for the Advanced style; Simple users never see it.
            if item.account not in ACCOUNTS or (item.debit and item.credit) or (item.account == "1900" and not tenant.advanced_accounting):
                raise HTTPException(422, "Choose a valid account and a debit or credit per line")
            if item.account == "1200":
                raise HTTPException(422, "Use stock documents to change inventory, preserving ledger reconciliation")
            if item.account in {"1100", "2000"} and not item.contact_id:
                raise HTTPException(422, "Receivable and payable entries need a contact")
            entry(item.account, item.debit, item.credit, item.contact_id, item.warehouse_id)
        total = sum((x["debit"] for x in financial_lines), ZERO)
        if doc.kind == "journal" and reference:
            if reference.kind not in {"journal", "receipt", "payment"} or reference.status != "posted":
                raise HTTPException(422, "Only a posted journal, receipt or payment can be reversed with a linked journal")
            old_journal = db.scalar(select(m.Journal).where(m.Journal.document_id == reference.id, m.Journal.tenant_id == tenant.id))
            old_lines = db.scalars(select(m.LedgerLine).where(m.LedgerLine.journal_id == old_journal.id, m.LedgerLine.tenant_id == tenant.id)).all()
            normalize = lambda rows: sorted((x["account"], str(money(x["debit"])), str(money(x["credit"])), x.get("contact_id") or "") for x in rows)
            reversed_lines = [{"account": x.account, "debit": x.credit, "credit": x.debit, "contact_id": x.contact_id} for x in old_lines]
            if normalize(financial_lines) != normalize(reversed_lines):
                raise HTTPException(422, "A reversal must exactly reverse the original journal")
            # Undo each line in the warehouse it was posted in.
            financial_lines[:] = [{**x, "debit": money(x["debit"]), "credit": money(x["credit"]), "warehouse_id": old.warehouse_id} for x, old in zip(reversed_lines, old_lines)]
            if db.scalar(select(m.Document.id).where(m.Document.tenant_id == tenant.id, m.Document.reference_id == reference.id, m.Document.status == "posted", m.Document.kind == "journal")):
                raise HTTPException(409, "This has already been reversed")
    if sum((x["debit"] for x in financial_lines), ZERO) != sum((x["credit"] for x in financial_lines), ZERO):
        raise HTTPException(422, "Journal debits must equal credits")
    check_warehouse_balance(financial_lines, db)
    if doc.kind not in {"quotation", "purchase_order", "transfer"} and not financial_lines:
        raise HTTPException(422, "This transaction has no financial value")
    fy = fiscal_year(doc.date)
    sequence_key = f"{fy}:{doc.kind}"
    seq = dict(tenant.sequences)
    seq[sequence_key] = seq.get(sequence_key, 0) + 1
    tenant.sequences = seq
    doc.number = f"{PREFIX[doc.kind]}-{fy}-{seq[sequence_key]:05d}"
    doc.total = total
    doc.payload = {**doc.payload, "warehouse_id": doc.warehouse_id, "lines": lines, "net": str(net), "tax": str(tax), "cost_total": str(cost_total)}
    if financial_lines:
        description = f"{doc.number} {data.notes}"
        if doc.kind == "transfer":
            # Same wording as migration 011, whose downgrade finds transfer journals by this prefix.
            names = warehouse_names(db, [doc.warehouse_id, data.destination_id])
            description = f"Stock moved {doc.number} from {names.get(doc.warehouse_id, '')} to {names.get(data.destination_id, '')}"
        journal = m.Journal(tenant_id=tenant.id, document_id=doc.id, date=doc.date, description=description[:300])
        db.add(journal)
        db.flush()
        for line in financial_lines:
            db.add(m.LedgerLine(tenant_id=tenant.id, journal_id=journal.id, **line))
    # Flush all content while draft, then freeze it. Posted-document DB triggers reject later edits.
    db.flush()
    if doc.kind in {"receipt", "payment"}:
        allocate(db, user, doc, data.allocations)
    doc.status = "posted"
    doc.posted_at = m.now()
    doc.version += 1
    db.add(m.Idempotency(tenant_id=tenant.id, key=key, operation=operation, result_id=doc.id))
    audit(db, user, "transaction.posted", doc.id, {"number": doc.number, "total": str(total)})
    db.flush()
    # Only after the posted record is final: advances touch allocations, never the document itself.
    apply_advances(db, user, doc)
    return doc
