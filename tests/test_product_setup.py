from api.products import DEFAULT_UNITS
from tests.test_team import STAFF_PASSWORD, add_member, second_client, sign_in


def units(client, values, default="piece"):
    return client.put("/api/v1/company/units", json={"units": values, "default_unit": default})


def product(client, **fields):
    return client.post("/api/v1/products", json={"name": "Floor tile", **fields})


def preview(client, csv):
    r = client.post("/api/v1/imports/preview", json={"kind": "products", "csv": csv})
    assert r.status_code == 200, r.text
    return r.json()


# Units

def test_new_company_starts_with_default_units(client):
    company = client.get("/api/v1/me").json()["company"]
    assert company["units"] == DEFAULT_UNITS
    assert company["default_unit"] == "piece"
    assert {"sq ft", "sq m", "kg", "piece"} <= set(DEFAULT_UNITS)


def test_owner_sets_units_and_default(client):
    r = units(client, ["piece", " kg ", "sq ft", "sq m"], default="kg")
    assert r.status_code == 200, r.text
    assert r.json()["company"]["units"] == ["piece", "kg", "sq ft", "sq m"]
    assert client.get("/api/v1/me").json()["company"]["default_unit"] == "kg"


def test_unit_list_rules(client):
    assert units(client, ["piece", "sq ft", "sq m"], default="kg").status_code == 422
    assert units(client, ["piece", "Piece", "sq ft", "sq m"]).status_code == 422
    assert units(client, ["piece", "sq m"]).status_code == 422
    assert units(client, ["piece", "", "sq ft", "sq m"]).status_code == 422


def test_unit_in_use_cannot_be_removed(client):
    assert product(client, unit="bag", pack_unit="carton").status_code == 201
    r = units(client, ["piece", "carton", "sq ft", "sq m"])
    assert r.status_code == 422
    assert "bag" in r.json()["detail"] and "1 product" in r.json()["detail"]


def test_only_owner_changes_units(client):
    add_member(client, role="Accountant")
    staff = second_client(client)
    assert sign_in(staff, "staff@test.np", STAFF_PASSWORD).status_code == 200
    assert units(staff, ["piece", "sq ft", "sq m"]).status_code == 403


def test_company_save_keeps_units(client):
    units(client, ["piece", "kg", "sq ft", "sq m"], default="kg")
    assert client.put("/api/v1/company", json={"name": "Himal Traders"}).status_code == 200
    company = client.get("/api/v1/me").json()["company"]
    assert company["units"] == ["piece", "kg", "sq ft", "sq m"] and company["default_unit"] == "kg"


def test_product_unit_must_be_listed(client):
    r = product(client, unit="kgs")
    assert r.status_code == 422 and "kgs" in r.json()["detail"]
    assert product(client, unit="kg", pack_unit="crate").status_code == 422
    made = product(client, unit="kg", pack_unit="bag")
    assert made.status_code == 201, made.text
    assert client.put(f"/api/v1/products/{made.json()['id']}", json={"name": "Floor tile", "sku": made.json()["sku"], "unit": "kgs"}).status_code == 422


def test_product_without_unit_gets_company_default(client):
    units(client, ["piece", "kg", "pack", "sq ft", "sq m"], default="kg")
    r = product(client)
    assert r.status_code == 201, r.text
    assert r.json()["unit"] == "kg" and r.json()["pack_unit"] == "pack"


def test_import_checks_units(client):
    body = preview(client, "name,sku,unit\nRice,RICE,kgs\n")
    assert body["valid"] is False
    assert "kgs" in body["errors"][0]["message"]


# Automatic SKU

def test_blank_sku_gets_next_code_for_category(client):
    first = product(client, category="Tiles")
    assert first.status_code == 201, first.text
    assert first.json()["sku"] == "TIL-0001"
    assert product(client, category="Tiles").json()["sku"] == "TIL-0002"
    assert product(client, category="Grains").json()["sku"] == "GRA-0001"


def test_next_code_follows_highest_number(client):
    assert product(client, category="Tiles", sku="TIL-0009").status_code == 201
    assert client.get("/api/v1/products/next-sku", params={"category": "Tiles"}).json() == {"sku": "TIL-0010"}
    assert product(client, category="Tiles").json()["sku"] == "TIL-0010"


def test_sku_prefix_falls_back_for_non_latin_category(client):
    assert product(client, category="मसला").json()["sku"] == "ITM-0001"
    assert product(client, category="A & B").json()["sku"] == "AB-0001"


def test_typed_sku_is_kept_and_stays_unique(client):
    assert product(client, sku="MY-CODE").json()["sku"] == "MY-CODE"
    other = product(client, category="Tiles").json()
    assert client.put(f"/api/v1/products/{other['id']}", json={"name": "Floor tile", "sku": "MY-CODE"}).status_code == 409


def test_import_fills_blank_skus(client):
    body = preview(client, "name,sku,category\nWhite tile,,Tiles\nGrey tile,,Tiles\nOwn code,TIL-0001,Tiles\n")
    assert body["valid"] is False  # the typed TIL-0001 clashes with the first generated code
    body = preview(client, "name,sku,category\nWhite tile,,Tiles\nGrey tile,,Tiles\n")
    assert body["valid"] is True, body
    assert [row["sku"] for row in body["rows"]] == ["TIL-0001", "TIL-0002"]


# Category matching

def test_category_matches_existing_spelling(client):
    assert product(client, category="Tiles").status_code == 201
    r = product(client, category="  tiles ")
    assert r.json()["category"] == "Tiles"
    r2 = client.put(f"/api/v1/products/{r.json()['id']}", json={"name": "Floor tile", "sku": r.json()["sku"], "category": "TILES"})
    assert r2.status_code == 200 and r2.json()["category"] == "Tiles"
    assert product(client, category=" Bath fittings ").json()["category"] == "Bath fittings"


def test_import_matches_category(client):
    product(client, category="Tiles")
    body = preview(client, "name,category\nGrey tile,tiles\n")
    assert body["rows"][0]["category"] == "Tiles"


# Migration 012

def test_migration_lists_units_products_already_use(client):
    import importlib
    import sqlalchemy as sa
    migration = importlib.import_module("migrations.versions.012_company_units")
    made = [product(client, unit=u, pack_unit="carton").json()["id"] for u in ("kg", "bag")]
    with client.app.state.engine.begin() as conn:
        # Back to the shape before the list: free-text units, some spelled differently.
        from alembic.runtime.migration import MigrationContext
        from alembic.operations import Operations
        with Operations.context(MigrationContext.configure(conn)) as op:
            op.drop_column("tenants", "units")
            op.add_column("tenants", sa.Column("units", sa.JSON(), nullable=True))
        conn.execute(sa.text("UPDATE products SET unit='Kg ' WHERE id=:id"), {"id": made[0]})
        conn.execute(sa.text("UPDATE products SET unit='tin', pack_unit='Crate' WHERE id=:id"), {"id": made[1]})
        migration.backfill(conn)
    company = client.get("/api/v1/me").json()["company"]
    assert company["units"] == migration.STANDARD_UNITS + ["Crate", "tin"]
    assert company["units"][:len(DEFAULT_UNITS)] == DEFAULT_UNITS
    listed = {p["id"]: p for p in client.get("/api/v1/products").json()}
    assert (listed[made[0]]["unit"], listed[made[1]]["unit"], listed[made[1]]["pack_unit"]) == ("kg", "tin", "Crate")
    # The list as migrated saves again unchanged.
    assert units(client, company["units"]).status_code == 200
