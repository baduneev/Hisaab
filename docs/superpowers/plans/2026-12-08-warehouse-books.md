# Warehouse Books Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every posted ledger line, list, balance and report belongs to a warehouse; owners switch the warehouse they view, staff are held to the one they work in.

**Architecture:** Add `warehouse_id` to `ledger_lines` and `users`; posting stamps each line, two-warehouse documents balance through account `1900 Between warehouses`. One server helper, `scope()`, turns the signed-in user plus an optional `?warehouse=` into the warehouse filter every endpoint applies. The browser keeps the owner's choice and `api()` adds it to every request.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, SQLite + PostgreSQL, React 19, TanStack Query, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-08-warehouse-books-design.md`

## Global Constraints

- Works on SQLite and PostgreSQL; migration `011` is reversible.
- "All warehouses" totals equal the sum of the warehouses, per account, to the paisa.
- Every journal balances within each warehouse.
- Contacts, products, document numbers, company settings, team and audit history stay company-wide.
- Staff (`Sales`, `Warehouse`, `Viewer`) with `warehouse_id` set never receive another warehouse's data from any endpoint; another warehouse's document is a 404.
- Owner and Accountant are never limited; `users.warehouse_id` null means all warehouses, for any role.
- Account `1900` is named "Between warehouses", type asset, hidden when `tenant.advanced_accounting` is false.
- New kind `cash_transfer`, prefix `MV`, label "Move money between warehouses" / "गोदामबीच रकम सार्नुहोस्".
- Every new UI label has a Nepali translation through `t(en, ne)`.
- CLAUDE.md: the switcher is a plain `<select>` in the existing top bar; no new visual style.

## Review Focus

1. A staff member opening `/documents/<id>` (or its PDF, ticket, statement) of another warehouse by URL: expect 404, not the document. Test in Task 4.
2. A company with one warehouse (most users): the switcher is hidden, nothing asks for a warehouse, figures unchanged. Test in Task 7.
3. A warehouse added after months of trading: every report returns zeros, no errors. Test in Task 5.
4. Posting a receipt allocated to an invoice of another warehouse, or an advance allocated across warehouses: refused with the spec's message. Test in Task 2.
5. An owner viewing "All" who opens New expense: the form requires a warehouse and says so; with one warehouse it is filled in. Test in Task 7.

## File Structure

- `migrations/versions/011_warehouse_books.py` (new): columns, backfill, transfer journals.
- `api/models.py`: `LedgerLine.warehouse_id`, `User.warehouse_id`.
- `api/accounting.py`: account 1900, `cash_transfer`, per-line warehouse in `post_document`, per-warehouse balance check, allocation rule.
- `api/scope.py` (new): `scope()` and query helpers shared by endpoints and reports.
- `api/reports.py`, `api/workbook.py`, `api/insights.py`, `api/main.py`: take and apply `warehouse_id`.
- `api/schemas.py`: `cash_transfer` fields, `UserPatch.warehouse_id`, `MeOut.warehouse_id`.
- `api/seed.py`: demo records spread over both warehouses, one cash move.
- `web/api.ts`, `web/context.tsx`, `web/main.tsx`: viewing warehouse state, switcher, request param.
- `web/transactions.tsx`, `web/inventory.tsx`, `web/settings.tsx`, `web/backup.tsx`: form defaults, Move money form, Works in column, backup file name.
- Tests: `tests/test_warehouse_migration.py`, `tests/test_warehouse_books.py`, `tests/test_warehouse_scope.py`, `e2e/warehouses.spec.ts`.

---

### Task 0: Branch and land the Excel backup fix

**Files:** existing uncommitted `api/main.py`, `web/backup.tsx`, `tests/test_workbook.py`, `e2e/qa-audit-ui.spec.ts`

- [ ] **Step 1:** `git checkout -b warehouse-books` from the current branch (it equals merged `main` plus the backup fix).
- [ ] **Step 2:** Run `pytest tests/test_workbook.py -q`. Expected: 9 passed.
- [ ] **Step 3:** Commit "Name Excel backups after their company and refuse another company's backup".

### Task 1: Schema and migration

**Files:**
- Create: `migrations/versions/011_warehouse_books.py`
- Modify: `api/models.py` (`LedgerLine`, `User`), `api/accounting.py` (`ACCOUNTS`)
- Test: `tests/test_warehouse_migration.py`

**Interfaces:**
- Produces: `m.LedgerLine.warehouse_id: Mapped[str]` (FK warehouses, indexed, not null after upgrade); `m.User.warehouse_id: Mapped[str | None]`; `ACCOUNTS["1900"] = ("Between warehouses", "asset")`; `migrations/versions/011_warehouse_books.backfill(connection) -> None` callable from tests.

- [ ] **Step 1: Write failing tests** in `tests/test_warehouse_migration.py`, building a company with the old shape (two warehouses, a sale in each, a receipt allocated to the Pokhara sale, an unallocated receipt, an expense, a transfer Kathmandu→Pokhara), then nulling `ledger_lines.warehouse_id` and deleting the transfer's journal, then calling `backfill(connection)`:
  - `test_backfill_keeps_company_totals` — `balances(db, tid)` per account identical before and after.
  - `test_backfill_puts_lines_where_they_happened` — sale lines → its warehouse; allocated receipt → the invoice's warehouse; unallocated receipt and expense → the tenant's first warehouse, meaning the first row `GET /api/v1/warehouses` returns (reuse that endpoint's ordering in a helper `first_warehouse(db, tenant_id) -> str`).
  - `test_backfill_posts_missing_transfer_journal` — Kathmandu `1200` credit and Pokhara `1200` debit equal the sum of the transfer's `stock_movements.value` into Pokhara; `1900` nets to 0 company-wide.
  - `test_every_warehouse_balances_after_backfill` — for each warehouse, sum(debit) == sum(credit).
- [ ] **Step 2:** `pytest tests/test_warehouse_migration.py -q`. Expected: FAIL (no column / no `backfill`).
- [ ] **Step 3: Implement** the model columns, `ACCOUNTS["1900"]`, and migration `011` (`down_revision = "010"`): add nullable columns, run `backfill`, then make `ledger_lines.warehouse_id` not null (batch_alter_table for SQLite). Backfill order: document's `warehouse_id`; else the warehouse of the first allocated or referenced document; else the tenant's first warehouse. Set `documents.warehouse_id` the same way for receipts, payments, expenses, journals, opening balances. For each posted transfer without a journal, insert journal + four lines (spec "Posting rules"). Downgrade drops both columns and deletes the transfer journals it created (mark them with `description` prefix `"Stock moved "`).
- [ ] **Step 4:** `pytest tests/test_warehouse_migration.py -q`, then `alembic upgrade head` and `alembic downgrade 010 && alembic upgrade head` on a scratch SQLite copy and on the Postgres test database. Expected: PASS, no errors.
- [ ] **Step 5:** Commit "Record the warehouse on every ledger line".

### Task 2: Posting rules

**Files:**
- Modify: `api/accounting.py` (`post_document`, `entry`, `allocate`, `apply_advances`, `validate_refs`)
- Test: `tests/test_warehouse_books.py`

**Interfaces:**
- Consumes: Task 1 columns and account `1900`.
- Produces: `entry(account, debit=ZERO, credit=ZERO, contact_id=None, warehouse_id=None)` (None = `doc.warehouse_id`); `check_warehouse_balance(lines: list[dict]) -> None` raising 422 "This entry doesn't balance in <warehouse name>."; `DocumentIn.lines[].warehouse_id: str | None` for journals.

- [ ] **Step 1: Write failing tests** (`tests/test_warehouse_books.py`, fixture `two_warehouses(client)` returning ids `ktm`, `pkr` and a stocked product in both):
  - `test_sale_lines_belong_to_its_warehouse` — every ledger line of a Pokhara sale has `warehouse_id == pkr`.
  - `test_receipt_takes_the_invoice_warehouse` — receipt created with `warehouse_id=ktm` but allocated to a Pokhara invoice posts its lines to `pkr`.
  - `test_transfer_moves_inventory_value_between_books` — transfer of cost 2,150.00 ktm→pkr: ktm 1200 −2150, pkr 1200 +2150, 1900 company total 0, each warehouse balances.
  - `test_advance_cannot_be_allocated_across_warehouses` — Pokhara advance allocated to a Kathmandu invoice → 409 with "This advance was received in Pokhara warehouse. Move it with Move money between warehouses, or allocate it to a Pokhara invoice."
  - `test_journal_lines_must_balance_per_warehouse` — advanced journal Dr 1000 ktm 500 / Cr 4000 pkr 500 → 422 "This entry doesn't balance in Kathmandu warehouse."
  - `test_documents_without_warehouse_are_refused` — expense with no `warehouse_id` → 422 "Choose a warehouse".
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3: Implement.** Stamp `warehouse_id` in `entry`; receipts/payments with allocations or a reference take that document's warehouse before posting (overwrite `doc.warehouse_id`); transfer posts the four lines; call `check_warehouse_balance` next to the existing balance check; `allocate` refuses cross-warehouse with the message above; require `warehouse_id` for every kind except `quotation` and `purchase_order` without lines.
- [ ] **Step 4:** `pytest tests/test_warehouse_books.py tests/test_accounting*.py tests/test_qa_audit.py -q`. Expected: PASS (update existing fixtures that post receipts/expenses without a warehouse to pass the first warehouse; no assertion changes).
- [ ] **Step 5:** Commit "Post every entry into its warehouse's books".

### Task 3: Move money between warehouses

**Files:** `api/accounting.py` (`PREFIX`, posting branch), `api/schemas.py`, `api/security.py` (`OPERATIONS`), `web/components.tsx` (`kindLabel`), test in `tests/test_warehouse_books.py`

**Interfaces:**
- Produces: kind `cash_transfer`; `DocumentIn.from_account: Literal["1000","1010"]`, `to_account: Literal["1000","1010"]`, `destination_id` (reused), `amount`. Allowed for Owner and Accountant only.

- [ ] **Step 1: Tests:** `test_cash_move_between_warehouses` (ktm cash −10,000, pkr cash +10,000, number starts `MV-`); `test_cash_deposit_inside_a_warehouse` (pkr 1000 → pkr 1010, no 1900 line); `test_cash_move_same_account_same_warehouse_refused` (422 "Choose where the money goes"); `test_sales_staff_cannot_move_money` (403).
- [ ] **Step 2:** Run; FAIL.
- [ ] **Step 3:** Implement; label `["Money moved", "रकम सारिएको"]` in `kindLabel`.
- [ ] **Step 4:** Run; PASS. **Step 5:** Commit "Add Move money between warehouses".

### Task 4: Scope: who sees which warehouse

**Files:**
- Create: `api/scope.py`
- Modify: `api/main.py` (every data endpoint listed below, `user_info`, `PATCH /users/{id}`), `api/schemas.py`
- Test: `tests/test_warehouse_scope.py`

**Interfaces:**
- Produces: `scope(user: m.User, requested: str = "") -> str | None` — staff with `warehouse_id` → theirs (ignores `requested`); otherwise `requested` validated as the tenant's warehouse (unknown → 404) or None. FastAPI dependency `WAREHOUSE = Annotated[str | None, Depends(warehouse_param)]` reading `?warehouse=`. `visible(user, doc) -> bool`. `user_info` adds `warehouse_id` and `warehouses: [{id, name}]`. `PATCH /api/v1/users/{id}` accepts `warehouse_id: str | None` (Owner only).

- [ ] **Step 1: Tests:**
  - `test_staff_list_only_their_warehouse` — Sales user assigned pkr gets only Pokhara documents from `GET /documents`, even with `?warehouse=<ktm>`.
  - `test_staff_get_other_warehouse_document_is_404` — for `GET /documents/{id}`, `/pdf`, `/ticket`, `POST /documents/{id}/post`.
  - `test_staff_cannot_create_in_other_warehouse` — `POST /documents` with ktm → 403 "You work in Pokhara warehouse."
  - `test_owner_filter_and_all` — owner `?warehouse=pkr` returns Pokhara only; no param returns all.
  - `test_unknown_warehouse_param_is_404`.
  - `test_owner_assigns_works_in` — PATCH sets it, `GET /me` as that user shows it; Accountant PATCH → 403.
  - `test_transfer_from_own_warehouse_to_any` — Warehouse user in pkr can post pkr→ktm transfer; ktm→pkr → 403; the transfer appears in both warehouses' document lists.
- [ ] **Step 2:** Run; FAIL.
- [ ] **Step 3:** Implement and apply to: `/documents`, `/documents/{id}` (+pdf, ticket, post, reverse, patch, allocate), `/stock`, `/stock/movements`, `/contacts/{id}/statement`, `/search`, `/jobs` (if separate), `/exports/workbook`, `/reports/*`, `/insights`. Documents list for a warehouse includes transfers whose `destination_id` is it.
- [ ] **Step 4:** Run with `tests/test_qa_audit.py` and `tests/test_workbook.py`; PASS. **Step 5:** Commit "Keep each person's view to their warehouse".

### Task 5: Reports per warehouse

**Files:** `api/reports.py` (all functions), `api/workbook.py`, `api/insights.py`, `api/main.py` report routes; test `tests/test_warehouse_books.py`

**Interfaces:**
- Consumes: `scope()` from Task 4.
- Produces: every report function gains keyword `warehouse_id: str | None = None`: `ledger_rows`, `balances`, `trial_balance`, `contact_balances`, `contact_balance`, `aging`, `summary`, `financial_statements`, `product_margins`, `inventory_valuation`; `workbook.build(db, tenant_id, user_name, warehouse_id=None)`; backup file name `Hisaab backup - <company> - <warehouse> - <date>.xlsx` when scoped.

- [ ] **Step 1: Tests:** `test_warehouse_reports_add_up_to_the_company` (for trial balance, P&L, cash flow, aging totals, inventory valuation: ktm + pkr == all, per line); `test_each_warehouse_balance_sheet_balances`; `test_new_empty_warehouse_reports_are_zero` (Review Focus 3); `test_summary_cash_is_per_warehouse` (Overview cash and bank for pkr = pkr ledger 1000/1010); `test_scoped_backup_has_only_that_warehouse`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement: filter `LedgerLine.warehouse_id`; document-based parts filter `Document.warehouse_id`; stock parts filter `Stock.warehouse_id`; hide `1900` from statements when not advanced. **Step 4:** PASS, plus `pytest -q` full. **Step 5:** Commit "Every report can show one warehouse".

### Task 6: Demo seed

**Files:** `api/seed.py`; test `tests/test_seed.py` (extend or create)

- [ ] **Step 1: Test** `test_demo_has_trading_in_both_warehouses` — after `seed_demo`, both warehouses have posted sales and cash; each balances; one `cash_transfer` exists.
- [ ] **Step 2:** FAIL. **Step 3:** Put roughly a third of demo sales, receipts and expenses in Pokhara and add one "Pokhara takings to Kathmandu" move. **Step 4:** PASS. **Step 5:** Commit "Demo trades in both warehouses".

### Task 7: Browser: viewing switcher and staff label

**Files:** `web/api.ts`, `web/context.tsx`, `web/main.tsx`, `web/style.css` (only if the select needs spacing); e2e `e2e/warehouses.spec.ts`

**Interfaces:**
- Consumes: `me.warehouse_id`, `me.warehouses` (Task 4).
- Produces: `useApp().warehouse: string` ('' = all) and `setWarehouse(id: string)`, stored in `localStorage['hisaab.warehouse.' + me.id]`; `api()` and `fetchWorkbook()` append `warehouse=<id>` when set; changing it clears the TanStack Query cache so every screen refetches.

- [ ] **Step 1: E2E tests:**
  - `owner switches to Pokhara and the overview cash changes` — Overview "Cash and bank" before ≠ after, and equals `GET /reports/summary?warehouse=<pkr>`.
  - `the choice survives a reload`.
  - `staff see their warehouse name and no switcher`.
  - `a one-warehouse company has no switcher` (Review Focus 2).
- [ ] **Step 2:** FAIL. **Step 3:** Implement the top-bar `<select aria-label="Viewing warehouse">` with "All warehouses" / "सबै गोदाम" first; hidden when `me.warehouses.length < 2`; staff with `warehouse_id` get a text label "Pokhara warehouse". **Step 4:** PASS. **Step 5:** Commit "Switch the warehouse you are viewing".

### Task 8: Browser: forms, Move money, Works in

**Files:** `web/transactions.tsx`, `web/inventory.tsx`, `web/settings.tsx`, `web/backup.tsx`, `web/components.tsx`; e2e `e2e/warehouses.spec.ts`

- [ ] **Step 1: E2E tests:**
  - `transfer starts from my warehouse` — Warehouse user in Pokhara: "From warehouse" shows Pokhara and is disabled; "To warehouse" options exclude Pokhara.
  - `owner viewing All must choose a warehouse for an expense` — Save draft blocked with "Choose the warehouse this money belongs to" (Review Focus 5); viewing Pokhara pre-fills it.
  - `owner moves money from Pokhara cash to Kathmandu cash` — via Accounting → "Move money between warehouses"; after posting, Pokhara cash drops by the amount when viewing Pokhara.
  - `owner sets Works in for a staff member` — Team & roles row select persists after reload.
- [ ] **Step 2:** FAIL. **Step 3:** Implement: warehouse fields default to `useApp().warehouse` or `me.warehouse_id`, locked for assigned staff; receipts, payments and expenses show a Warehouse select (hidden with one warehouse); new `/new/cash_transfer` form (From warehouse, From account, To warehouse, To account, Amount, Notes); Accounting page link "Move money between warehouses" for Owner/Accountant; Team table "Works in" column. **Step 4:** PASS. **Step 5:** Commit "Forms follow your warehouse; move money between warehouses".

### Task 9: Whole-branch verification

- [ ] **Step 1:** `pytest -q` on SQLite and with `DATABASE_URL` set to the Postgres test database. Expected: all pass.
- [ ] **Step 2:** `npx tsc --noEmit -p .` and `npx playwright test`. Expected: all pass (the known flaky size-priced banner test reruns green).
- [ ] **Step 3:** Run the app, screenshot Overview, Inventory, transfer form and Team & roles at 360/768/1440 in All and in Pokhara; axe scan; fix and repeat (CLAUDE.md §4).
- [ ] **Step 4:** `npm run openapi` (or the project's generator) to refresh `openapi.json` and `web/generated/api.ts`; commit "Refresh API types".
