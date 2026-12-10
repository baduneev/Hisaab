# Hisaab QA audit report (round 4)

**Date:** 10 December 2026
**Code audited:** `main` at `6231b5c` (merge of PR #18). Its tree is identical to `9162573`, the last commit of `product-setup`.
**Scope:** what changed since round 3: the fixes for BUG-013 to BUG-018 (`api/imports.py`, `api/main.py`, `api/products.py`, `web/quickadd.tsx`, `web/transactions.tsx`) and the code around them. The core accounting (P0) was tested in depth in rounds 1–3. Those tests still run in the full suite, and this round reran them all. Earlier reports are in git history: rounds 1–2 at `6a8e907`, round 3 at `9162573`.
**Environment:** local only. Tests used throwaway SQLite files and freshly created PostgreSQL databases on the local Docker server (`127.0.0.1:55438`). Browser tests ran against the local dev servers (API 8008, web 5188) and the demo company. No production database, keys or customer data were used.
**App source changed during audit:** none. Only test files were added (section 6).

## 1. Executive summary

**Verdict: the six round 3 fixes hold.** I tried to break each one:
- with retries;
- with the unit being removed from the pack unit as well as the base unit;
- with typed and generated SKUs;
- with spacing and capital variants;
- across two companies;
- with odd whitespace in names;
- with two people doing the same thing at once on PostgreSQL.

None broke. Nothing is half-imported when an import is refused, and a refused import can be committed later with the same key once the problem is fixed. An accessibility scan of the new screens found no WCAG A or AA violations at 1440 or 360 px.

One new Low bug: the BUG-013 fix covered a slow product list but not a failed one (BUG-019). **It has since been fixed on branch `picker-load-failure`** (section 4).

| Severity | Count | Bugs |
|---|---|---|
| Critical | 0 | |
| High | 0 | |
| Medium | 0 | |
| Low | 1 | BUG-019: when loading the product list fails, the invoice picker offers only "Create", so Enter starts a duplicate product |

**Baseline before this round** (full suites on the identical tree, run one at a time shortly before the merge): SQLite 328 passed, 10 skipped; PostgreSQL 337 passed, 1 skipped; browser 64 passed, 1 skipped; production build clean. The app booted with both servers answering (API `/api/v1/health` 200, web 200).

## 2. Feature inventory

| Feature | Entry points | Key files | Coverage before | Tier | Status this round |
|---|---|---|---|---|---|
| Sign-in, sessions, roles, password reset | `/auth/*`, `/users` | `main.py`, `auth.py` | good | P0 | **Pass** (suite rerun; not changed) |
| Documents: sales, purchases, receipts, payments, returns, journals | `/documents/*`, `/new/:kind` | `accounting.py`, `transactions.tsx` | good | P0 | **Pass** (suite rerun) |
| Ledger, reports, VAT, locked periods | `/reports/*`, `/periods` | `accounting.py`, `reports.py` | good | P0 | **Pass** (suite rerun, invariant tests included) |
| Warehouse books and staff scope | `/warehouses`, `?warehouse=` | `scope.py`, `main.py` | good | P0 | **Pass** |
| Tenant isolation | every endpoint | `scope.py`, `owned()` | good | P0 | **Pass**, plus new warehouse-name check across companies |
| Warehouse names (BUG-017 fix) | `POST /warehouses` | `main.py:556` | good (round 3) | P1 | **Pass**: capitals, spacing, NBSP and tab variants refused; other companies unaffected; Viewer 403; 3 at once on PostgreSQL gives 201/409/409 |
| Product import commit (BUG-014/018 fix) | `/imports/{id}/commit` | `imports.py:90` | good | P1 | **Pass**: base and pack units, typed and generated SKUs; nothing saved on refusal; retry with the same key works; racing a product save on PostgreSQL never duplicates a SKU |
| Category spelling (BUG-015/016 fix) | product form, imports | `products.py`, `imports.py:55` | good | P1 | **Pass**, with one observation (section 5) |
| Product picker on invoice lines (BUG-013 fix) | `/new/sale` etc. | `quickadd.tsx:151`, `transactions.tsx` | good | P1 | **Partial**: BUG-019, now fixed |
| Company units, generated SKUs | Settings → Units, `/products/next-sku` | `products.py`, `settings.tsx` | good | P1 | **Pass**; accessibility scan clean |
| Contacts import | `/imports/*` | `imports.py` | good | P1 | **Pass** (unaffected by the new product checks) |
| Deploy-time migrations | `scripts/vercel-build.mjs` | | reviewed | P1 | **Not tested**: needs a production deploy, which the audit rules rule out |
| AI insights with a real provider | `/insights` | `insights.py` | partial | P2 | **Not tested**: needs real API keys |

## 3. Accounting invariants

Checked by the invariant tests from rounds 1–3 (`tests/test_qa_audit.py`, `tests/test_qa_audit_warehouses.py`), rerun on this code as part of the full suite. They seed 58 postings across two warehouses from 1 October to today.

| Invariant | Result |
|---|---|
| Every journal entry: debits = credits, to the paisa (company and per warehouse) | Pass |
| Trial balance balances | Pass |
| Balance sheet: assets = liabilities + equity (company and per warehouse) | Pass |
| P&L net income = change in equity for the period | Pass |
| Ledger balances = independent recomputation from the lines | Pass |
| Invoice totals = lines + VAT − discounts; no paisa lost in rounding | Pass |
| Money stored as decimal, never float (0.1 + 0.2, 3 × 33.33, very large amounts) | Pass |
| Reversal creates a reversing entry; history kept | Pass |
| Locked periods refuse new entries and moves | Pass |
| Reports repeatable; Oct + Nov = Oct–Nov | Pass |
| Multi-currency | Not applicable (NPR only) |
| Audit trail for financial changes | Pass |

None of this round's changes touch posting or reports, and the suite shows no change in these results.

## 4. Confirmed bugs

### BUG-019: When loading the product list fails, the invoice picker offers only "Create", so Enter starts a duplicate product
- **Status: fixed after the audit.** The picker gets a `failed` prop (`failed={products.isError && !products.data}` in `web/transactions.tsx`). When it's set, the list says “Couldn’t load your products. Check your connection and reload the page.” and offers no Create row. The test now guards this without the `test.fail` mark.
- **Severity:** Low. Nothing is saved unless the person also presses "Add product". The page also shows a "Service unavailable" alert.
- **Feature / Tier:** product picker on invoice lines, P1. It's a gap in the BUG-013 fix.
- **Steps to reproduce:**
  1. Sign in as the demo owner.
  2. Make the product list request (`GET /api/v1/products`) fail, e.g. a dropped request on a weak connection. The test returns 503 for GET only and lets saving through.
  3. Open New sale and type "Basmati" in Product 1.
  4. Wait for the data layer's retries to finish, then press Enter.
- **Expected:** no Create choice until the list has loaded. The picker should say the products couldn't be loaded, so the person retries instead of making "Basmati" again next to "Basmati rice · 25 kg bag".
- **Actual:** the only option is `Create “Basmati”`, and Enter opens the "New product" form prefilled with "Basmati".
- **Evidence:** `e2e/qa-audit-round4.spec.ts`, test R4-BUG-019, marked `test.fail()`. Without the mark it fails with `Expected: 0 / Received: 1` for the "New product" group. A probe run logged `options: ["Create “Basmati”"]` and `alerts: ["Service unavailable"]`.
- **Root cause:** `web/transactions.tsx` passes `loading={products.isPending}`. When the request fails, React Query moves to `error`, so `isPending` is false while `products.data` is still undefined. The picker gets an empty list, and `createRow` at `web/quickadd.tsx:151` is true.
- **Suggested fix:** pass "the list isn't there yet" rather than "pending": `loading={!products.data}`. Or add an `error` prop that shows "Couldn't load products. Retry" in the list, with no Create row.

## 5. Suspected issues and observations (not bugs, or not reproduced)

- **A category's spelling can't be changed while two or more products use it.** Editing one of two "tiles" products to "Tiles" returns 200 and keeps "tiles". The response does report "tiles", so the screen isn't misleading after saving, but the edit is quietly overridden and there is no way to re-spell the category. This follows the "one spelling per category" rule as built; whether to offer renaming a category for all its products is a product decision. Evidence: `test_editing_one_of_two_products_to_new_capitals_reports_what_was_saved` printed `tiles {'Grey tile': 'tiles', 'White tile': 'tiles'}`.
- **Carried over from round 3, unchanged:**
  - a stock transfer or money move can't be reversed (record the opposite move);
  - a money move can take a warehouse's cash below zero;
  - `e2e/workflows.spec.ts:282` adds "quintal" to the demo company each time it runs;
  - the deploy-time migration script was reviewed, not run.
- **The browser suite is sensitive to machine load.** In round 3's fix pass, two browser tests (`roles.spec.ts:6` Viewer, `workflows.spec.ts:66`) timed out while both Python suites were running at the same time. They passed when run alone. Not reproduced this round, where the suites ran one at a time.

## 6. Coverage gaps and new tests

New files:
- **`tests/test_qa_audit_round4.py`, 14 tests:**
  - an import refused at commit saves nothing and can be retried with the same key;
  - a removed pack unit is caught;
  - a typed SKU taken after the preview names the row;
  - contacts imports are unaffected;
  - an existing category's spelling wins over a file's spellings;
  - spacing variants in one file merge, with consecutive SKUs;
  - editing one of two products in the same category;
  - renaming into an existing category's spelling;
  - another company may reuse a warehouse name;
  - a duplicate of the sign-up warehouse is refused;
  - NBSP and tab variants are refused;
  - a Viewer gets 403;
  - PostgreSQL only: three people adding the same warehouse name at once;
  - PostgreSQL only: an import commit racing a product save for the same generated SKU (5 of 5 runs passed).
- **`e2e/qa-audit-round4.spec.ts`:**
  - BUG-019 (was marked `test.fail` until the fix; now a normal test);
  - a probe of the picker during a warehouse switch (passes);
  - an axe accessibility scan of Settings → Company and the product form at 1440 and 360 px. This needs `AXE_PATH` pointing at `axe.min.js`, which isn't a project dependency, so it skips in a normal run. With it set: 0 WCAG A or AA violations on all six scans.

Gaps still open: deploy-time migrations on Vercel, AI insights with a real provider, and a load test of reports with 10,000+ transactions (not attempted this round; rounds 1–2 ran reports on the seeded dataset only).

### Test runs

| Suite | Baseline (before this round) | Final (with the new tests and the BUG-019 fix) |
|---|---|---|
| pytest, SQLite | 328 passed, 10 skipped | 340 passed, 12 skipped (2 PostgreSQL-only) |
| pytest, PostgreSQL (throwaway database) | 337 passed, 1 skipped | 351 passed, 1 skipped |
| Playwright, full run | 64 passed, 1 skipped | 66 passed, 3 skipped (the 2 axe scans without `AXE_PATH`, plus the existing skip). Production build clean |

## 7. Top 5 recommended fixes, in order

1. **BUG-019:** don't offer "Create" in the product picker unless the list has actually loaded, and say so when it failed. *Done after the audit.*
2. **Decide on renaming categories:** either a "Rename category" action that updates every product, or a message when an edit is overridden by the existing spelling.
3. **Make the browser tests less load-sensitive:** raise the Insights answer timeout in `workflows.spec.ts:66` above 5 seconds, and stop `workflows.spec.ts:282` leaving "quintal" in the demo company.
4. **Reversing transfers and money moves:** decide whether a reverse action is needed, or keep "record the opposite move" and say so on the screen.
5. **Negative cash after a money move:** decide whether moving more cash than a warehouse holds should be refused, as moving more stock than it holds already is.
