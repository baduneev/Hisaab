def test_walk_in_customer_is_created_once(client):
    first = client.post("/api/v1/contacts/walk-in")
    second = client.post("/api/v1/contacts/walk-in")
    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["name"] == "Walk-in customer" and first.json()["kind"] == "customer"
    names = [c["name"] for c in client.get("/api/v1/contacts").json()]
    assert names.count("Walk-in customer") == 1


def test_customer_with_only_a_name(client):
    r = client.post("/api/v1/contacts", json={"name": "Ram Bahadur", "kind": "customer"})
    assert r.status_code == 201, r.text
