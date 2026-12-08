# Hisaab QA audit report

**Date:** 8 December 2026 (two rounds on the same day)
**Branch audited:** `vat-discount`, including the uncommitted VAT/discount work
**Environment:** local only. Tests used throwaway SQLite files and freshly created PostgreSQL databases on the local Docker server (`127.0.0.1:55438`). Browser tests ran against the local dev servers (API on 8008, web on 5188) and the demo company. No production database, keys or customer data were used.
**App source changed during audit:** none. Only test files were added. **All 12 bugs were fixed afterwards, at the owner's request; see section 8.**

## 1. Executive summary

**Verdict: the books are sound.** Postings balance, the reports agree with each other and with an independent recompute, and posted records cannot be edited or deleted. Two bugs in the new VAT work should be fixed before it ships: VAT drafts can't be edited, and the draft screen shows a total without VAT. One performance problem will hurt real shops within a year of use. Money amounts are silent to screen readers.

| Severity | Count | Bugs |
|---|---|---|
| Critical | 0 | none |
| High | 2 | BUG-001 VAT drafts can't be edited; BUG-003 the overview and statements slow down sharply as invoices pile up |
| Medium | 5 | BUG-002 no way to refund a customer after a paid sale is returned; BUG-005 negative amounts export to CSV as text; BUG-007 the draft's "Estimated total" leaves out VAT; BUG-008 screen readers read money amounts as blank; BUG-009 a receipt reversed by a journal still marks the invoice paid |
| Low | 5 | BUG-004 extreme amounts cause a server error; BUG-006 the audit log never says who made a change; BUG-010 pack quantities beyond 4 decimals differ between invoice and stock; BUG-011 the backup filename uses the UTC date; BUG-012 the dev-server origin is allowed on every deployment |

BUG-001 and BUG-007 come from the VAT work on this branch. The rest were already in `main`.

**What held up under testing:**
- Every accounting invariant, on a dataset of more than 50 postings spread over October–December.
- Isolation between companies, across 12 endpoints called with another company's IDs.
- Role permissions on every mutating endpoint.
- Double-submit protection.
- Two cashiers paying the same invoice at once, and two people editing the same draft at once (Postgres).
- Period locks, including on imports.
- Escaping of user text in PDFs and CSVs.
- Bank statement import and matching rules.
- The AI insights fallback when no provider is set up, and its rate limit.
- Forms: input survives server errors, an expired session and going offline; bad prices and discounts are caught before saving.
- Keyboard sign-in with visible focus in a sensible order.

**Baseline before the audit:** SQLite 125 passed, 6 skipped (Postgres-only); Postgres 131 passed; browser 33 passed.
**Final run:** see section 6.

## 2. Feature inventory

| Feature | Entry points | Key files | Coverage before audit | Tier | Status |
|---|---|---|---|---|---|
| Sign-in, sessions, logout, password reset, throttling | `/auth/*`, `/me/password` | `main.py`, `security.py`, `ratelimit.py` | good | P0 | **Pass**: existing tests, plus new tests that a token stops working after logout and that sign-in works by keyboard alone |
| Roles (Owner, Accountant, Sales, Warehouse, Viewer) | every endpoint | `security.py`, `main.py` | partial | P0 | **Pass**: sweep of 12 owner/finance actions × 3 roles, plus 8 write attempts as Viewer |
| Chart of accounts | `/accounts` | `accounting.py` (`ACCOUNTS`) | n/a | P0 | **N/A**: the chart is fixed in code; there is no create, edit or archive |
| Sales, quotations, purchases, receipts, bills, returns | `/documents`, `/documents/{id}/post` | `accounting.py` | good | P0 | **Pass**, except BUG-001, BUG-002 and BUG-007 |
| Payments and allocations (partial, full, over-payment) | `/documents`, `/payments/{id}/allocate` | `accounting.py` | good | P0 | **Pass**, except BUG-009 (reversal by journal) |
| Refunds and credit notes | `sale_return`, `purchase_return` | `accounting.py` | good | P0 | **Partial**: the return itself is correct; there is no way to pay the money back (BUG-002) |
| Journals and reversals | `kind=journal` | `accounting.py` | good | P0 | **Pass**, but see BUG-009 |
| Ledger and trial balance | `/journals`, `/reports/trial-balance` | `reports.py` | partial | P0 | **Pass** |
| P&L, balance sheet, cash flow | `/reports/financial-statements` | `reports.py` | partial | P0 | **Pass** |
| VAT (internal 13%) | sale and quotation lines, `/reports/summary` | `vat.py`, `accounting.py`, `transactions.tsx` | good (new) | P0 | **Fail**: BUG-001, BUG-007 |
| Period lock | `/periods/lock` | `main.py`, `accounting.py` | good | P0 | **Pass**, including imports |
| Bank statement import and match | `/bank-statements*` | `main.py` | partial | P0 | **Pass**: duplicate file, wrong amount, cash document, double match and four kinds of bad rows are all refused |
| Company isolation | all `{id}` routes | `accounting.owned` | partial | P0 | **Pass** |
| Contacts, products, warehouses, stock | `/contacts`, `/products`, `/stock*` | `main.py` | good | P1 | **Pass**, except BUG-010 (pack rounding) |
| CSV, PDF and Excel exports | `/reports/export`, `/documents/{id}/pdf`, `/exports/workbook` | `main.py`, `pdf.py`, `workbook.py` | partial | P1 | **Partial**: numbers match, but negative values are mangled (BUG-005) |
| Backup download | Settings → Backup | `backup.tsx` | partial | P1 | **Partial**: contents fine; filename date is wrong around midnight (BUG-011) |
| Imports | `/imports/*` | `imports.py` | good | P1 | **Pass** |
| Overview dashboard and statements | `/reports/summary`, `/contacts/{id}/statement` | `reports.py`, `main.py` | partial | P1 | **Fail on scale**: BUG-003 |
| Jobs and job tickets | `/documents/{id}/job`, `/ticket` | `main.py` | good | P1 | **Pass** |
| Forms (new sale, edit draft) | web | `transactions.tsx`, `forms.tsx` | partial | P1 | **Pass**: input kept on server error, session expiry and offline; empty price blocked; discount over 100% blocked; empty discount saves as 0 |
| Accessibility | web | `charts.tsx`, `style.css` | none | P1 | **Fail**: BUG-008. axe found no other serious or critical issues on 11 screens |
| Request origin check | all writes | `main.py` | partial | P1 | **Pass with note**: foreign origins get 403; the dev origin is always allowed (BUG-012) |
| AI insights | `/insights*` | `insights.py` | partial | P2 | **Pass** without a provider: falls back to built-in answers in English and Nepali; 26th question in the window gets 429. Not tested with a real provider |
| Audit trail | `/audit` | `main.py` | none | P0 | **Partial**: BUG-006 |

## 3. Accounting invariants

These were checked on real data, not by reading code. The `books` fixture in `tests/test_qa_audit.py` builds more than 50 postings (the test asserts at least 50) from 1 Oct to 8 Dec 2026: opening balances and stock, a purchase with its bill and two part-payments, over 30 sales (VAT-exclusive, VAT-inclusive, exempt, discounted, cash, bank and credit), more than a dozen receipts (part, full and one over-payment), four expenses, two returns, a wrong journal and its reversal, and a stock write-down.

| Invariant | Result | Test |
|---|---|---|
| Every journal: debits = credits, to the paisa | ✅ Pass | `test_every_journal_balances_to_the_paisa` |
| Trial balance: total debits = total credits | ✅ Pass | `test_trial_balance_balances_and_matches_an_independent_recompute` |
| Assets = liabilities + equity | ✅ Pass | `test_balance_sheet_balances` |
| Net profit = change in retained earnings | ✅ Pass | `test_net_profit_equals_change_in_retained_earnings` |
| Each account balance = sum of its lines (recomputed independently) | ✅ Pass | same as the trial balance test |
| Invoice total = lines − discounts + VAT; rounding consistent; no paisa lost or created | ✅ Pass on posting | `test_invoice_totals_equal_lines_plus_vat_minus_discounts`. VAT is worked out once on the bill total, rounded half-up, then shared across lines. The *draft screen's* estimate is wrong (BUG-007), but what posts is right. |
| Money stored as decimals, never floats | ✅ Pass (Postgres) | `test_money_is_decimal_exact` (3 × 33.33 + 13% VAT = 112.99; 0.1 + 0.2 = 0.30). The SQLite test database stores NUMERIC as floating point, so very large values lose precision there only. Production uses Postgres. |
| Voiding creates a reversal, never a silent delete | ✅ Pass | There is no delete endpoint. Postgres triggers reject UPDATE/DELETE on posted documents, journals, ledger lines, stock movements, allocations and audit rows (`test_postgres.py`). Corrections are returns or linked reversal journals. |
| Locked periods reject new entries | ✅ Pass | `test_locked_period_blocks_posting_and_imports`. The lock also cannot be moved backwards. |
| Reports repeat, and periods add up (Oct + Nov = Oct–Nov) | ✅ Pass | `test_report_periods_add_up_and_repeat`, `test_cash_flow_rolls_forward` |
| Output VAT in the ledger = VAT on sales − VAT on returns | ✅ Pass | `test_summary_self_checks_and_vat_ties_to_ledger` |
| Receivables ledger = open invoices − unallocated receipts | ⚠️ Pass, with one exception | `test_receivables_ledger_ties_to_open_invoices` passes on normal data. A journal that reverses a receipt breaks the tie (BUG-009). |
| Stock quantity = sum of movements = invoice quantities | ⚠️ Pass, with one exception | Holds for quantities up to 4 decimals. Pack sizes that produce more decimals differ slightly (BUG-010). |
| Multi-currency | N/A | rupees only |
| Audit trail records who, what and when for every financial change | ⚠️ Partial | `test_every_posting_is_in_the_audit_trail` passes, but "who" is never shown (BUG-006) |

## 4. Confirmed bugs

Ordered by severity. Every bug below was reproduced; the evidence line names the test or command.

### BUG-001: VAT drafts can't be edited
- **Severity:** High. A shopkeeper who saves a VAT invoice as a draft can never change it. Any edit is lost with an error, and the only way out is to abandon the draft and start again.
- **Feature / tier:** VAT / P0
- **Steps to reproduce:**
  1. Settings → mark the company as VAT registered.
  2. New sale → add a product, price 1000, tick **Add 13% VAT** → **Save draft**.
  3. Click **Edit draft**, change the price to 1200 → **Save changes**.
- **Expected:** the draft saves with total Rs. 1,356.00.
- **Actual:** the alert "Tax draft editing is disabled pending verification" appears and nothing is saved.
- **Evidence:**
  - `tests/test_qa_audit.py::test_bug_001_vat_draft_can_be_edited`: PATCH returns 403.
  - `e2e/qa-audit.spec.ts`: the browser run shows the alert text in the page snapshot.
- **Root cause:** [api/main.py:532](api/main.py#L532) still blocks any line with a `tax_rate`. That rule predates internal VAT. The VAT work moved create and post to `check_vat()` but missed this third path. **This bug comes from the VAT work on this branch.**
- **Suggested fix:** replace the check with `a.check_vat(db.get(m.Tenant, user.tenant_id), value, settings.tax_billing_enabled)`, the same rule used on create and post.

### BUG-003: The overview and customer statements get slow as open invoices grow
- **Severity:** High. These are the screens a shop opens many times a day.
- **Feature / tier:** Dashboard and statements / P1 (performance)
- **Steps to reproduce:** create one customer with N unpaid invoices, then time `GET /reports/summary` and `GET /contacts/{id}/statement`.
- **Expected:** roughly the same time whatever N is.
- **Actual** (local machine, timing script in section 6):

  | Open invoices | SQLite summary | SQLite statement | Postgres summary | Postgres statement |
  |---|---|---|---|---|
  | 100 | 135 ms | 233 ms | 606 ms | 1,102 ms |
  | 500 | 678 ms | 1,205 ms | 2,059 ms | 5,532 ms |
  | 1,500 | 4,665 ms | 9,842 ms | 6,188 ms | 14,354 ms |

  On Postgres, the production database, a customer statement takes over 5 seconds at 500 open invoices. The summary's query count goes from 22 at 5 invoices to 92 at 40.
- **Evidence:** `test_report_query_count_does_not_grow_with_invoices` (xfail), plus the timings above.
- **Root cause:**
  - [reports.py:55-67](api/reports.py#L55-L67): `aging()` calls `outstanding()` once per invoice, and each call runs 2–3 queries. It also calls `db.get(Contact)` per row.
  - [main.py:427-435](api/main.py#L427-L435): the statement runs one allocation query per receipt, loads **every ledger line of the whole company** and filters it in Python, serializes every document (which runs `outstanding()` again), then runs a full `aging()`.
- **Suggested fix:** compute allocated and returned totals for all invoices in two grouped queries, keyed by document id. Filter the statement's ledger query by `contact_id` in SQL.

### BUG-002: No way to refund a customer after a paid sale is returned
- **Severity:** Medium. The books stay correct, but the shop can't record the refund it actually gave.
- **Feature / tier:** Refunds and credit notes / P0
- **Steps to reproduce:**
  1. Credit sale of Rs. 1,500.
  2. Receipt of Rs. 1,500 allocated to it.
  3. Sales return of the full quantity.
  4. Try to record the cash refund.
- **Expected:** a refund document that pays the customer back and clears their balance.
- **Actual:** the customer's balance is −Rs. 1,500 (the shop owes them). The only money-out document is `payment`, and it is refused for a customer: "Select a contact of the correct type for this transaction." The same gap exists for supplier refunds after a paid bill is returned. Only an Accountant can work around it, with a manual journal in Advanced mode. The credit balance also doesn't appear in Collections or aging, which list only invoices with something owing.
- **Evidence:** `test_bug_002_customer_refund_after_paid_return` (xfail).
- **Root cause:** [accounting.py:96-99](api/accounting.py#L96-L99): `payment` is supplier-only and `receipt` is customer-only.
- **Suggested fix:** add a "Refund to customer" action on a returned sale: Dr 1100 (customer), Cr cash/bank. Add the mirror for suppliers.

### BUG-007: The draft's "Estimated total" leaves out VAT
- **Severity:** Medium. The shopkeeper quotes the wrong amount to the customer while the bill is still a draft. What posts is correct.
- **Feature / tier:** VAT / P0
- **Steps to reproduce:**
  1. Settings → mark the company as VAT registered.
  2. New sale → one line, price 1000, tick **Add 13% VAT** → **Save draft**.
  3. Look at the draft page.
- **Expected:** "Estimated total Rs. 1,130.00", the amount it posts at.
- **Actual:** "Estimated total Rs. 1,000.00". After posting, the document shows Rs. 1,130.00.
- **Evidence:** `e2e/qa-audit-ui.spec.ts`, test "BUG-007: a VAT draft shows the total it will post at" (marked `test.fail`).
- **Root cause:** `draftTotal()` at [web/transactions.tsx:146](web/transactions.tsx#L146) sums quantity × price − discount and ignores `tax_rate` and `prices_include_vat`. **This bug comes from the VAT work on this branch.**
- **Suggested fix:** compute the draft total with the same helper the new-sale form uses (`web/vat.ts`), so the form, the draft page and the posted bill agree.

### BUG-008: Screen readers read money amounts as blank
- **Severity:** Medium. Amounts are the main content of almost every screen. A blind shopkeeper using NVDA or VoiceOver hears nothing where the balance is.
- **Feature / tier:** Accessibility / P1
- **Steps to reproduce:** sign in → Overview → inspect the hero figure's accessibility tree (or run axe).
- **Expected:** the node reads "Rs. 12,345.00" (or similar).
- **Actual:** Playwright's `ariaSnapshot()` of `.hero-figure` returns `""`. axe reports `aria-prohibited-attr` (serious) on Overview, Contacts and Inventory.
- **Evidence:** `e2e/qa-audit-ui.spec.ts`, test "BUG-008: screen readers can read money amounts" (marked `test.fail`); the axe scan in the same file lists the rule.
- **Root cause:** [web/charts.tsx:8](web/charts.tsx#L8): the `.money` span puts `aria-label` on a plain `<span>` with no role, which ARIA forbids and browsers ignore, and marks the visible text `aria-hidden`. Both routes to the text are closed.
- **Suggested fix:** drop `aria-hidden` from the inner span and drop the `aria-label` (the visible text already reads correctly), or add `role="img"` if the split paisa display must stay hidden.

### BUG-009: A receipt reversed by a journal still marks the invoice paid
- **Severity:** Medium. Advanced mode only, but it hides money owed: the customer disappears from Collections.
- **Feature / tier:** Payments and allocations / P0
- **Steps to reproduce:**
  1. Sale of Rs. 1,000 to a customer.
  2. Receipt of Rs. 1,000 allocated to it.
  3. The cheque bounces. An accountant posts a journal: Dr 1100 (that customer) 1,000, Cr 1000 cash 1,000.
  4. Open the customer statement, the invoice and Collections.
- **Expected:** all three say the customer owes Rs. 1,000.
- **Actual:** the statement says the customer owes 1000.00; the invoice shows 0.00 outstanding; Collections has 0 rows.
- **Evidence:** `test_receipt_reversed_by_journal_still_counts_as_payment` (xfail), output: `ledger says customer owes 1000.00; invoice outstanding 0.00; collections rows 0`.
- **Root cause:** `outstanding()` subtracts allocation rows, and allocations are separate records that a journal can't undo. There is no "reverse receipt" action that also releases its allocations.
- **Suggested fix:** add a "Reverse receipt" (bounced cheque) action that posts the reversal and releases the allocations together. Optionally warn when a journal touches account 1100 for a contact with allocated receipts.

### BUG-005: Negative amounts in CSV exports become text
- **Severity:** Medium. Exported numbers no longer match the screen as numbers. A month with a loss, or any credit balance, breaks spreadsheet totals.
- **Feature / tier:** Exports / P1
- **Steps to reproduce:** post an Rs. 750 expense and no sales → Reports → Profit and loss → **Export CSV**.
- **Expected:** `Net profit,-750.00`
- **Actual:** `Net profit,'-750.00`. Excel reads it as text.
- **Evidence:** `test_bug_005_negative_amounts_export_as_numbers` (xfail). Also seen in the full dataset as `'-15396468.11`.
- **Root cause:** [main.py:678](api/main.py#L678): the formula-injection guard prefixes `'` to anything that starts with `-` or `+`, including plain numbers.
- **Suggested fix:** skip the prefix when the value parses as a number (`Decimal(v)` succeeds). Keep it for text.

### BUG-004: Extreme amounts cause a server error instead of a message
- **Severity:** Low. It needs absurd numbers. The posting rolls back cleanly and nothing is damaged.
- **Feature / tier:** Invoices / P0 validation
- **Steps to reproduce:** a sale line with quantity 999,999,999 and price Rs. 99,999,999,999. Each value is individually allowed. Then post it.
- **Expected:** a 422 message, for example "Amount too large".
- **Actual (Postgres):** HTTP 500, `NumericValueOutOfRange: numeric field overflow` while writing `documents.total`.
- **Evidence:** `test_largest_allowed_line_posts_or_fails_cleanly`, an expected failure on Postgres. It passes on SQLite, which has no precision limit.
- **Root cause:** [schemas.py:6-7](api/schemas.py#L6-L7) caps quantity and price separately. Their product can exceed `NUMERIC(20,2)`.
- **Suggested fix:** cap the line value and document total, for example at ≤ 10¹⁵, in `post_document`.

### BUG-006: The audit log never says who made a change
- **Severity:** Low. The data is stored but can't be seen.
- **Feature / tier:** Audit trail / P0
- **Steps to reproduce:** create a contact, then `GET /api/v1/audit`.
- **Expected:** each entry names the user, with a timestamp that carries its time zone.
- **Actual:** `{'id': …, 'action': 'contact.created', 'record_id': …, 'details': {}, 'created_at': '2026-12-08T09:41:26.136524'}`. There is no user, and the timestamp has no time zone.
- **Root cause:** [main.py:795](api/main.py#L795): the response omits the stored `user_id`.
- **Suggested fix:** return the user's id and name, and an ISO timestamp with its offset.

### BUG-010: Pack quantities beyond 4 decimals differ between invoice and stock
- **Severity:** Low. Needs unusual pack sizes (for example 0.125 kg sachets sold by the eighth). Differences are in the fifth decimal place.
- **Feature / tier:** Stock / P1
- **Steps to reproduce:** product with pack size 0.125 kg, opening stock 1 kg; sell 0.125 packs.
- **Expected:** invoice quantity 0.015625 kg and stock 0.984375 kg, or both rounded the same way.
- **Actual:** the invoice keeps `0.0156250`; stock shows `0.9844`. 1 − invoice ≠ stock.
- **Evidence:** `test_pack_quantities_beyond_four_decimals_keep_stock_consistent` (xfail).
- **Root cause:** quantity × pack size is stored unrounded on the document payload, while stock columns are `NUMERIC(…,4)`.
- **Suggested fix:** round the converted base quantity to 4 decimals before it is written to the invoice, or refuse conversions that need more.

### BUG-011: The backup filename uses the UTC date
- **Severity:** Low. Confusing, not harmful: a backup taken just after midnight in Nepal is named for the previous day.
- **Feature / tier:** Backup / P1
- **Steps to reproduce:** set the computer clock to 00:30 Nepal time on 9 December 2026 → Settings → Backup → **Download**.
- **Expected:** `Hisaab backup 2026-12-09.xlsx`
- **Actual:** `Hisaab backup 2026-12-08.xlsx`. Between 00:00 and 05:45 Nepal time every backup is named for yesterday.
- **Evidence:** reproduced with a one-off Playwright script (not kept in the repo) that set the browser clock to `2026-12-08T18:45:00Z` (= 00:30 NPT on 9 Dec) with `page.clock.install`; the downloaded file name was as above.
- **Root cause:** [web/backup.tsx:196](web/backup.tsx#L196) builds the name from `new Date().toISOString().slice(0, 10)`, which is UTC.
- **Suggested fix:** use the server's Nepal date (the same "today" the forms already use), or format the local date.

### BUG-012: The dev-server origin is allowed on every deployment
- **Severity:** Low. The session cookie is `SameSite=Strict`, which blocks the obvious attack, but a production server shouldn't trust a localhost origin.
- **Feature / tier:** Security / P1
- **Steps to reproduce:** `POST /api/v1/contacts` with a valid session and the header `Origin: http://localhost:5188`, then again with `Origin: https://evil.test`.
- **Expected:** both refused (403) outside development.
- **Actual:** 201 for the localhost origin, 403 for the other.
- **Evidence:** `test_dev_origin_is_accepted_for_writes` (records current behaviour, so it passes).
- **Root cause:** [main.py:66](api/main.py#L66) always adds `http://localhost:5188` and `http://127.0.0.1:5188` to the allowed origins.
- **Suggested fix:** add them only when the app runs in development mode.

## 5. Suspected issues (not reproduced)

- **Nothing open from round 1.** The round-1 suspicions were all tested in round 2. The reversed-receipt, pack-decimal and dev-origin issues were confirmed (BUG-009, BUG-010, BUG-012). The hidden customer credit balance was folded into BUG-002.
- **axe colour-contrast on the donut chart centre:** **not a bug.** axe flags the centre figure because it computes against the coloured ring behind it. The centre is drawn on a white disc, as the screenshots show, and the text is the normal dark ink used on white elsewhere. The scan filters this result out, with a comment saying why.

## 6. Coverage gaps and new tests

**New files:**
- `tests/test_qa_audit.py`: 57 tests (counting each parameter case).
  - The realistic dataset and every invariant above.
  - Money precision and 10 bad-input cases.
  - Leap day and the fiscal-year boundary: the first expense of FY 2083/84 is `EXP-2083/84-00001`.
  - Future dates, period locks, double-submit, edits to posted records, and mass assignment through PATCH.
  - Isolation between companies, the role sweeps, SQL injection strings, markup in PDFs, and the CSV formula guard.
  - Duplicate e-mail, logout, export consistency, the query-count check, and two Postgres-only concurrency tests.
  - Round 2: receipt reversed by journal, dev origin, pack decimals, bank reconciliation rules, insights without a provider.
  - Bug tests are marked `xfail(strict=True)`. They will fail the run once a bug is fixed, as a reminder to remove the marker.
- `e2e/qa-audit.spec.ts`: BUG-001 in the browser, marked `test.fail`.
- `e2e/qa-audit-ui.spec.ts`: 9 browser tests.
  - BUG-007 and BUG-008 (marked `test.fail`).
  - Server rejection keeps the form, client validation of price and discount, empty discount saves as 0.
  - A draft survives an expired session, offline banner with input kept.
  - Keyboard-only sign-in.
  - axe scan of 11 screens, failing on any serious or critical issue other than BUG-008 and the donut false positive.
  - The axe test needs `@axe-core/playwright`, which was **not** added to `package.json`. It was installed in a scratch folder and passed in by path: `AXE_PATH=file:///…/node_modules/@axe-core/playwright/dist/index.mjs`. Without `AXE_PATH` the scan is skipped. To keep it, add the package as a dev dependency.
- Timing script (not in the repo): `C:\Users\Neev\AppData\Local\Temp\claude\s\944371037674\scratchpad\qa\perf.py`. It takes a database URL, so it ran against both SQLite and the local Postgres.

**Still not tested, and why:**
- **AI insights with a real provider:** needs an outside API key; the audit rules forbid using production keys.
- **Load beyond 1,500 invoices, and concurrent users under load:** BUG-003 already shows the trend; a load test would only add bigger numbers.
- **Screen reader by hand (NVDA/VoiceOver):** checked with axe and accessibility snapshots only.
- **Mobile browsers on real devices:** browser tests ran in desktop Chromium.
- **Time zones:** posting dates come from the Nepal calendar on the server, and nothing in the books records a time of day. The only client-side date found was the backup filename (BUG-011).

**Final test runs (after round 2):**

| Suite | Result |
|---|---|
| pytest, SQLite | 173 passed, 8 skipped (Postgres-only), 6 xfailed (bugs), 1 xpassed (BUG-004 only fails on Postgres) |
| pytest, Postgres | 181 passed, 7 xfailed (bugs). The teardown traceback (`AdminShutdown`) is the fixture force-dropping its throwaway database, not a test failure. |
| Playwright, full run | 42 passed, 1 failed: the axe scan hit Playwright's 30-second default timeout while other tests ran alongside. Its timeout was raised to 120 s. |
| Playwright, `e2e/qa-audit-ui.spec.ts` rerun after that change | 9 passed (1.6 min). BUG-007 and BUG-008 count as passed because they are expected to fail. |

The demo company was set back to "not VAT registered" after the browser tests (checked: `vat_registered: False`).

## 7. Top 5 recommended fixes

1. **BUG-001 and BUG-007:** fix both before the VAT branch merges. Use `check_vat()` in draft PATCH, and compute the draft total with the VAT helper. Both are small, and together they make VAT drafts usable and correct.
2. **BUG-003:** batch the `outstanding()` work in aging and the statement, and filter the statement's ledger query by contact in SQL. On Postgres a statement already takes 5.5 s at 500 open invoices.
3. **BUG-008:** make money amounts readable to screen readers. It's a one-component change in `charts.tsx` and affects every screen.
4. **BUG-009 and BUG-002:** add "Reverse receipt" and "Refund to customer/supplier" actions, so the common real-world corrections don't need manual journals.
5. **BUG-005:** keep negative numbers numeric in CSV exports.

The Low bugs (BUG-004, 006, 010, 011, 012) are each a few lines and can go in one clean-up pass.

## 8. Fixes applied (after the audit)

All 12 bugs are fixed. Each bug test above was failing before its fix and passes now; the expected-failure markers were removed, so the tests now guard against the bugs coming back.

| Bug | Fix | Proved by |
|---|---|---|
| BUG-001 | Draft edits use `check_vat()`, the same rule as create and post. | `test_bug_001_vat_draft_can_be_edited`, `e2e/qa-audit.spec.ts` |
| BUG-002 | Receipts and payments take a `refund` flag. A refund pays a customer back (Dr receivables, Cr cash/bank) or takes money back from a supplier (Dr cash/bank, Cr payables). It is capped at what is owed, Owner/Accountant only, and never set against an invoice. New buttons on returns: **Refund customer** / **Record supplier refund**. | `test_bug_002_…`, `test_supplier_refund_after_paid_bill_is_returned`, `test_refund_rules`, browser test "BUG-002" |
| BUG-003 | Amounts owed are worked out for all documents in two grouped queries (`outstanding_many`). Aging, the statement and document lists use it. The statement reads only that contact's ledger lines. | Summary queries: 14 at 5 open invoices, 14 at 40 (were 22 and 92) |
| BUG-004 | A bill whose value (with VAT) reaches Rs. 10¹⁵ is refused with "This bill is too large to record". | `test_largest_allowed_line_posts_or_fails_cleanly` (now expects 422 on both databases) |
| BUG-005 | The CSV guard leaves anything that parses as a number alone; text starting with `= + - @` is still prefixed. | `test_bug_005_…` |
| BUG-006 | `/audit` returns `user_id`, `user_name` and a UTC timestamp with its offset. The audit screen has a **Who** column. | `test_bug_006_audit_log_names_the_user_with_a_zoned_time` |
| BUG-007 | The draft's estimated total uses the shared VAT helper. | browser test "BUG-007" |
| BUG-008 | `.money` no longer hides its text or carries a forbidden `aria-label`; screen readers read the visible amount. | browser test "BUG-008"; axe no longer reports `aria-prohibited-attr` |
| BUG-009 | A posted receipt or payment can be reversed: **Reverse payment** on its page, or `POST /documents/{id}/reverse`, or a journal linked to it that mirrors it exactly. Allocations of a reversed payment stop counting, so the invoice is due again and shows in Collections. Nothing is deleted. Allocation rows stay immutable. An unlinked manual journal still can't know which invoice it belongs to; the linked reversal is the supported path. | `test_bug_009_…`, `test_reversal_journal_entered_by_hand_also_reopens_the_invoice`, browser test "BUG-009" |
| BUG-010 | Quantity × pack size is rounded to 4 decimals (the stock precision) before it is stored; a conversion that rounds to 0 is refused. | `test_pack_quantities_beyond_four_decimals_keep_stock_consistent` |
| BUG-011 | The backup filename uses the Nepal date (`Asia/Kathmandu`), whatever the computer's zone. | browser test "BUG-011" (clock set to 00:30 NPT on 9 Dec → `Hisaab backup 2026-12-09.xlsx`) |
| BUG-012 | The dev-server origins are trusted only when `APP_URL` is a localhost address. | `test_bug_012_dev_origin_only_for_a_local_install` |

API changes: `DocumentIn.refund`, `DocumentOut.reversed_by`, `POST /api/v1/documents/{id}/reverse`, and `user_id`/`user_name` on audit rows. `openapi.json` and `web/generated/api.ts` were regenerated.

**Test runs after the fixes:**

| Suite | Result |
|---|---|
| pytest, SQLite | 184 passed, 8 skipped (Postgres-only), 0 expected failures |
| pytest, Postgres | 192 passed, 0 expected failures (the teardown `AdminShutdown` traceback is the fixture dropping its database) |
| Playwright, full run with axe | 45 passed (4.0 min); BUG-011 test added after, 1 passed |
| TypeScript (`tsc -b`) | clean |

The axe scan still reports color-contrast inside the donut centre on Overview and Inventory. This is the known false positive described in section 5. Screenshots of the new refund form and the receipt page at 360, 768 and 1440 px are in `shots/fixes/`.
