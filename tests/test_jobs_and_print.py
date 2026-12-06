import uuid
from tests.conftest import post_doc


def svc(client):
    r = client.post("/api/v1/products", json={"name": "Visiting cards", "sku": "VC-1", "unit": "job", "track_stock": False})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_job_moves_through_stages_without_touching_books(client, trading):
    doc = post_doc(client, "sale", trading, contact_id=trading["customer"], lines=[{"product_id": svc(client), "quantity": "1", "unit_price": "2500", "description": "1000 pcs, matte"}])
    assert doc["job_status"] is None
    r = client.put(f"/api/v1/documents/{doc['id']}/job", json={"status": "received", "delivery_date": trading["date"]})
    assert r.status_code == 200, r.text
    assert r.json()["job_status"] == "received" and r.json()["delivery_date"] == trading["date"]
    for stage in ["designing", "printing", "ready", "delivered"]:
        assert client.put(f"/api/v1/documents/{doc['id']}/job", json={"status": stage, "delivery_date": trading["date"]}).json()["job_status"] == stage
    again = client.get(f"/api/v1/documents/{doc['id']}").json()
    assert again["total"] == doc["total"] and again["version"] == doc["version"] and again["status"] == "posted"
    listed = client.get("/api/v1/documents?kind=sale").json()
    assert any(d["id"] == doc["id"] and d["job_status"] == "delivered" for d in listed)
    # Clearing the status also clears the date.
    cleared = client.put(f"/api/v1/documents/{doc['id']}/job", json={"status": None, "delivery_date": trading["date"]}).json()
    assert cleared["job_status"] is None and cleared["delivery_date"] is None


def test_job_rejects_bad_status_and_non_sales(client, trading):
    sale = post_doc(client, "sale", trading, contact_id=trading["customer"], lines=[{"product_id": svc(client), "quantity": "1", "unit_price": "100"}])
    assert client.put(f"/api/v1/documents/{sale['id']}/job", json={"status": "flying"}).status_code == 422
    stock = post_doc(client, "opening_stock", trading, lines=[{"product_id": trading["product"], "quantity": "1", "unit_price": "10"}])
    assert client.put(f"/api/v1/documents/{stock['id']}/job", json={"status": "received"}).status_code == 422


def test_a4_invoice_pdf_prints_inline_with_details_and_balance(client, trading):
    r = client.put("/api/v1/company", json={"name": "API Printing Press", "address": "Kathmandu", "phone": "01-5550000", "email": "print@example.com", "invoice_note": "Bank: Example Bank 0123"})
    assert r.status_code == 200, r.text
    me = client.get("/api/v1/me").json()["company"]
    assert me["phone"] == "01-5550000" and me["invoice_note"].startswith("Bank")
    doc = post_doc(client, "sale", trading, contact_id=trading["customer"], lines=[{"product_id": svc(client), "quantity": "2", "unit_price": "1500", "discount": "100", "description": "Glossy, both sides"}])
    inline = client.get(f"/api/v1/documents/{doc['id']}/pdf?inline=true")
    assert inline.status_code == 200 and inline.headers["content-type"] == "application/pdf"
    assert inline.headers["content-disposition"].startswith("inline")
    assert inline.content[:4] == b"%PDF" and len(inline.content) > 2000
    download = client.get(f"/api/v1/documents/{doc['id']}/pdf")
    assert download.headers["content-disposition"].startswith("attachment")


def test_stock_count_correction_and_opening_stock(client, trading):
    post_doc(client, "opening_stock", trading, lines=[{"product_id": trading["product"], "quantity": "10", "unit_price": "100"}])
    post_doc(client, "stock_adjustment", trading, adjustment="decrease", lines=[{"product_id": trading["product"], "quantity": "3", "unit_price": "0"}])
    rows = [x for x in client.get("/api/v1/stock").json() if x["product_id"] == trading["product"] and x["warehouse_id"] == trading["warehouse"]]
    assert sum(float(x["quantity"]) for x in rows) == 7
