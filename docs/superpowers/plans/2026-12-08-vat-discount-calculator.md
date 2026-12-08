# VAT and Discount Calculator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Invoices take discounts as % or Rs (per line and whole bill), VAT-registered companies can add 13% VAT (prices with or without VAT), VAT is recorded to Output VAT (2200), and the form shows a breakdown that matches a paper VAT bill to the paisa.

**Architecture:** One pure function, `api/vat.py: split_vat`, works out each line's net and tax from the bill totals (VAT on the taxable total, with the remainder on the largest line). `post_document` calls it before its per-line stock loop for sales and quotations. The gate changes so `tax_rate` 13 is accepted for VAT-registered companies on internal sales and quotations, while `tax_invoice` stays IRD-gated. The form mirrors the same maths in `web/vat.ts` for the live breakdown, and converts % discounts and the bill discount into rupee line discounts when saving.

**Tech Stack:** FastAPI, SQLAlchemy, pytest; React 19, TypeScript, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-08-vat-discount-calculator-design.md`

## Global Constraints

- VAT rates allowed: `0` and `13` only. VAT is allowed only on `sale`, `quotation` and `sale_return` lines, and only when `tenant.vat_registered`. Anything else is 422 with "Turn on 'Company is VAT registered' in Settings to add VAT." (not registered) or "VAT can only be 0% or 13%." (wrong rate) or "VAT applies to sales and quotations only." (wrong kind).
- `tax_invoice=true` keeps the existing 403 gate exactly as today.
- Money is rounded with the existing `money()` helper (2 dp, the codebase's rounding mode). Line nets and taxes must add up exactly to the bill net and tax.
- Ledger unchanged: net → 4000, tax → 2200.
- New strings use `t('English','नेपाली')`. Labels, verbatim: "Discount", "Bill discount", "Add 13% VAT", "Prices include VAT", "Subtotal", "Taxable amount", "VAT 13%", "Total", "Physical VAT bill no.", "VAT collected this month", "Owed to IRD, before VAT on purchases".
- CLAUDE.md applies: screenshots at 360/768/1440, ≥44px taps, visible labels, inline errors, no console errors.

## Review Focus

1. **Converting a VAT quotation to an invoice keeps the VAT and the "prices include VAT" choice.** Otherwise the invoice silently drops VAT (pinned in Task 3).
2. **A sale return of a VAT sale** refunds the VAT proportionally, so 2200 goes back down by the right amount (pinned in Task 1).
3. **A bill mixing VAT and exempt lines** puts VAT only on taxable lines, and the exempt line's tax is 0 (pinned in Task 1).
4. **The bill discount, line discounts and % discounts together never exceed a line's value**, and a discount over 100% shows an inline error rather than a server 422 (pinned in Task 3).
5. **Turning VAT registration off in Settings** hides the VAT controls, and an old VAT draft can no longer post VAT (the server rejects it with the clear message; pinned in Task 1).

---

### Task 1: Server VAT maths, gate, new fields

**Files:**
- Create: `api/vat.py`, `tests/test_vat.py`
- Modify: `api/schemas.py` (`DocumentIn` + 2 fields), `api/accounting.py` (gate in `create_document` ~114-120 and `post_document` ~241; line maths ~288-309), `api/reports.py` (`summary`: `vat_collected`), `api/pdf.py` (VAT bill no., "Prices include 13% VAT" note)
- Regenerate: `openapi.json`, `web/generated/api.ts`

**Interfaces:**
- Produces: `split_vat(amounts: list[Decimal], rates: list[Decimal], inclusive: bool) -> list[tuple[Decimal, Decimal]]`, one `(net, tax)` per line, where `amounts[i]` = qty × price − discount (VAT-inclusive when `inclusive`).
- Produces: `DocumentIn.prices_include_vat: bool = False`, `DocumentIn.vat_bill_number: str = Field("", max_length=40)`, kept in the payload.
- Produces: summary `vat_collected: str`, this period's credits − debits on 2200.

- [ ] **Step 1: Write the failing tests** in `tests/test_vat.py`:
  - `split_vat` unit tests: `([1000],[13],False) → [(1000.00,130.00)]`; `([1130],[13],True) → [(1000.00,130.00)]`; `([999],[13],True)` → net + tax == 999.00 and tax == 999 − money(999×100/113); three lines `[333.33,333.33,333.34]` at 13% exclusive → sum of taxes == money(1000×0.13) == 130.00; mixed `([1000,500],[13,0],False) → [(1000,130),(500,0)]`.
  - API, using the `client`/`trading` fixtures (turn on `vat_registered` with `PUT /api/v1/company` `{"name":"Test Traders","vat_registered":true}`, and give stock first with `opening_stock`):
    - `test_vat_sale_posts_net_and_vat`: a sale of qty 2 × 565 inclusive (`prices_include_vat: true`, `tax_rate: "13"`) → `doc.total == "1130.00"`, `payload.net == "1000.00"`, `payload.tax == "130.00"`; the journal has a 2200 credit of 130.
    - `test_vat_rejected_when_not_registered` → 422 with "VAT registered".
    - `test_vat_rate_must_be_13` (rate 5) → 422.
    - `test_tax_invoice_still_blocked` (`tax_invoice: true`) → 403.
    - `test_vat_return_refunds_vat`: a return of half the VAT sale → 2200 debit of 65.00.
    - `test_vat_bill_number_saved`: `vat_bill_number: "1042"` appears in the posted payload.
    - `test_summary_vat_collected` == "130.00" after the VAT sale.
- [ ] **Step 2: Run them to see them fail.** `.venv/Scripts/python.exe -m pytest tests/test_vat.py -q` → ImportError / 403 / KeyError.
- [ ] **Step 3: Implement.**
  - `split_vat`: taxable indices are those with rate 13. Exclusive: `T = Σ taxable amounts`, `vat = money(T×13/100)`, `tax_i = money(vat×a_i/T)`, remainder added to the largest taxable line, `net_i = a_i`. Inclusive: `G = Σ taxable amounts`, `T = money(G×100/113)`, `net_i = money(T×a_i/G)` with remainder to the largest, `tax_i = a_i − net_i`. Exempt lines get `(a_i, 0)`. Empty taxable set returns every line as `(a_i, 0)`.
  - Gate: replace both existing tax checks with one helper `check_vat(tenant, data, tax_enabled)`. `tax_invoice` keeps the old 403s. A non-zero `tax_rate` follows the Global Constraints rules and **doesn't** need `tax_enabled`.
  - In `post_document`, for non-return kinds with lines, work out `amounts` (`money(item.quantity*unit_price - discount)`, raising the existing 422 if negative) and `split = split_vat(...)` before the loop. Inside the loop, the non-return branch uses `line_net, line_tax = split[i]`. The returns branch is unchanged.
  - `summary`: in the `ledger_rows` loop, `if line.account == "2200": vat += line.credit - line.debit`; return `"vat_collected": str(money(vat))`.
  - PDF: if `vat_bill_number`, add the row "Physical VAT bill no." to the meta block. If `prices_include_vat`, add the note "Prices include 13% VAT." next to the totals. Rename the totals label "Tax" to "VAT 13%".
- [ ] **Step 4: Run the tests to see them pass**, then the whole suite: `.venv/Scripts/python.exe -m pytest -q` → all pass (112 + new).
- [ ] **Step 5: Regenerate the types.** Restart the dev API if it doesn't reload (it didn't last time), then `npm run api:types`; the diff shows `prices_include_vat` and `vat_bill_number`.

### Task 2: Shared form maths (`web/vat.ts`)

**Files:**
- Create: `web/vat.ts`
- Modify: `web/api.ts` (`Summary.vat_collected: string`)

**Interfaces:**
- Produces: `lineDiscount(qty: number, price: number, mode: 'rs'|'pct', value: number): number` (rupees, 2 dp).
- Produces: `spreadBillDiscount(lineAmounts: number[], total: number): number[]`, proportional, remainder on the largest, 2 dp.
- Produces: `breakdown(lines: {amount:number; rate:number}[], inclusive: boolean): {subtotal:number; discount:number; taxable:number; vat:number; total:number}`, the same algorithm as `split_vat`. `subtotal` and `discount` are filled in by the caller, which passes amounts after discount and adds the gross figures.
- Note: JS money is integer paisa internally (`Math.round(x*100)`) to match the server's 2-dp results.

- [ ] **Step 1:** Implement the three functions in paisa integers.
- [ ] **Step 2: Check them against the server.** Write a throwaway `node` script (in the scratchpad, not the repo) running the five `split_vat` cases from Task 1 through `breakdown`; the outputs are identical. Record the result in the ledger.

### Task 3: Invoice form controls and breakdown

**Files:**
- Modify: `web/transactions.tsx` (the `Line` type; draft defaults; the line discount field; submit mapping, which strips draft-only keys next to `size`, `size_text`, `price_manual`; the `editor-total` block; quotation→invoice conversion copying), `web/style.css`
- Test: `e2e/vat-discount.spec.ts`

**Interfaces:**
- Consumes: Task 2 functions, `me.company.vat_registered`, `DocumentIn.prices_include_vat` and `vat_bill_number`.
- Draft-only keys: `Line.discount_mode: 'rs'|'pct'`, `Line.discount_pct: string`, `Draft.bill_discount_mode: 'rs'|'pct'`, `Draft.bill_discount: string`. Sent keys: `Draft.prices_include_vat: boolean`, `Draft.vat_bill_number: string`.

- [ ] **Step 1: Write the failing browser test** `e2e/vat-discount.spec.ts` (log in as in `accounting-style.spec.ts`; `beforeEach` PUTs `/api/v1/company` with the current company fields plus `vat_registered: true`; `afterEach` sets it back to false):
  - `percent discount shows rupees`: a new sale, Basmati qty 2, price 1500, discount mode % with 10 → the text "Rs 300.00" shows under the field; the Total breakdown shows 2,700.00.
  - `bill discount spreads across lines`: two lines of 1000 and 3000, bill discount 10% → Discount row 400.00; saved payload line discounts are 100 and 300.
  - `inclusive VAT matches the paper bill`: qty 1 at 1130, "Add 13% VAT" on, "Prices include VAT" on → Taxable 1,000.00, VAT 13% 130.00, Total 1,130.00; after posting, the API document has `net` 1000.00 and `tax` 130.00.
  - `exempt line has no VAT`: VAT on, line 2's VAT unticked → the VAT row = 13% of line 1 only.
  - `discount over 100% is caught`: % 150 → an inline error "Discount can't be more than 100%", and Save draft is disabled.
  - `non-VAT company sees no VAT`: set `vat_registered:false` → the "Add 13% VAT" checkbox count is 0.
  - `quotation with VAT converts with VAT`: a quotation with VAT and inclusive pricing → Convert to invoice → "Add 13% VAT" and "Prices include VAT" are both checked.
- [ ] **Step 2: Run it to see it fail.** `npx playwright test e2e/vat-discount.spec.ts` → all fail.
- [ ] **Step 3: Implement.**
  - The line Discount becomes a field with a ≥44px **% / Rs** toggle next to it. In % mode, `discount_pct` keeps the typed value and `discount` is worked out with `lineDiscount`; the rupee amount shows under the field ("= Rs 300.00").
  - Below the lines: "Bill discount" with the same toggle.
  - For VAT-registered companies only, two checkboxes: "Add 13% VAT" (sets every line's `tax_rate` to '13' or '0'; new lines inherit it) and "Prices include VAT" (shown only when VAT is on). When VAT is on, each line shows a "VAT" checkbox.
  - Replace the "Estimated net total" block with the breakdown rows (Subtotal, Discount, Taxable amount and VAT 13% only when VAT is on, Total), using `breakdown`.
  - "Physical VAT bill no." text field (maxLength 40), sale only, VAT-registered only.
  - Submit: final line discount = own discount + `spreadBillDiscount` share; strip the draft-only keys; send `prices_include_vat` and `vat_bill_number`.
  - Errors: % > 100, or a total discount above the line or bill value → inline error under the field, and Save draft disabled.
  - Conversion: when copying a quotation's lines, carry each line's `tax_rate` and the quotation's `prices_include_vat`.
- [ ] **Step 4: Run the browser test to see it pass**, then the whole e2e suite → all pass.

### Task 4: VAT collected on simple Accounting; bill no. on the document view

**Files:**
- Modify: `web/money-flow.tsx` (a 4th tile when `me.company.vat_registered`), `web/transactions.tsx` (the document view meta, next to "Made from quotation": "Physical VAT bill no. {n}"), `web/style.css` (`.metric-row.four` if one doesn't exist)

- [ ] **Step 1:** Add the expectations to `e2e/vat-discount.spec.ts`: after the inclusive VAT sale, `/accounting` shows "VAT collected this month" with the note "Owed to IRD, before VAT on purchases"; the sale's document page shows "Physical VAT bill no. 1042" when it was entered. Run → fail.
- [ ] **Step 2:** Implement. Run → pass.

### Task 5: Whole-feature check (CLAUDE.md Section 4)

- [ ] `pytest -q`, `npm run build`, `npx playwright test` → all pass.
- [ ] Screenshots at 360/768/1440 of a new sale with VAT on and both discounts filled in, the posted sale, and simple Accounting with the VAT tile. Look at every one.
- [ ] `node scripts/contrast-audit.mjs http://127.0.0.1:5188` → "All screens pass".
- [ ] Self-review the whole diff. Report honestly, including the rulings.
