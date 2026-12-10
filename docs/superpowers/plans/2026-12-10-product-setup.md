# Product setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Company-configured units, automatic SKUs and a category dropdown for products.

**Architecture:** Units live on the tenant (`units` JSON list, `default_unit`), are edited through their own endpoint and checked whenever a product is saved or imported. SKU generation and category matching are server helpers in `api/products.py`, used by the product routes and CSV import; the web form shows the same values through `/products/next-sku` and the product list.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, pytest; React 19, TanStack Query, Playwright.

**Spec:** docs/superpowers/specs/2026-12-10-product-setup-design.md

## Global Constraints

- Default units, in order: piece, kg, gram, litre, ml, metre, bottle, box, bag, packet, pack, carton, dozen, set, pair, roll, sheet, sq ft, sq m, job. Default unit: piece.
- "sq ft" and "sq m" can never be removed from a company's list.
- SKU format: `^[A-Z0-9]{1,3}-\d{4,}$` from the category's ASCII letters and digits; fallback prefix `ITM`.
- Unit names: 1–30 characters, trimmed, unique case-insensitively; at most 60 units.
- Owner only changes units. Saving the company details form must not change units.
- Every product write (POST, PUT, import) is checked against the company's units.

## Review Focus

- Two products created at the same moment with a blank SKU must not get the same code (tenant lock before generating).
- A CSV with several blank-SKU rows in the same category gets consecutive, distinct codes.
- Editing an old product whose unit was removed from the list... cannot happen: removal is refused while in use.
- A category typed as " tiles " when "Tiles" exists is saved as "Tiles".
- Quick add during an invoice keeps working with no SKU and a unit from the list.

---

### Task 1: Units on the company

**Files:** Create `migrations/versions/012_company_units.py`, `tests/test_product_setup.py`. Modify `api/models.py` (Tenant), `api/schemas.py` (UnitsIn, ProductIn unit/pack_unit default ""), `api/main.py` (user_info, PUT /company/units, product routes), `api/imports.py`.

**Interfaces — Produces:** `api/products.py`: `DEFAULT_UNITS: list[str]`, `check_units(tenant, data: ProductIn) -> None` (fills blank unit with `tenant.default_unit`, blank pack_unit with "pack" if listed else default; raises `HTTPException(422)` naming the unit). `PUT /api/v1/company/units` body `{"units": [...], "default_unit": "..."}` returns `user_info`. `/me` → `company.units`, `company.default_unit`.

- [ ] Tests: new company `/me` lists DEFAULT_UNITS and default "piece"; owner saves units ["piece","kg","sq ft","sq m"] default "kg"; default must be in list (422); removing a unit in use → 422 mentioning it; removing "sq ft" → 422; duplicates case-insensitive → 422; non-owner → 403; PUT /company keeps units; product with unit "kgs" → 422; product without unit gets the default; import row with an unknown unit shows an error in preview.
- [ ] Run, watch fail. Implement. Migration 012 adds `units` (JSON) and `default_unit` (String 30) and backfills each tenant with DEFAULT_UNITS plus its products' distinct unit and pack_unit values; downgrade drops both.
- [ ] Update existing tests that used units outside the default list ("pcs" → "piece", "pad" → "sheet").
- [ ] Full pytest green; commit.

### Task 2: Automatic SKU

**Interfaces — Produces:** `api/products.py`: `next_sku(db, tenant_id, category, taken=frozenset()) -> str`. `GET /api/v1/products/next-sku?category=Tiles` → `{"sku": "TIL-0001"}`. `ProductIn.sku` default "" (max 60).

- [ ] Tests: blank SKU on POST gives `TIL-0001`, then `TIL-0002`; existing `TIL-0009` makes the next `TIL-0010`; category "मसला" gives `ITM-0001`; next-sku endpoint matches what POST then assigns; CSV with two blank-SKU Tiles rows gives TIL-0001 and TIL-0002; a typed SKU is kept; duplicate typed SKU still 409 on PUT.
- [ ] Implement with a tenant lock in POST and import preview before generating. Commit.

### Task 3: Category matching

**Interfaces — Produces:** `api/products.py`: `match_category(db, tenant_id, category) -> str`.

- [ ] Tests: "Tiles" exists; POST " tiles " → saved "Tiles"; PUT with "TILES" → "Tiles"; a new category is kept as typed (trimmed); CSV row "tiles" → "Tiles".
- [ ] Implement in POST, PUT and import preview. Commit.

### Task 4: Web

**Files:** `web/settings.tsx` (Units section in Company tab), `web/inventory.tsx` (ProductForm), `web/quickadd.tsx`, `web/api.ts` types, `web/generated/api.ts` (`npm run api:types`), `e2e/workflows.spec.ts`.

- [ ] Settings: list of units as removable chips, an add box, a default-unit select, one Save units button; errors and success shown inline.
- [ ] ProductForm: Category select of existing categories (+ "New category…" revealing a required text field); SKU pre-filled from `/products/next-sku` for the chosen category until the user edits it (edit form keeps the product's SKU); Base unit and Pack unit selects from `me.company.units` (a product's current unit is always shown even if not listed).
- [ ] Quick add: Unit select from the list; no client-made SKU.
- [ ] Update e2e product steps; add one e2e: add a unit in Settings, then pick it, a new category and the suggested SKU when adding a product.
- [ ] `npm run build`, Playwright e2e, screenshots at 360/768/1440 of the product form and the Units section. Commit.
