"""QA audit, round 4 (10 Dec 2026): the six round 3 fixes and the code around them.

Every test builds its own throwaway company (SQLite file, or a fresh PostgreSQL database when
HISAAB_TEST_DATABASE_URL is set). Tests marked xfail(strict=True) reproduce a bug listed in
QA_REPORT.md; they start failing the run once the bug is fixed, as a cue to remove the marker.
"""
import os
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.test_qa_audit import make, second_company

PG = pytest.mark.skipif(not os.getenv("HISAAB_TEST_DATABASE_URL"), reason="PostgreSQL-only concurrency test")


def products(client):
    return client.get("/api/v1/products").json()


def preview(client, csv):
    r = client.post("/api/v1/imports/preview", json={"kind": "products", "csv": csv})
    assert r.status_code in (200, 201), r.text
    return r.json()


def commit(client, batch, key):
    return client.post(f"/api/v1/imports/{batch['id']}/commit", headers={"Idempotency-Key": key})


def set_units(client, units, default="piece"):
    r = client.put("/api/v1/company/units", json={"units": units, "default_unit": default})
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- import commit re-checks (BUG-014, BUG-018)

def test_refused_commit_saves_nothing_and_can_be_retried_after_putting_the_unit_back(client):
    set_units(client, ["piece", "kg", "quintal", "sq ft", "sq m"])
    batch = preview(client, "name,unit\nCement,piece\nSand,quintal\n")
    assert batch["valid"], batch
    set_units(client, ["piece", "kg", "sq ft", "sq m"])
    r = commit(client, batch, "round4-retry-key")
    assert r.status_code == 422 and r.json()["detail"].startswith("Row 3:"), r.text
    assert products(client) == []  # row 2 was fine, but nothing is half-imported
    set_units(client, ["piece", "kg", "quintal", "sq ft", "sq m"])
    again = commit(client, batch, "round4-retry-key")
    assert again.status_code == 200, again.text
    assert sorted(p["name"] for p in products(client)) == ["Cement", "Sand"]


def test_pack_unit_removed_after_preview_is_caught_too(client):
    set_units(client, ["piece", "carton", "sq ft", "sq m"])
    batch = preview(client, "name,unit,pack_unit,pack_size\nTile,piece,carton,10\n")
    set_units(client, ["piece", "sq ft", "sq m"])
    r = commit(client, batch, "round4-pack-unit")
    assert r.status_code == 422 and "carton" in r.json()["detail"], r.text
    assert products(client) == []


def test_typed_sku_taken_after_preview_names_the_row(client):
    batch = preview(client, "name,sku\nRice,RICE-25\nDal,DAL-1\n")
    make(client, "products", {"name": "Other dal", "sku": "DAL-1"})
    r = commit(client, batch, "round4-typed-sku")
    assert r.status_code == 409 and "Row 3" in r.json()["detail"] and "DAL-1" in r.json()["detail"], r.text
    assert [p["name"] for p in products(client)] == ["Other dal"]


def test_contacts_and_opening_imports_are_untouched_by_the_product_checks(client):
    r = client.post("/api/v1/imports/preview", json={"kind": "contacts", "csv": "name,kind\nRam Traders,customer\n"})
    assert r.status_code in (200, 201) and r.json()["valid"], r.text
    assert commit(client, r.json(), "round4-contacts").status_code == 200


# ---------------------------------------------------------------- category spelling (BUG-015, BUG-016)

def test_spellings_in_one_file_follow_an_existing_category_first(client):
    make(client, "products", {"name": "Grey tile", "category": "TILES"})
    batch = preview(client, "name,category\nWhite tile,Tiles\nBlack tile,tiles\n")
    assert {row["category"] for row in batch["rows"]} == {"TILES"}, batch["rows"]


def test_spacing_variants_in_one_file_become_one_category(client):
    batch = preview(client, "name,category\nFloor tile A,Floor tiles\nFloor tile B,floor  TILES\n")
    assert [row["category"] for row in batch["rows"]] == ["Floor tiles", "Floor tiles"], batch["rows"]
    assert [row["sku"] for row in batch["rows"]] == ["FLO-0001", "FLO-0002"], batch["rows"]


def test_editing_one_of_two_products_to_new_capitals_reports_what_was_saved(client):
    a = make(client, "products", {"name": "Grey tile", "category": "tiles"})
    make(client, "products", {"name": "White tile", "category": "tiles"})
    body = {k: v for k, v in a.items() if k != "id"}
    r = client.put(f"/api/v1/products/{a['id']}", json={**body, "category": "Tiles"})
    saved = {p["name"]: p["category"] for p in products(client)}
    # The response must describe what was stored, so the form doesn't show a change that didn't happen.
    assert r.status_code == 200 and r.json()["category"] == saved["Grey tile"], (r.json(), saved)
    print("edit one of two 'tiles' products to 'Tiles':", r.json()["category"], saved)


def test_renaming_a_product_into_another_category_spelling_still_matches(client):
    make(client, "products", {"name": "Grey tile", "category": "Tiles"})
    b = make(client, "products", {"name": "Basin", "category": "Bathroom"})
    body = {k: v for k, v in b.items() if k != "id"}
    r = client.put(f"/api/v1/products/{b['id']}", json={**body, "category": "tiles"})
    assert r.status_code == 200 and r.json()["category"] == "Tiles", r.text


# ---------------------------------------------------------------- warehouse names (BUG-017)

def test_another_company_may_use_the_same_warehouse_name(client):
    assert client.post("/api/v1/warehouses", json={"name": "Butwal warehouse", "branch": "Butwal"}).status_code == 201
    rival = second_company(client)
    r = rival.post("/api/v1/warehouses", json={"name": "butwal warehouse", "branch": "Butwal"})
    assert r.status_code == 201, r.text
    assert "Butwal warehouse" not in str(rival.get("/api/v1/warehouses").json())  # nothing of ours leaks into the message or list


def test_duplicate_of_the_first_warehouse_made_at_sign_up_is_refused(client):
    first = client.get("/api/v1/warehouses").json()[0]["name"]
    r = client.post("/api/v1/warehouses", json={"name": first.upper(), "branch": "Main branch"})
    assert r.status_code == 409, r.text


def test_names_with_odd_whitespace_are_refused_as_duplicates(client):
    assert client.post("/api/v1/warehouses", json={"name": "Pokhara warehouse"}).status_code == 201
    for name in ["Pokhara warehouse", "Pokhara\twarehouse"]:
        r = client.post("/api/v1/warehouses", json={"name": name})
        assert r.status_code == 409, (repr(name), r.status_code, r.text)


def test_viewer_cannot_probe_warehouse_names(client):
    from tests.test_team import STAFF_PASSWORD, sign_in
    from fastapi.testclient import TestClient
    assert client.post("/api/v1/users", json={"name": "View only", "email": "v@test.np", "password": STAFF_PASSWORD, "role": "Viewer"}).status_code == 201
    viewer = TestClient(client.app)
    assert sign_in(viewer, "v@test.np", STAFF_PASSWORD).status_code == 200
    first = client.get("/api/v1/warehouses").json()[0]["name"]
    assert viewer.post("/api/v1/warehouses", json={"name": first}).status_code == 403


@PG
def test_two_people_adding_the_same_warehouse_name_at_once(client):
    names = ["Butwal warehouse", "butwal warehouse", "BUTWAL WAREHOUSE"]
    with ThreadPoolExecutor(max_workers=3) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda n: client.post("/api/v1/warehouses", json={"name": n}), names))
    assert codes == [201, 409, 409], codes
    assert sum(w["name"].lower() == "butwal warehouse" for w in client.get("/api/v1/warehouses").json()) == 1


@PG
def test_import_commit_racing_a_product_save_for_the_same_generated_sku(client):
    batch = preview(client, "name,category\nWhite tile,Tiles\n")
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(commit, client, batch, "round4-race")
        b = pool.submit(client.post, "/api/v1/products", json={"name": "Grey tile", "category": "Tiles"})
        codes = sorted([a.result().status_code, b.result().status_code])
    skus = sorted(p["sku"] for p in products(client))
    assert len(skus) == len(set(skus)), skus
    assert codes in ([200, 201], [201, 409]), (codes, skus)
