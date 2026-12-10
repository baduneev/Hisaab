"""Company rules for products: the units a company sells in, automatic SKUs and one spelling per category."""
import re
from fastapi import HTTPException
from sqlalchemy import func, select
from . import models as m

DEFAULT_UNITS = m.DEFAULT_UNITS
# Pricing by size sets these units, so every company keeps them.
AREA_UNITS = ("sq ft", "sq m")
MAX_UNITS = 60


def clean_units(values, default):
    """The list as saved: trimmed, in the given order. Raises 422 for a list the product form could not use."""
    result, seen = [], set()
    for value in values:
        unit = " ".join(str(value).split())
        if not 1 <= len(unit) <= 30:
            raise HTTPException(422, "Each unit needs 1 to 30 characters")
        if unit.lower() in seen:
            raise HTTPException(422, f"“{unit}” is in the list twice")
        seen.add(unit.lower())
        result.append(unit)
    if len(result) > MAX_UNITS:
        raise HTTPException(422, f"Keep the list to {MAX_UNITS} units or fewer")
    missing = [u for u in AREA_UNITS if u not in result]
    if missing:
        raise HTTPException(422, f"Keep {' and '.join(missing)}: pricing by size uses them")
    if default not in result:
        raise HTTPException(422, "Choose a default unit from the list")
    return result


def units_in_use(db, tenant_id):
    """Each unit or pack unit products use, with how many products use it."""
    counts = {}
    for unit, pack_unit in db.execute(select(m.Product.unit, m.Product.pack_unit).where(m.Product.tenant_id == tenant_id)):
        for value in {unit, pack_unit}:
            counts[value] = counts.get(value, 0) + 1
    return counts


def check_removals(db, tenant_id, kept):
    used = {u: n for u, n in units_in_use(db, tenant_id).items() if u not in kept}
    if used:
        names = ", ".join(f"{u} ({n} product{'s' if n != 1 else ''})" for u, n in sorted(used.items()))
        raise HTTPException(422, f"Still used, so it can't be removed: {names}. Change those products first.")


def apply_units(tenant, data):
    """Fill a blank unit with the company default and refuse units outside the company's list."""
    allowed = tenant.units or DEFAULT_UNITS
    data.unit = data.unit.strip() or tenant.default_unit or "piece"
    data.pack_unit = data.pack_unit.strip() or ("pack" if "pack" in allowed else data.unit)
    for label, value in (("Unit", data.unit), ("Pack unit", data.pack_unit)):
        if value not in allowed:
            raise HTTPException(422, f"{label} “{value}” is not one of your units. Add it in Settings > Company first.")


def sku_prefix(category):
    letters = re.sub(r"[^A-Za-z0-9]", "", category or "")
    return letters[:3].upper() or "ITM"


def next_sku(db, tenant_id, category, taken=frozenset()):
    """One more than the highest number already used with this category's prefix."""
    prefix = sku_prefix(category)
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
    used = db.scalars(select(m.Product.sku).where(m.Product.tenant_id == tenant_id, m.Product.sku.like(f"{prefix}-%")))
    numbers = [int(match.group(1)) for sku in [*used, *taken] if (match := pattern.match(sku))]
    number = max(numbers, default=0) + 1
    while True:
        sku = f"{prefix}-{number:04d}"
        if sku not in taken and not db.scalar(select(m.Product.id).where(m.Product.tenant_id == tenant_id, m.Product.sku == sku)):
            return sku
        number += 1


def match_category(db, tenant_id, category, product_id=None):
    """The existing spelling of a category typed with different case or spacing; otherwise the trimmed text.
    The product being edited doesn't count, so its own category's spelling can be corrected."""
    typed = " ".join((category or "").split()) or "General"
    query = select(m.Product.category).where(m.Product.tenant_id == tenant_id, func.lower(m.Product.category) == typed.lower())
    if product_id:
        query = query.where(m.Product.id != product_id)
    return db.scalar(query.limit(1)) or typed


def prepare(db, tenant, data, taken=frozenset(), product_id=None):
    """Everything a product needs before it is saved or previewed. Call with the tenant locked when the SKU may be generated."""
    apply_units(tenant, data)
    data.category = match_category(db, tenant.id, data.category, product_id)
    data.sku = data.sku.strip()
    if not data.sku:
        data.sku = next_sku(db, tenant.id, data.category, taken)
    return data
