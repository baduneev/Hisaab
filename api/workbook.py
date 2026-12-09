"""Excel backup of one company's records: one sheet per kind of record, plus the main reports.

Every query is scoped to the tenant. Amounts are written as numbers (so Excel can sum them)
and dates as dates. Text from the records is always stored as text, never as a formula:
openpyxl would otherwise turn a value such as "=HYPERLINK(...)" typed into a contact name
into a live formula in the backup.
"""
import io
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import nepali_datetime as nd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select

from . import models as m, reports
from .accounting import ACCOUNTS
from .calendar import fiscal_year, today
from .scope import document_filter

KIND_LABELS = {
    "sale": "Sales invoice", "quotation": "Quotation", "purchase_order": "Purchase order", "goods_receipt": "Goods receipt",
    "purchase_bill": "Supplier bill", "sale_return": "Sales return", "purchase_return": "Purchase return",
    "receipt": "Customer receipt", "payment": "Supplier payment", "expense": "Expense", "journal": "Journal entry",
    "opening_balance": "Opening balances", "opening_stock": "Opening stock", "stock_adjustment": "Stock adjustment",
    "transfer": "Stock transfer", "cash_transfer": "Money moved",
}
MONEY, QUANTITY, DATE, PERCENT = "#,##0.00", "#,##0.00##", "yyyy-mm-dd", "0.00"
HEADER_FILL = PatternFill("solid", start_color="FFE8F3E1")
HEADER_FONT = Font(bold=True, color="FF163A2B")
NEPAL = timezone(timedelta(hours=5, minutes=45))


def bs(day):
    return nd.date.from_datetime_date(day).isoformat() if day else None


def fiscal_start(day: date) -> date:
    """AD date of 1 Shrawan that opens the fiscal year containing day."""
    return nd.date(int(fiscal_year(day).split("/")[0]), 4, 1).to_datetime_date()


def num(value):
    return None if value in (None, "") else float(Decimal(str(value)))


def sheet(wb, title, columns, rows, totals=None):
    """columns: (heading, width, number_format or None for text). Rows are lists in column order."""
    ws = wb.create_sheet(title)
    ws.append([heading for heading, _, _ in columns])
    for index, (_, width, _) in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=index)
        cell.font, cell.fill, cell.alignment = HEADER_FONT, HEADER_FILL, Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(index)].width = width
    for row in rows + ([totals] if totals else []):
        ws.append([None] * len(columns))
        r = ws.max_row
        for index, ((_, _, fmt), value) in enumerate(zip(columns, row), start=1):
            cell = ws.cell(row=r, column=index, value=value)
            if fmt and value is not None:
                cell.number_format = fmt
            elif isinstance(value, str):
                cell.data_type = "s"  # text stays text, even when it starts with "="
    if totals:
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(rows) + 1}"
    return ws


def build(db, tenant_id, prepared_by: str, warehouse_id: str | None = None) -> bytes:
    """warehouse_id: only that warehouse's books (its transactions, stock, journal and reports). Contacts and
    products are listed whole, as on screen; contact balances are what each owes that warehouse."""
    tenant = db.get(m.Tenant, tenant_id)
    end = today()
    fy_start = fiscal_start(end)
    contacts = {c.id: c for c in db.scalars(select(m.Contact).where(m.Contact.tenant_id == tenant_id).order_by(m.Contact.name))}
    products = {p.id: p for p in db.scalars(select(m.Product).where(m.Product.tenant_id == tenant_id).order_by(m.Product.name))}
    warehouses = {w.id: w for w in db.scalars(select(m.Warehouse).where(m.Warehouse.tenant_id == tenant_id).order_by(m.Warehouse.name))}
    doc_query = select(m.Document).where(m.Document.tenant_id == tenant_id)
    docs = db.scalars((doc_query.where(document_filter(warehouse_id)) if warehouse_id else doc_query).order_by(m.Document.date, m.Document.created_at)).all()
    contact_name = lambda cid: contacts[cid].name if cid in contacts else None

    wb = Workbook()
    about = wb.active
    about.title = "About this backup"
    generated = datetime.now(NEPAL)
    for label, value in [
        ("Company", tenant.name), ("PAN", tenant.pan or None),
        *([("Warehouse", warehouses[warehouse_id].name)] if warehouse_id else []),
        ("Backup made", generated.strftime("%Y-%m-%d %H:%M") + " Nepal time"),
        ("Records up to", f"{end.isoformat()} AD ({bs(end)} BS)"),
        ("Fiscal year", f"{fiscal_year(end)} (from {fy_start.isoformat()} AD)"),
        ("Made by", prepared_by),
        ("Note", "Hisaab replaces this whole file at every backup. Make your own edits in a copy."),
    ]:
        about.append([label, value])
        about.cell(row=about.max_row, column=1).font = Font(bold=True, color="FF163A2B")
        if isinstance(value, str):
            about.cell(row=about.max_row, column=2).data_type = "s"
    about.column_dimensions["A"].width, about.column_dimensions["B"].width = 18, 80

    scoped = {"warehouse_id": warehouse_id}
    balances = reports.contact_balances(db, tenant_id, **scoped)
    sheet(wb, "Contacts",
          [("Name", 32, None), ("Type", 12, None), ("PAN", 14, None), ("Phone", 16, None), ("Email", 28, None), ("Address", 32, None), ("Credit days", 12, "0"), ("Balance (Rs.)", 16, MONEY)],
          [[c.name, c.kind.title(), c.pan or None, c.phone or None, c.email or None, c.address or None, c.credit_days, num(balances.get(c.id, 0))] for c in contacts.values()])

    sheet(wb, "Products",
          [("Name", 32, None), ("SKU", 14, None), ("Category", 16, None), ("Unit", 10, None), ("Pack unit", 10, None), ("Pack size", 10, QUANTITY), ("Sale price (Rs.)", 16, MONEY), ("Reorder level", 14, QUANTITY)],
          [[p.name, p.sku, p.category, p.unit, p.pack_unit, num(p.pack_size), num(p.sale_price), num(p.reorder_level)] for p in products.values()])

    stock_query = select(m.Stock).where(m.Stock.tenant_id == tenant_id)
    stock = db.scalars(stock_query.where(m.Stock.warehouse_id == warehouse_id) if warehouse_id else stock_query).all()
    stock_rows = sorted(([products[s.product_id].name, products[s.product_id].sku, warehouses[s.warehouse_id].name, warehouses[s.warehouse_id].branch, num(s.quantity), products[s.product_id].unit, num(s.value)] for s in stock), key=lambda r: (r[0], r[2]))
    sheet(wb, "Stock",
          [("Product", 32, None), ("SKU", 14, None), ("Warehouse", 20, None), ("Branch", 18, None), ("Quantity", 12, QUANTITY), ("Unit", 10, None), ("Value at cost (Rs.)", 18, MONEY)],
          stock_rows, totals=["Total", None, None, None, None, None, sum((r[6] or 0) for r in stock_rows)] if stock_rows else None)

    sheet(wb, "Transactions",
          [("Date (AD)", 12, DATE), ("Date (BS)", 12, None), ("Number", 22, None), ("Type", 18, None), ("Status", 10, None), ("Customer / supplier", 30, None), ("Due date", 12, DATE), ("Warehouse", 18, None), ("Total (Rs.)", 16, MONEY), ("Notes", 40, None)],
          [[d.date, bs(d.date), d.number or "Draft", KIND_LABELS.get(d.kind, d.kind), d.status.title(), contact_name(d.contact_id), d.due_date, warehouses[d.warehouse_id].name if d.warehouse_id in warehouses else None, num(d.total), (d.payload or {}).get("notes") or None] for d in docs])

    line_rows = []
    for d in docs:
        for line in (d.payload or {}).get("lines") or []:
            product = products.get(line.get("product_id"))
            line_rows.append([d.date, d.number or "Draft", KIND_LABELS.get(d.kind, d.kind), d.status.title(), line.get("name") or (product.name if product else None), line.get("sku") or (product.sku if product else None),
                              num(line.get("quantity")), line.get("unit") or (product.unit if product else None), num(line.get("unit_price")), num(line.get("discount")), num(line.get("tax_rate")), num(line.get("net")), num(line.get("tax"))])
    sheet(wb, "Transaction lines",
          [("Date (AD)", 12, DATE), ("Number", 22, None), ("Type", 18, None), ("Status", 10, None), ("Product", 30, None), ("SKU", 14, None), ("Quantity", 12, QUANTITY), ("Unit", 10, None), ("Unit price (Rs.)", 16, MONEY), ("Discount (Rs.)", 14, MONEY), ("Tax rate (%)", 12, PERCENT), ("Net (Rs.)", 14, MONEY), ("Tax (Rs.)", 12, MONEY)],
          line_rows)

    numbers = {d.id: d.number for d in docs}
    ledger = sorted(reports.ledger_rows(db, tenant_id, **scoped), key=lambda row: (row[1].date, numbers.get(row[1].document_id) or "", row[0].account))
    journal_rows = [[j.date, bs(j.date), numbers.get(j.document_id), j.description, line.account, ACCOUNTS.get(line.account, ("", ""))[0], num(line.debit) or None, num(line.credit) or None, contact_name(line.contact_id)] for line, j in ledger]
    sheet(wb, "Journal",
          [("Date (AD)", 12, DATE), ("Date (BS)", 12, None), ("Number", 22, None), ("Description", 40, None), ("Account", 10, None), ("Account name", 28, None), ("Debit (Rs.)", 15, MONEY), ("Credit (Rs.)", 15, MONEY), ("Customer / supplier", 28, None)],
          journal_rows, totals=["Total", None, None, None, None, None, sum((r[6] or 0) for r in journal_rows), sum((r[7] or 0) for r in journal_rows), None] if journal_rows else None)

    trial = reports.trial_balance(db, tenant_id, end, **scoped)
    sheet(wb, "Trial balance",
          [("Account", 10, None), ("Name", 32, None), ("Type", 12, None), ("Debit (Rs.)", 16, MONEY), ("Credit (Rs.)", 16, MONEY)],
          [[r["account"], r["name"], r["type"].title(), num(r["debit"]), num(r["credit"])] for r in trial],
          totals=["Total", None, None, sum(num(r["debit"]) for r in trial), sum(num(r["credit"]) for r in trial)])

    statements = reports.financial_statements(db, tenant_id, fy_start, end, **scoped)
    pl = statements["profit_loss"]
    sheet(wb, "Profit and loss",
          [("Group", 12, None), ("Account", 10, None), ("Name", 32, None), (f"Fiscal year {fiscal_year(end)} to date (Rs.)", 30, MONEY)],
          [["Income", r["account"], r["name"], num(r["amount"])] for r in pl["income"]] + [["Expenses", r["account"], r["name"], num(r["amount"])] for r in pl["expenses"]],
          totals=["Net profit", None, None, num(pl["net_profit"])])

    sheet_data = statements["balance_sheet"]
    sheet(wb, "Balance sheet",
          [("Group", 14, None), ("Account", 10, None), ("Name", 32, None), (f"As of {end.isoformat()} (Rs.)", 22, MONEY)],
          [[group.title(), r["account"], r["name"], num(r["amount"])] for group in ["assets", "liabilities", "equity"] for r in sheet_data[group]] + [["Equity", None, "Accumulated earnings", num(sheet_data["retained_earnings"])]],
          totals=["Total assets", None, None, num(sheet_data["total_assets"])])

    for title, kind in [("Receivables", "sale"), ("Payables", "purchase_bill")]:
        rows = reports.aging(db, tenant_id, kind, end, **scoped)
        sheet(wb, title,
              [("Number", 22, None), ("Customer / supplier", 30, None), ("Date (AD)", 12, DATE), ("Due date", 12, DATE), ("Days overdue", 13, "0"), ("Age", 10, None), ("Outstanding (Rs.)", 18, MONEY)],
              [[r["number"], r["contact_name"], date.fromisoformat(r["date"]), date.fromisoformat(r["due_date"]), r["days_overdue"], r["bucket"], num(r["amount"])] for r in rows],
              totals=["Total", None, None, None, None, None, sum(num(r["amount"]) for r in rows)] if rows else None)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
