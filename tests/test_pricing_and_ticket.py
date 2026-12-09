from io import BytesIO
from pypdf import PdfReader
from tests.conftest import post_doc


def test_product_keeps_area_and_tier_price_rules(client):
    flex = client.post("/api/v1/products", json={"name": "Flex banner", "sku": "FLX-1", "unit": "sq ft", "sale_price": "25", "track_stock": False, "pricing": {"method": "area", "area_unit": "sqft"}})
    assert flex.status_code == 201, flex.text
    cards = client.post("/api/v1/products", json={"name": "Visiting cards", "sku": "VC-T", "unit": "piece", "sale_price": "2", "track_stock": False,
                                                  "pricing": {"method": "tiers", "tiers": [{"min_quantity": "1000", "unit_price": "1.2"}, {"min_quantity": "100", "unit_price": "2"}, {"min_quantity": "500", "unit_price": "1.6"}]}})
    assert cards.status_code == 201, cards.text
    listed = {x["sku"]: x for x in client.get("/api/v1/products").json()}
    assert listed["FLX-1"]["pricing"] == {"method": "area", "area_unit": "sqft", "tiers": []}
    # Tiers come back sorted by starting quantity.
    assert [t["min_quantity"] for t in listed["VC-T"]["pricing"]["tiers"]] == ["100", "500", "1000"]
    # Editing can remove the rule.
    body = {k: v for k, v in listed["FLX-1"].items() if k != "id"} | {"pricing": None}
    assert client.put(f"/api/v1/products/{flex.json()['id']}", json=body).status_code == 200
    assert {x["sku"]: x for x in client.get("/api/v1/products").json()}["FLX-1"]["pricing"] is None


def test_tier_rule_needs_distinct_quantities(client):
    base = {"name": "Flyers", "sku": "FLY", "track_stock": False}
    assert client.post("/api/v1/products", json=base | {"pricing": {"method": "tiers", "tiers": []}}).status_code == 422
    same = [{"min_quantity": "100", "unit_price": "2"}, {"min_quantity": "100", "unit_price": "1"}]
    assert client.post("/api/v1/products", json=base | {"pricing": {"method": "tiers", "tiers": same}}).status_code == 422
    assert client.post("/api/v1/products", json=base | {"pricing": {"method": "volume"}}).status_code == 422


def test_job_ticket_has_job_details_and_no_prices(client, trading):
    client.put("/api/v1/company", json={"name": "API Printing Press", "address": "Kathmandu", "phone": "01-5550000", "invoice_note": "Bank: Example Bank 0123"})
    product = client.post("/api/v1/products", json={"name": "Flex banner", "sku": "FLX-2", "unit": "sq ft", "track_stock": False}).json()["id"]
    doc = post_doc(client, "sale", trading, contact_id=trading["customer"], notes="Customer brings logo on USB",
                   lines=[{"product_id": product, "quantity": "80", "unit_price": "25", "description": "10 x 4 ft, 2 copies, eyelets"}])
    client.put(f"/api/v1/documents/{doc['id']}/job", json={"status": "printing", "delivery_date": trading["date"]})
    r = client.get(f"/api/v1/documents/{doc['id']}/ticket?inline=true")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf" and r.headers["content-disposition"].startswith("inline")
    text = PdfReader(BytesIO(r.content)).pages[0].extract_text()
    for expected in ["Job ticket", doc["number"], "Flex banner", "10 x 4 ft, 2 copies, eyelets", "80 sq ft", "Deliver by", "Stage: Printing", "Customer brings logo on USB", "Production notes", "not a bill"]:
        assert expected in text, expected
    # Nothing about money reaches the floor.
    for hidden in ["2,000.00", "25.00", "Total", "Balance", "Bank: Example Bank"]:
        assert hidden not in text, hidden


def test_job_ticket_for_draft_uses_product_names_and_rejects_other_kinds(client, trading):
    product = client.post("/api/v1/products", json={"name": "Letterheads", "sku": "LH-1", "unit": "sheet", "track_stock": False}).json()["id"]
    draft = client.post("/api/v1/documents", json={"kind": "quotation", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                                                   "lines": [{"product_id": product, "quantity": "5", "unit_price": "300"}]}, headers={"Idempotency-Key": "ticket-draft"})
    assert draft.status_code in {200, 201}, draft.text
    text = PdfReader(BytesIO(client.get(f"/api/v1/documents/{draft.json()['id']}/ticket").content)).pages[0].extract_text()
    assert "Letterheads" in text and "5 sheet" in text and "Delivery date not set" in text
    stock = post_doc(client, "opening_stock", trading, lines=[{"product_id": trading["product"], "quantity": "1", "unit_price": "10"}])
    assert client.get(f"/api/v1/documents/{stock['id']}/ticket").status_code == 422
