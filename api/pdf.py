from io import BytesIO
from pathlib import Path
import re
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from .calendar import calendar_info
from .accounting import money


def invoice_pdf(tenant, doc, contact, balance=None):
    buffer = BytesIO()
    font = "Helvetica"
    latin_path = Path(__file__).parent / "assets" / "NotoSans.ttf"
    if latin_path.exists():
        if "HisaabLatin" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("HisaabLatin", str(latin_path), shapable=False))
        font = "HisaabLatin"
    font_path = Path(__file__).parent / "assets" / "NotoSansDevanagari.ttf"
    if font_path.exists():
        if "Hisaab" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("Hisaab", str(font_path), shapable=True))
    styles = getSampleStyleSheet()
    for style in styles.byName.values():
        style.fontName, style.fontSize, style.leading = font, 10, 16
    styles.add(ParagraphStyle("Company", fontName=font, fontSize=22, leading=30, textColor=colors.HexColor("#242e2b")))
    styles.add(ParagraphStyle("SmallMuted", fontName=font, fontSize=9, leading=14, textColor=colors.HexColor("#5d6662")))
    styles.add(ParagraphStyle("Amount", fontName=font, fontSize=14, leading=22, alignment=TA_RIGHT))
    def p(value, style="Normal"):
        value = escape(str(value)).replace("\n", "<br/>")
        # The Devanagari face does not contain Latin letters. Keep Latin in the
        # base font and shape each Nepali word with the embedded script face.
        if font_path.exists():
            value = re.sub(r"([\u0900-\u097f\u200c\u200d]+)", lambda match: '<font name="Hisaab">' + match.group(0) + '</font>', value)
        return Paragraph(value, styles[style])
    info = calendar_info(str(doc.date))
    def amt(value):
        """Money as people write it on paper: 12,500.00."""
        return f"{money(value):,.2f}"
    ink, muted, rule, band = colors.HexColor("#1d2b25"), colors.HexColor("#5d6662"), colors.HexColor("#d5dbd7"), colors.HexColor("#eef2ee")
    styles.add(ParagraphStyle("Right", parent=styles["Normal"], alignment=TA_RIGHT))
    styles.add(ParagraphStyle("RightMuted", parent=styles["SmallMuted"], alignment=TA_RIGHT))
    styles.add(ParagraphStyle("Title2", fontName=font, fontSize=18, leading=24, alignment=TA_RIGHT, textColor=ink))
    styles.add(ParagraphStyle("Label", fontName=font, fontSize=8, leading=11, textColor=muted))
    titles = {"sale": "Tax invoice" if doc.payload.get("tax_invoice") else "Invoice", "quotation": "Quotation", "receipt": "Payment receipt",
              "sale_return": "Credit note", "purchase_order": "Purchase order", "goods_receipt": "Goods received note", "purchase_bill": "Purchase bill",
              "payment": "Payment voucher", "purchase_return": "Debit note", "expense": "Expense voucher"}
    title = titles.get(doc.kind, doc.kind.replace("_", " ").title())
    seller = [p(tenant.name, "Company"), p(tenant.address or "Nepal", "SmallMuted")]
    contact_line = "   ".join(x for x in [getattr(tenant, "phone", ""), getattr(tenant, "email", "")] if x)
    if contact_line:
        seller.append(p(contact_line, "SmallMuted"))
    if tenant.pan:
        seller.append(p(f"PAN {tenant.pan}", "SmallMuted"))
    meta = [p(title, "Title2"), p(doc.number or "Draft", "Right"), p(f"Date {info['ad']} (BS {info['bs']})", "RightMuted")]
    if doc.due_date and doc.due_date != doc.date and doc.kind in {"sale", "purchase_bill"}:
        meta.append(p(f"Payment due {doc.due_date.isoformat()}", "RightMuted"))
    if getattr(doc, "delivery_date", None):
        meta.append(p(f"Delivery {doc.delivery_date.isoformat()}", "RightMuted"))
    head = Table([[seller, meta]], colWidths=[300, 211])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story = [head, Spacer(1, 14)]
    rule_table = Table([[""]], colWidths=[511], rowHeights=[1]); rule_table.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, -1), 1.2, ink)]))
    story += [rule_table, Spacer(1, 12)]
    if contact:
        who = "Bill to" if doc.kind in {"sale", "quotation", "receipt", "sale_return"} else "Supplier"
        block = [p(who, "Label"), p(contact.name, "Heading3")]
        for extra in [contact.address, "   ".join(x for x in [contact.phone, contact.email] if x), f"PAN {contact.pan}" if contact.pan else ""]:
            if extra:
                block.append(p(extra, "SmallMuted"))
        story += block + [Spacer(1, 14)]
    lines = doc.payload.get("lines", [])
    priced = any("unit_price" in x for x in lines)
    if lines:
        has_discount = any(float(x.get("discount") or 0) for x in lines)
        header = ["#", "Item and details", "Qty", "Rate"] + (["Discount"] if has_discount else []) + ["Amount"]
        styles.add(ParagraphStyle("LabelRight", parent=styles["Label"], alignment=TA_RIGHT))
        rows = [[p(h, "LabelRight" if h in {"Rate", "Discount", "Amount"} else "Label") for h in header]]
        for n, line in enumerate(lines, 1):
            item = [p(line.get("name", ""))]
            if line.get("description"):
                item.append(p(line["description"], "SmallMuted"))
            row = [p(str(n), "SmallMuted"), item, p(f"{line['quantity'].rstrip('0').rstrip('.') if '.' in line['quantity'] else line['quantity']} {line.get('unit', '')}"),
                   p(amt(line.get("unit_price", 0)) if priced else "", "Right")]
            if has_discount:
                row.append(p(amt(line.get("discount", 0)), "Right"))
            row.append(p(amt(line.get("total", 0)) if priced else "", "Right"))
            rows.append(row)
        widths = [22, 229 - (60 if has_discount else 0), 70, 85] + ([60] if has_discount else []) + [105]
        table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), band), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("LINEBELOW", (0, 0), (-1, 0), 0.7, rule), ("LINEBELOW", (0, 1), (-1, -1), 0.3, rule),
                                   ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
        story += [table, Spacer(1, 10)]
    totals = []
    if doc.payload.get("tax") and float(doc.payload.get("tax") or 0):
        totals += [["Subtotal", amt(doc.payload.get("net", 0))], ["Tax", amt(doc.payload.get("tax", 0))]]
    totals.append(["Total (NPR)", amt(doc.total)])
    if balance is not None:
        paid = doc.total - balance
        totals += [["Paid", amt(paid)], ["Balance due", amt(balance)]]
    trows = [[p(k, "RightMuted" if k not in {"Total (NPR)", "Balance due"} else "Right"), p(v, "Amount" if k == "Total (NPR)" else "Right")] for k, v in totals]
    ttable = Table(trows, colWidths=[110, 120], hAlign="RIGHT")
    ttable.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), 0.7, rule), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)] + [("LINEABOVE", (0, i), (-1, i), 0.7, ink) for i, r in enumerate(totals) if r[0] == "Balance due"]))
    story += [ttable, Spacer(1, 16)]
    if doc.payload.get("notes"):
        story += [p("Notes", "Label"), p(doc.payload["notes"]), Spacer(1, 10)]
    if getattr(tenant, "invoice_note", ""):
        story += [p(tenant.invoice_note, "SmallMuted"), Spacer(1, 10)]
    if doc.kind in {"sale", "quotation", "receipt"}:
        if doc.kind == "quotation":
            story.append(p("This quotation is an estimate. Prices may change if the job specification changes.", "SmallMuted"))
        # Space to sign, then the line, then who signs.
        sign = Table([["", "", ""], [p("Received by", "Label"), "", p(f"For {tenant.name}", "Label")]], colWidths=[180, 151, 180], rowHeights=[44, None])
        sign.setStyle(TableStyle([("LINEABOVE", (0, 1), (0, 1), 0.6, muted), ("LINEABOVE", (2, 1), (2, 1), 0.6, muted), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story += [Spacer(1, 18), sign]
    if not doc.payload.get("tax_invoice") and doc.kind == "sale":
        story += [Spacer(1, 14), p("Not a VAT/tax invoice. Issued for business records.", "SmallMuted")]
    def footer(canvas, document):
        canvas.setFont(font, 8)
        canvas.setFillColor(colors.HexColor("#5d6662"))
        canvas.drawString(42, 28, f"{tenant.name} | {doc.number or 'Draft'}")
        canvas.drawRightString(A4[0] - 42, 28, f"Page {document.page}")
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=42, rightMargin=42, topMargin=38, bottomMargin=48, title=doc.number or "Draft", author=tenant.name).build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
