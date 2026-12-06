import uuid
from tests.conftest import post_doc


def svc(client):
    r = client.post("/api/v1/products", json={"name": "Wedding cards", "sku": "WC-" + uuid.uuid4().hex[:5], "unit": "job", "track_stock": False})
    return r.json()["id"]


def quote(client, t, product, price="10000"):
    return post_doc(client, "quotation", t, contact_id=t["customer"], lines=[{"product_id": product, "quantity": "1", "unit_price": price, "description": "300 cards, gold foil"}])


def receipt(client, t, amount, reference=None, **extra):
    return post_doc(client, "receipt", t, contact_id=t["customer"], amount=amount, reference_id=reference, **extra)


def invoice_from(client, t, q):
    lines = [{"product_id": x["product_id"], "quantity": x["quantity"], "unit_price": x["unit_price"], "description": x.get("description", "")} for x in q["payload"]["lines"]]
    return post_doc(client, "sale", t, contact_id=t["customer"], reference_id=q["id"], lines=lines)


def test_advance_before_conversion_is_applied_when_invoice_posts(client, trading):
    q = quote(client, trading, svc(client))
    receipt(client, trading, "4000", q["id"])
    shown = client.get(f"/api/v1/documents/{q['id']}").json()
    assert shown["advance_paid"] == "4000.00" and shown["converted_to"] is None
    inv = invoice_from(client, trading, q)
    assert inv["total"] == "10000.00" and inv["outstanding"] == "6000.00"
    assert inv["payload"]["lines"][0]["description"] == "300 cards, gold foil"
    shown = client.get(f"/api/v1/documents/{q['id']}").json()
    assert shown["converted_to"]["id"] == inv["id"]


def test_advance_after_conversion_settles_invoice_and_never_overpays(client, trading):
    q = quote(client, trading, svc(client), "5000")
    inv = invoice_from(client, trading, q)
    receipt(client, trading, "3000", q["id"])
    assert client.get(f"/api/v1/documents/{inv['id']}").json()["outstanding"] == "2000.00"
    # More than the balance: only the balance is applied; the rest stays as customer credit.
    extra = receipt(client, trading, "2500", q["id"])
    assert client.get(f"/api/v1/documents/{inv['id']}").json()["outstanding"] == "0.00"
    assert extra["status"] == "posted"


def test_several_advances_apply_oldest_first(client, trading):
    q = quote(client, trading, svc(client), "9000")
    receipt(client, trading, "2000", q["id"]); receipt(client, trading, "3000", q["id"])
    inv = invoice_from(client, trading, q)
    assert inv["outstanding"] == "4000.00"


def test_quotation_converts_only_once_and_only_for_its_customer(client, trading):
    q = quote(client, trading, svc(client))
    invoice_from(client, trading, q)
    lines = [{"product_id": q["payload"]["lines"][0]["product_id"], "quantity": "1", "unit_price": "1"}]
    r = client.post("/api/v1/documents", json={"kind": "sale", "date": trading["date"], "warehouse_id": trading["warehouse"], "contact_id": trading["customer"], "reference_id": q["id"], "lines": lines})
    posted = client.post(f"/api/v1/documents/{r.json()['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert posted.status_code == 409 and "already been converted" in posted.json()["detail"]


def test_payment_against_invoice_without_split_is_applied(client, trading):
    inv = post_doc(client, "sale", trading, contact_id=trading["customer"], lines=[{"product_id": svc(client), "quantity": "1", "unit_price": "1500"}])
    receipt(client, trading, "500", inv["id"])
    assert client.get(f"/api/v1/documents/{inv['id']}").json()["outstanding"] == "1000.00"
    # An explicit split is respected and not applied twice.
    receipt(client, trading, "400", inv["id"], allocations=[{"document_id": inv["id"], "amount": "400"}])
    assert client.get(f"/api/v1/documents/{inv['id']}").json()["outstanding"] == "600.00"


def test_receipt_cannot_link_to_another_customers_quotation(client, trading):
    q = quote(client, trading, svc(client))
    other = client.post("/api/v1/contacts", json={"name": "Other buyer", "kind": "customer"}).json()
    r = client.post("/api/v1/documents", json={"kind": "receipt", "date": trading["date"], "contact_id": other["id"], "amount": "100", "reference_id": q["id"]})
    posted = client.post(f"/api/v1/documents/{r.json()['id']}/post", headers={"Idempotency-Key": str(uuid.uuid4())})
    assert posted.status_code == 422
