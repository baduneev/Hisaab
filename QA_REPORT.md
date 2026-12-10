# Hisaab QA audit report (round 3)

**Date:** 10 December 2026
**Branch audited:** `product-setup` at `a63af84`. That is `main` (warehouse books, PR #16; Pawan's PR #15; deploy-time migrations, PR #17) plus the unpushed units, SKU and category work.
**Scope:** everything changed since the round 1–2 audit of 8 December, which found 12 bugs (all since fixed; that report is in git history at `6a8e907`). The changes are 30 files, about 1,470 lines: warehouse books, warehouse-scoped staff, moving money between warehouses, migrations on deploy, company units, generated SKUs and the category picker. The round 1–2 tests still run in the full suite and still pass.
**Environment:** local only. Tests used throwaway SQLite files and freshly created PostgreSQL databases on the local Docker server (`127.0.0.1:55438`). Browser tests ran against the local dev servers (API 8008, web 5188) and the demo company. No production database, keys or customer data were used.
**App source changed during audit:** none. Only test files were added (section 6).

## 1. Executive summary

**Verdict: the warehouse books are sound, and staff can't see or touch another warehouse's records.** Every invariant holds per warehouse as well as for the whole company. Money and stock moved between warehouses net to zero, and staff assigned to one warehouse got a 404 or 403 on every attempt to reach the other one. I found no Critical, High or Medium bugs. The six Low findings are rough edges in the product-setup work and in warehouse naming. One of them (BUG-013) can lead someone on a slow connection to create a duplicate product.

| Severity | Count | Bugs |
|---|---|---|
| Critical | 0 | none |
| High | 0 | none |
| Medium | 0 | none |
| Low | 6 | BUG-013 product picker offers "Create" first while the list loads; BUG-014 a unit removed after an import preview is still imported; BUG-015 a category's capitals can't be corrected; BUG-016 two spellings of a new category in one CSV stay two; BUG-017 duplicate warehouse names are accepted; BUG-018 an import whose generated SKU was taken gives a vague error |

BUG-013 to BUG-016 and BUG-018 come from the product-setup work on this branch. BUG-017 is in `main`.

**Update after the audit (10 Dec 2026):** All six bugs (BUG-013 to BUG-018) are now fixed on `product-setup`; each bug section says how. Section 6 has the test runs after the fixes.

**What held up under testing:**
- A two-warehouse dataset of 58 postings from 1 October to today, including:
  - credit and cash sales in both warehouses;
  - part and full receipts;
  - an advance;
  - stock and money moved between warehouses;
  - a return with a refund;
  - a reversed receipt;
  - a journal touching both warehouses;
  - a stock adjustment.

  Every invariant held for each warehouse separately and for the company as a whole.
- Receipts land in their invoice's warehouse, even when entered under the other warehouse.
- A receipt can't settle invoices in two warehouses, and an advance can't settle another warehouse's invoice.
- Staff assigned to Pokhara (Sales, Warehouse, Viewer) see none of Kathmandu's records:
  - document lists, contacts, aging and statements;
  - every report;
  - insights.

  Opening a Kathmandu document, PDF, ticket or PDF job gets a 404. Creating, editing, posting or reversing there gets a 403.
- A Viewer's reports are identical to the owner's Pokhara view.
- Warehouse staff can move stock out of their warehouse but not into it from another, and can't move money.
- Moving more stock than is held is refused and leaves nothing behind. So are a move to the same warehouse, a move into another company's warehouse, and a move dated in a locked period.
- PostgreSQL concurrency:
  - Two people moving the same stock at once: one succeeds and the other is refused, and stock never goes negative.
  - Four people adding products with blank SKUs at once get `TIL-0001` to `TIL-0004`, with no clash.
- Mass assignment: input models share a base that refuses unknown fields (`extra="forbid"`). The one exception, `JobIn`, silently ignores them. Either way, the new routes can't be used to set `tenant_id`, `status` or totals.
- Units, SKUs and categories:
  - Units have length limits and a 60-unit cap.
  - A unit still in use can't be removed.
  - An unlisted unit is refused.
  - Only roles with product rights can see the next SKU or change units.

**Baseline before this audit:** SQLite 271 passed, 8 skipped; PostgreSQL 278 passed, 1 skipped; browser 62 passed, 1 skipped, 1 failed. The browser failure was a timing flake (it then passed 5 times in a row), and it led to BUG-013.
**Final run:** see section 6.

## 2. Feature inventory

Tiers are for this audit: P0 = money and isolation, P1 = setup and data entry, P2 = everything else. "Coverage before" is what the suite had before this audit.

| Feature | Entry points | Key files | Coverage before | Tier | Status |
|---|---|---|---|---|---|
| Warehouse books (a warehouse on every ledger line; each warehouse balances) | all posting routes, `/reports/*?warehouse=` | `accounting.py`, `reports.py`, migration `011` | good | P0 | **Pass** |
| Receipts and payments settling in the invoice's warehouse | `/documents` (receipt, payment, allocations) | `accounting.py` (`settle_warehouse`, allocate) | good | P0 | **Pass** |
| Moving stock between warehouses (`transfer`) | `/documents` kind `transfer` | `accounting.py` | partial | P0 | **Pass**, including over-quantity, same warehouse, another company, locked period, and concurrency on Postgres |
| Moving money between warehouses (`cash_transfer`) | `/documents` kind `cash_transfer`, web "Move money between warehouses" | `accounting.py`, `transactions.tsx` | partial | P0 | **Pass**: zero, negative, same place, non-money accounts, another company and locked period are all refused |
| Reversals in a two-warehouse company | `/documents/{id}/reverse` | `accounting.py` | partial | P0 | **Pass**: each reversal line goes back to the original line's warehouse |
| Reports per warehouse (trial balance, P&L, balance sheet, summary, aging, margins, inventory) | `/reports/*` | `reports.py` | partial | P0 | **Pass**: each balances, the warehouses add up to the company, and periods add up |
| Warehouse-scoped staff | every read and write route | `scope.py`, `main.py` | good | P0 | **Pass**: 14 test cases across 3 roles; no cross-warehouse read or write got through |
| Company isolation for warehouses | `warehouse_id`, `destination_id`, `?warehouse=` | `accounting.owned`, `scope.py` | partial | P0 | **Pass** |
| Roles | every route | `security.py`, `main.py` | good | P0 | **Pass** (round 1–2 sweeps still pass; new product routes checked) |
| Migrations on deploy | Vercel build | `scripts/vercel-build.mjs`, `migrations/env.py` | none | P1 | **Reviewed, not run against Vercel.** Migrations run only when `VERCEL_ENV=production`, under a Postgres advisory lock. Migration 012 was upgraded, downgraded and upgraded again on a scratch database |
| Company units | Settings → Units, `PUT /company/units` | `products.py`, `settings.tsx`, migration `012` | good (new) | P1 | **Partial**: BUG-014 |
| Generated SKUs | `GET /products/next-sku`, blank SKU on save or import | `products.py`, `inventory.tsx` | good (new) | P1 | **Partial**: BUG-018. Concurrency is fine |
| Category picker | product form, imports | `products.py` (`match_category`), `inventory.tsx` | good (new) | P1 | **Partial**: BUG-015, BUG-016 |
| Product picker on invoice lines | `/new/sale` etc. | `quickadd.tsx` (`ProductPicker`) | partial | P1 | **Fail on slow connections**: BUG-013 |
| Warehouses | `GET/POST /warehouses` | `main.py` | partial | P1 | **Partial**: BUG-017 |
| Imports (products, opening balances) | `/imports/*` | `imports.py` | good | P1 | **Partial**: BUG-014, BUG-016, BUG-018 |
| Exports (workbook) | `/exports/workbook` | `main.py`, `workbook.py` | good | P1 | **Pass**: Owner and Accountant only; a Viewer gets 403 |
| AI insights per warehouse | `/insights` | `insights.py` | partial | P2 | **Pass** without a provider; not tested with a real one |
| Everything else (sign-in, VAT, period lock, bank import, PDFs, jobs, forms) | see the round 1–2 report | | good | P0–P1 | **Not retested by hand.** Their round 1–2 tests still pass in the full suite (section 6) |

## 3. Accounting invariants (per warehouse)

The dataset is the `shops` fixture in `tests/test_qa_audit_warehouses.py`: two warehouses, 58 posted records from 1 October to today. Every check runs for Kathmandu, for Pokhara, and for the company as a whole.

| Invariant | Result | Test |
|---|---|---|
| Each warehouse's ledger lines: debits = credits, to the paisa | ✅ Pass | `test_each_warehouses_ledger_balances` |
| Account 1900 "Between warehouses" nets to zero for the company | ✅ Pass | `test_between_warehouses_account_nets_to_zero_for_the_company` |
| Trial balance per warehouse balances and matches an independent recompute from the ledger | ✅ Pass | `test_trial_balance_per_warehouse_balances_and_matches_ledger` |
| Warehouse trial balances add up to the company's | ✅ Pass | `test_warehouse_trial_balances_add_up_to_the_company` |
| Assets = liabilities + equity, per warehouse | ✅ Pass | `test_balance_sheet_per_warehouse_balances` |
| Warehouse profits add up to the company's | ✅ Pass | `test_warehouse_profits_add_up_to_the_company` |
| Stock value on the stock screen = account 1200, per warehouse | ✅ Pass | `test_stock_value_ties_to_inventory_ledger_in_each_warehouse`, `test_moved_money_and_stock_balance_in_both_warehouses` |
| Receivables = open invoices − unallocated receipts, per warehouse | ✅ Pass | `test_receivables_tie_to_open_invoices_in_each_warehouse` |
| Summary self-checks pass per warehouse | ✅ Pass | `test_summary_self_checks_pass_per_warehouse` |
| A reversal posts in the original's warehouse, not a guessed one | ✅ Pass | `test_bounced_receipt_reversed_in_its_own_warehouse` |
| Reports repeat, and periods add up (Oct + Nov + Dec = Oct–Dec), per warehouse | ✅ Pass | `test_periods_add_up_per_warehouse` |
| A receipt sits in its invoice's warehouse | ✅ Pass | `test_receipt_lands_in_its_invoices_warehouse` |
| Money as decimals; posted records immutable; locked periods; audit trail | ✅ Pass (not changed since round 2) | round 1–2 tests in `tests/test_qa_audit.py`, still green |
| Multi-currency | N/A | rupees only |

## 4. Confirmed bugs

All six are Low. The product-setup bugs (BUG-013 to BUG-016, BUG-018) are on the unpushed `product-setup` branch, so they can be fixed before it merges.

### BUG-013: While the product list is still loading, the picker's first choice is to create a product that already exists
- **Status: fixed after the audit.** The picker shows “Loading products…” and offers no Create row until the list has loaded (`web/quickadd.tsx`, `loading` prop, passed from `web/transactions.tsx`). The browser test now guards it without the `test.fail` mark.
- **Severity:** Low. On a slow connection, someone who types and presses Enter opens the "New product" form instead of picking the existing product. If they then save it, the company has two products and the stock is split between them.
- **Feature / Tier:** product picker on invoice lines, P1.
- **Steps to reproduce:**
  1. Sign in as the demo owner. The company has "Basmati rice · 25 kg bag".
  2. Slow the connection so that `GET /api/v1/products` takes 4 seconds.
  3. Open New sale and type "Basmati" in Product 1.
- **Expected:** while the list loads, the picker shows that it is loading, or offers nothing.
- **Actual:** the only choice is "Create “Basmati”", highlighted, so Enter takes it. After the list arrives, the real product comes first.
- **Evidence:** `e2e/qa-audit-round3.spec.ts`, test BUG-013 (marked `test.fail`). Without the mark it fails with `Received string: "Create “Basmati”"`. A logging run showed the options early as `["Create “Basmati”"]` and later as `["Basmati rice · 25 kg bag …", "Create “Basmati”"]`. The baseline failure of `e2e/warehouses.spec.ts:154` was the same race; that test clicks the first match.
- **Root cause:** `web/quickadd.tsx:150`. `createRow` is computed against `products`, which is empty until the query resolves, so nothing counts as an existing match.
- **Suggested fix:** pass the products query's loading state to `ProductPicker`. While it is loading, show "Loading products…" and offer no Create row.

### BUG-014: A unit removed in Settings after an import preview is still imported
- **Status: fixed after the audit.** Import commit re-checks every row's units against the current list and refuses with the row number and unit (`api/imports.py`, `check_products_still_fit`). The test is no longer xfail.
- **Severity:** Low. The imported product carries a unit that is no longer on the list, so saving that product later fails until the unit is added back.
- **Feature / Tier:** company units and imports, P1.
- **Steps to reproduce:**
  1. Add "quintal" to Units.
  2. Preview a products CSV with `Cement,quintal`. The preview is valid.
  3. Remove "quintal" from Units. This is allowed, because no saved product uses it yet.
  4. Commit the import.
- **Expected:** the commit is refused (409/422), or the row is checked against the current units.
- **Actual:** 200. The product is saved with unit `quintal`, while the units are `['piece', 'kg', 'sq ft', 'sq m']`.
- **Evidence:** `tests/test_qa_audit_warehouses.py::test_unit_removed_after_preview_is_not_imported` (xfail strict). Without the mark it fails with `(200, ['quintal'], ['piece', 'kg', 'sq ft', 'sq m'])`.
- **Root cause:** `api/imports.py` commit re-checks only the row schema, not `products.apply_units`. `products.check_removals` looks only at saved products, not pending import batches.
- **Suggested fix:** run the products rows through `prepare` again at commit, under the tenant lock, and refuse the batch if a unit is gone.

### BUG-015: A category's capitals can't be corrected when one product uses it
- **Status: fixed after the audit.** `match_category` leaves the product being edited out of the match (`api/products.py`, `product_id`). The test is no longer xfail.
- **Severity:** Low. A typo like "tiles" can't be changed to "Tiles" from the product form.
- **Feature / Tier:** category picker, P1.
- **Steps to reproduce:**
  1. Add a product with category "tiles". It is the only product in that category.
  2. Edit it and set the category to "Tiles".
- **Expected:** the category becomes "Tiles".
- **Actual:** saved with 200, but the category is still "tiles".
- **Evidence:** `test_category_spelling_can_be_corrected` (xfail strict). Without the mark: `['tiles'] == ['Tiles']` fails.
- **Root cause:** `api/products.py`, `match_category`. A case-insensitive match against existing categories finds the product's own old spelling and replaces the new one with it.
- **Suggested fix:** leave the product being edited out of the match. If it is the only product using that spelling, accept the new capitals.

### BUG-016: Two spellings of a new category in one CSV become two categories
- **Status: fixed after the audit.** The preview keeps the first spelling of each new category in the file and uses it for later rows (`api/imports.py`). The test is no longer xfail.
- **Severity:** Low. This is the duplication the category picker was meant to stop.
- **Feature / Tier:** imports and category picker, P1.
- **Steps to reproduce:** import a products CSV with `White tile,Tiles` and `Grey tile,tiles`, where neither category exists yet.
- **Expected:** one category, "Tiles".
- **Actual:** two categories, `{'Tiles', 'tiles'}`.
- **Evidence:** `test_one_import_with_two_spellings_of_a_new_category_makes_one` (xfail strict).
- **Root cause:** `api/imports.py` products preview calls `match_category` against saved products only, so rows earlier in the same file don't count.
- **Suggested fix:** keep a map of lower-case category to first spelling while previewing, and use it before the database match.

### BUG-017: Two warehouses can have the same name
- **Status: fixed after the audit.** Adding a warehouse whose name matches an existing one apart from capitals or spacing is refused with 409: “A warehouse called “Pokhara warehouse” already exists. Use a different name.” The check runs under the company lock (`api/main.py`, `add_warehouse`), and `test_warehouse_name_rules` now asserts it.
- **Severity:** Low. Every warehouse picker then shows two identical-looking choices, and money or stock can go to the wrong one.
- **Feature / Tier:** warehouses, P1.
- **Steps to reproduce:** `POST /api/v1/warehouses` with `"Pokhara warehouse"`, then again with `"pokhara warehouse "`.
- **Expected:** the second is refused ("A warehouse with this name already exists").
- **Actual:** 201. The list is now `['Main warehouse', 'Pokhara warehouse', 'pokhara warehouse']`.
- **Evidence:** `test_warehouse_name_rules` (prints the list). Blank names are correctly refused with 422.
- **Root cause:** `api/main.py:555` `add_warehouse` has no uniqueness check, and the table has no unique constraint on (tenant, lower(name)).
- **Suggested fix:** check case-insensitively before inserting, and add a unique index in a migration (after checking existing data for duplicates).

### BUG-018: An import whose generated SKU was taken after the preview fails with a vague error
- **Status: fixed after the audit.** Import commit checks each SKU before saving and refuses with 409: “Row 2: SKU TIL-0001 was taken after the preview. Upload the file again to get new codes.” The test now asserts that message.
- **Severity:** Low. Nothing goes wrong in the books (the whole batch is refused), but the message doesn't say what to do.
- **Feature / Tier:** generated SKUs and imports, P1.
- **Steps to reproduce:**
  1. Preview a CSV with `White tile,Tiles`. The preview shows SKU `TIL-0001`.
  2. Add a product "Grey tile" in Tiles from the product form. It takes `TIL-0001`.
  3. Commit the import.
- **Expected:** a message naming the row and the SKU, or a new SKU generated at commit.
- **Actual:** 409 `"A conflicting record already exists. Refresh and check for duplicates."` The preview had said the file was fine.
- **Evidence:** `test_conflict_message_when_generated_sku_is_taken_at_commit` (prints the response). `test_import_whose_generated_sku_is_taken_before_commit_fails_cleanly` confirms nothing was imported.
- **Root cause:** the commit inserts the SKUs from the preview. The unique index catches the clash, and the generic `IntegrityError` handler answers.
- **Suggested fix:** at commit, generate SKUs again for rows that had a blank SKU. For SKUs typed in the file, name the row in the error.

## 5. Suspected issues and observations (not bugs, or not reproduced)

- **Mistaken moves between warehouses can't be reversed.** `transfer` and `cash_transfer` can't be reversed (`accounting.py:604` allows only journals, receipts and payments). The only fix is a move the other way. This looks deliberate, but the UI should say so.
- **Moving money can make a warehouse's cash negative.** `cash_transfer` doesn't check the from-account's balance in that warehouse. Expenses don't either, so this is consistent with the rest of the app. It's still worth deciding whether a negative cash drawer should warn.
- **Browser test `e2e/warehouses.spec.ts:154` is flaky.** It failed once in the baseline and passed 5 of 5 on repeat. The cause is BUG-013. Until that is fixed, the test should wait for the real option before clicking.
- **The units browser test leaves "quintal" in the demo company.** `e2e/workflows.spec.ts:282` adds the unit and never removes it. This is only dev data (the local Himalaya Trading demo company), but it piles up.
- **Migrations on deploy were reviewed, not run on Vercel.** The audit rules rule out a production deploy. The script only migrates when `VERCEL_ENV=production`.

## 6. Coverage gaps and new tests

**New files (test code only):**
- `tests/test_qa_audit_warehouses.py`: 59 tests, counting each parameter case.
  - The two-warehouse dataset and the 13 per-warehouse invariant checks above.
  - Money rules: an advance or receipt crossing warehouses, five kinds of bad money moves, money without a warehouse, another company's warehouse.
  - Warehouse-scoped staff across Sales, Warehouse and Viewer: lists, money views, reports, insights, opening records, writing, reversing, moving stock, reassigning themselves.
  - Moving edges: over-quantity, same warehouse, another company, locked period, and stock/money balance after moves.
  - Warehouse names.
  - Two Postgres-only concurrency tests: blank SKUs at once, and two transfers draining one stock.
  - Product setup: SKU taken before commit, unit removed after preview, SKU and category input edges, the 60-unit cap, roles, category capitals, in-file spellings.
  - Bug tests are marked `xfail(strict=True)` and will fail the run once fixed, as a reminder to remove the mark.
- `e2e/qa-audit-round3.spec.ts`: BUG-013, marked `test.fail`.

**Not tested, and why:**
- **The deploy pipeline on Vercel:** it needs a production deploy.
- **AI insights with a real provider:** needs an outside API key.
- **Screen readers, real mobile devices, an axe scan of the new Units and category screens:** I took screenshots at 360/768/1440 px during the product-setup work, but ran no automated accessibility scan.
- **Load with many warehouses** (three or more, thousands of postings): the round-2 query-count test still passes, but no new load test was run.

**Final test runs (10 December, after all new tests were added):**

| Suite | Before audit | Final |
|---|---|---|
| pytest, SQLite | 271 passed, 8 skipped | 325 passed, 10 skipped (Postgres-only), 3 xfailed (BUG-014, BUG-015, BUG-016) |
| pytest, PostgreSQL (throwaway database) | 278 passed, 1 skipped | 334 passed, 1 skipped, 3 xfailed (same three bugs) |
| Playwright, full run | 62 passed, 1 skipped, 1 failed (flaky, see BUG-013) | 64 passed, 1 skipped. BUG-013's test counts as passed because it is marked as expected to fail |

**After the fixes (10 Dec 2026), BUG-017 included, run one suite at a time:** pytest SQLite 328 passed, 10 skipped; pytest PostgreSQL 337 passed, 1 skipped; Playwright 64 passed, 1 skipped; production build clean. Nothing is marked as expected to fail any more. A first browser run made at the same time as both Python suites had 2 timing failures (`roles.spec.ts:6` Viewer, `workflows.spec.ts:66`), in screens these fixes don't touch. Both passed when rerun alone, and so did the full run above.

The one skipped Postgres test and the one skipped browser test skip themselves by their own conditions; this audit didn't add them.

## 7. Top 5 recommended fixes, in order

1. **BUG-013:** show "Loading products…" in the product picker. It is the only finding that can split stock between duplicate products, and it also fixes a flaky browser test.
2. **BUG-014 and BUG-018 together:** run product rows through `prepare` again at import commit, under the tenant lock. That checks units against the current list and generates SKUs afresh.
3. **BUG-017:** stop duplicate warehouse names (a check plus a unique index). Warehouse pickers now decide where money and stock go.
4. **BUG-016:** merge spellings of a new category within one import file.
5. **BUG-015:** let a product's own category be re-capitalised.

All five are small. 1, 2, 4 and 5 sit on the unpushed `product-setup` branch and can be fixed before it merges.
