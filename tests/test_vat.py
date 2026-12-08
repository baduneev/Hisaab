from decimal import Decimal as D

from tests.conftest import post_doc

THIRTEEN = D("13")


def test_split_exclusive_single_line():
    from api.vat import split_vat
    assert split_vat([D("1000")], [THIRTEEN], False) == [(D("1000.00"), D("130.00"))]


def test_split_inclusive_single_line():
    from api.vat import split_vat
    assert split_vat([D("1130")], [THIRTEEN], True) == [(D("1000.00"), D("130.00"))]


def test_split_inclusive_odd_amount_adds_up():
    from api.vat import split_vat
    [(net, tax)] = split_vat([D("999")], [THIRTEEN], True)
    assert net + tax == D("999.00")
    assert net == D("884.07") and tax == D("114.93")


def test_split_shares_bill_vat_exactly():
    from api.vat import split_vat
    rows = split_vat([D("333.33"), D("333.33"), D("333.34")], [THIRTEEN] * 3, False)
    assert sum(tax for _, tax in rows) == D("130.00")
    assert [net for net, _ in rows] == [D("333.33"), D("333.33"), D("333.34")]


def test_split_exempt_line_has_no_vat():
    from api.vat import split_vat
    assert split_vat([D("1000"), D("500")], [THIRTEEN, D("0")], False) == [(D("1000.00"), D("130.00")), (D("500.00"), D("0.00"))]


def vat_company(client, on=True):
    r = client.put("/api/v1/company", json={"name": "Test Traders", "vat_registered": on})
    assert r.status_code == 200, r.text


def stock(client, t, qty="10"):
    post_doc(client, "opening_stock", t, lines=[{"product_id": t["product"], "quantity": qty, "unit_price": "400"}])


def vat_sale(client, t, **extra):
    return post_doc(client, "sale", t, contact_id=t["customer"], prices_include_vat=True,
                    lines=[{"product_id": t["product"], "quantity": "2", "unit_price": "565", "tax_rate": "13"}], **extra)


def journal_for(client, doc_id):
    return next(j for j in client.get("/api/v1/journals").json() if j["document_id"] == doc_id)


def test_vat_sale_posts_net_and_vat(client, trading):
    vat_company(client)
    stock(client, trading)
    doc = vat_sale(client, trading)
    assert doc["total"] == "1130.00"
    assert doc["payload"]["net"] == "1000.00" and doc["payload"]["tax"] == "130.00"
    vat = [e for e in journal_for(client, doc["id"])["entries"] if e["account"] == "2200"]
    assert vat and D(vat[0]["credit"]) == D("130")


def test_vat_rejected_when_not_registered(client, trading):
    stock(client, trading)
    r = client.post("/api/v1/documents", json={"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                                               "lines": [{"product_id": trading["product"], "quantity": "1", "unit_price": "1000", "tax_rate": "13"}]})
    assert r.status_code == 422 and "VAT registered" in r.json()["detail"]


def test_vat_rate_must_be_13(client, trading):
    vat_company(client)
    r = client.post("/api/v1/documents", json={"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"],
                                               "lines": [{"product_id": trading["product"], "quantity": "1", "unit_price": "1000", "tax_rate": "5"}]})
    assert r.status_code == 422 and "13%" in r.json()["detail"]


def test_tax_invoice_still_blocked(client, trading):
    vat_company(client)
    r = client.post("/api/v1/documents", json={"kind": "sale", "date": trading["date"], "contact_id": trading["customer"], "warehouse_id": trading["warehouse"], "tax_invoice": True,
                                               "lines": [{"product_id": trading["product"], "quantity": "1", "unit_price": "1000", "tax_rate": "13"}]})
    assert r.status_code == 403


def test_vat_return_refunds_vat(client, trading):
    vat_company(client)
    stock(client, trading)
    sale = vat_sale(client, trading)
    ret = post_doc(client, "sale_return", trading, contact_id=trading["customer"], reference_id=sale["id"],
                   lines=[{"product_id": trading["product"], "quantity": "1", "unit_price": "565", "tax_rate": "13"}])
    vat = [e for e in journal_for(client, ret["id"])["entries"] if e["account"] == "2200"]
    assert vat and D(vat[0]["debit"]) == D("65")


def test_vat_bill_number_saved(client, trading):
    vat_company(client)
    stock(client, trading)
    doc = vat_sale(client, trading, vat_bill_number="1042")
    assert doc["payload"]["vat_bill_number"] == "1042"


def test_summary_vat_collected(client, trading):
    vat_company(client)
    stock(client, trading)
    vat_sale(client, trading)
    assert client.get("/api/v1/reports/summary").json()["vat_collected"] == "130.00"


def test_vat_sale_pdf_builds(client, trading):
    vat_company(client)
    stock(client, trading)
    doc = vat_sale(client, trading, vat_bill_number="1042")
    r = client.get(f"/api/v1/documents/{doc['id']}/pdf")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
