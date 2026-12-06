from datetime import date
from decimal import Decimal
from io import BytesIO
from pypdf import PdfReader
from api.models import Tenant, Contact, Document
from api.pdf import invoice_pdf


def test_bilingual_pdf_retains_latin_labels_and_invoice_number():
    tenant=Tenant(name="हिमालय ट्रेडिङ",address="काठमाडौं",pan="123456789")
    contact=Contact(name="पोखरा पसल",address="पोखरा",pan="987654321")
    doc=Document(kind="sale",date=date(2026,11,23),number="INV-2083/84-00001",total=Decimal("1000"),payload={"lines":[{"name":"चामल Rice", "quantity":"1", "unit":"बोरा", "unit_price":"1000", "net":"1000", "total":"1000"}]})
    content=PdfReader(BytesIO(invoice_pdf(tenant,doc,contact))).pages[0].extract_text()
    assert "Invoice" in content
    assert "INV-2083/84-00001" in content
    assert "Item" in content
    assert "NPR" in content
    assert "Not a VAT/tax invoice" in content


def test_invoice_pdf_shows_job_details_balance_and_company_note():
    tenant=Tenant(name="API Printing Press",address="Kathmandu",pan="123456789",phone="01-5550000",email="print@example.com",invoice_note="Bank: Example Bank 0123")
    contact=Contact(name="Sita Stores",address="Lalitpur",phone="9800000000",email="",pan="")
    doc=Document(kind="sale",date=date(2026,11,23),number="INV-1",total=Decimal("2900"),delivery_date=date(2026,11,25),payload={"lines":[{"name":"Visiting cards","description":"1000 pcs, matte","quantity":"2","unit":"job","unit_price":"1500","discount":"100","net":"2900","total":"2900"}]})
    content=PdfReader(BytesIO(invoice_pdf(tenant,doc,contact,Decimal("900")))).pages[0].extract_text()
    for text in ["1000 pcs, matte","Balance due","900.00","Paid","2,000.00","01-5550000","9800000000","Bank: Example Bank 0123","Delivery 2026-11-25","Received by"]:
        assert text in content, text
