import uuid
from tests.conftest import post_doc


def service(client, **extra):
    r = client.post("/api/v1/products", json={"name": "Wedding card printing", "sku": "SVC-CARD", "unit": "job", "track_stock": False, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_service_sells_without_stock_at_any_price(client, trading):
    svc = service(client)
    doc = post_doc(client, "sale", trading, contact_id=trading["customer"], lines=[
        {"product_id": svc["id"], "quantity": "2", "unit_price": "7050", "description": "500 cards, 2-colour, matte"},
    ])
    assert doc["status"] == "posted"
    assert doc["payload"]["lines"][0]["description"] == "500 cards, 2-colour, matte"
    assert doc["total"] == "14100.00"
    assert all(line["cost"] == "0" or line["cost"] == "0.00" for line in doc["payload"]["lines"])


def test_service_cannot_be_received_into_stock(client, trading):
    svc = service(client)
    r = client.post("/api/v1/documents", json={"kind": "opening_stock", "date": trading["date"], "warehouse_id": trading["warehouse"], "lines": [{"product_id": svc["id"], "quantity": "5", "unit_price": "10"}]})
    assert r.status_code == 201
    posted = client.post(f"/api/v1/documents/{r.json()['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert posted.status_code == 422 and "service" in posted.json()["detail"]


def test_edit_product_and_guards(client, trading):
    body = {"name": "Rice 25kg premium", "sku": "RICE25", "unit": "bag", "sale_price": "1650", "reorder_level": "8", "category": "Grain"}
    r = client.put(f"/api/v1/products/{trading['product']}", json=body)
    assert r.status_code == 200, r.text
    got = next(p for p in client.get("/api/v1/products").json() if p["id"] == trading["product"])
    assert got["name"] == "Rice 25kg premium" and got["sale_price"] == "1650.00" and got["reorder_level"].startswith("8")
    service(client)
    assert client.put(f"/api/v1/products/{trading['product']}", json={**body, "sku": "SVC-CARD"}).status_code == 409
    post_doc(client, "opening_stock", trading, lines=[{"product_id": trading["product"], "quantity": "3", "unit_price": "1000"}])
    r = client.put(f"/api/v1/products/{trading['product']}", json={**body, "track_stock": False})
    assert r.status_code == 422 and "stock" in r.json()["detail"]
