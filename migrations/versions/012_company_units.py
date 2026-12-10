"""Each company keeps its own list of units and a default unit.

Existing companies start with the standard list plus every unit and pack unit their products
already use, so no product is left with a unit outside the list. Units that differ only in case or
spacing ("Kg", " kg") are folded into one spelling, the standard one where there is one, and the
products are updated to match; the list can then be saved from Settings without a duplicate.
Downgrade drops the list but does not restore the old spellings.
"""
from alembic import op
import sqlalchemy as sa

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None

# A copy, not an import from api/: this migration must keep doing the same thing when the app's list changes.
STANDARD_UNITS = ["piece", "kg", "gram", "litre", "ml", "metre", "bottle", "box", "bag", "packet", "pack",
                  "carton", "dozen", "set", "pair", "roll", "sheet", "sq ft", "sq m", "job"]

tenants = sa.table("tenants", sa.column("id"), sa.column("units", sa.JSON), sa.column("default_unit"))
products = sa.table("products", sa.column("id"), sa.column("tenant_id"), sa.column("unit"), sa.column("pack_unit"))


def _tidy(value):
    return " ".join((value or "").split())


def backfill(connection):
    rows = list(connection.execute(sa.select(products.c.id, products.c.tenant_id, products.c.unit, products.c.pack_unit)))
    for (tenant_id,) in connection.execute(sa.select(tenants.c.id).where(tenants.c.units.is_(None))):
        spelling = {u.lower(): u for u in STANDARD_UNITS}
        listed = list(STANDARD_UNITS)
        mine = [r for r in rows if r.tenant_id == tenant_id]
        for value in sorted({_tidy(v) for r in mine for v in (r.unit, r.pack_unit)} - {""}):
            if value.lower() not in spelling:
                spelling[value.lower()] = value
                listed.append(value)
        for r in mine:
            unit, pack_unit = spelling.get(_tidy(r.unit).lower(), "piece"), spelling.get(_tidy(r.pack_unit).lower(), "pack")
            if (unit, pack_unit) != (r.unit, r.pack_unit):
                connection.execute(products.update().where(products.c.id == r.id).values(unit=unit, pack_unit=pack_unit))
        connection.execute(tenants.update().where(tenants.c.id == tenant_id).values(units=listed, default_unit="piece"))


def upgrade():
    connection = op.get_bind()
    columns = {c["name"] for c in sa.inspect(connection).get_columns("tenants")}
    if "units" not in columns:
        op.add_column("tenants", sa.Column("units", sa.JSON(), nullable=True))
    if "default_unit" not in columns:
        op.add_column("tenants", sa.Column("default_unit", sa.String(30), nullable=False, server_default="piece"))
    backfill(connection)
    with op.batch_alter_table("tenants") as batch:
        batch.alter_column("units", existing_type=sa.JSON(), nullable=False)


def downgrade():
    op.drop_column("tenants", "default_unit")
    op.drop_column("tenants", "units")
