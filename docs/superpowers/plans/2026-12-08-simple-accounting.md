# Simple Accounting by Default — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Accounting simple by default for retailers (cash in drawer, QR & cheque received, expenses, plain money in/out list), put every accountant feature behind a company-wide "Advanced accounting" setting, give sales a one-tap "Paid by" choice, and fix the Jobs empty-state padding and the floating footer.

**Architecture:** One new company column, `tenants.advanced_accounting` (migration 010), set through its own small endpoint so the existing Company form can never overwrite it. `/me` exposes it. The frontend reads `me.company.advanced_accounting` to pick the simple or advanced Accounting view and to hide advanced reports. The report summary gains this period's QR/bank inflow and outflow totals. No ledger or API-contract change for documents.

**Tech Stack:** FastAPI + SQLAlchemy + Alembic (Python), pytest; React 19 + TanStack Query + Vite (TypeScript), Playwright.

**Spec:** `docs/superpowers/specs/2026-12-08-simple-accounting-design.md`

## Global Constraints

- Default is simple: `advanced_accounting` defaults to `false` for new **and existing** companies (`server_default` false).
- Only the Owner can change the setting. It's a display choice, not a permission: don't block any API route on it.
- Simple mode must not show debit/credit, account codes (1000/1010/…), "journal", "ledger", "reconciliation", or a "bank balance".
- Every new user-facing string uses the existing `t('English','नेपाली')` helper with a real Nepali translation.
- Sale payment mapping (API unchanged): Cash → `cash_sale:true, account:'1000'`; QR or cheque → `cash_sale:true, account:'1010'`; Not paid yet → `cash_sale:false`.
- Labels, verbatim: "Accounting style", "Simple (recommended)", "Advanced", "Cash in drawer", "QR & cheque", "Spent this month", "Money in and out", "Paid by", "QR or cheque", "Not paid yet", "QR, bank or cheque", "QR, bank & cheque", "From payments recorded in Hisaab".
- Follow CLAUDE.md: screenshots at 360/768/1440, the Section 2 audit, no console errors, AA contrast, 44px tap targets.

## Review Focus

1. **Saving the Company details form keeps Advanced on.** The form PUTs every `CompanyIn` field. The setting must survive it (pinned by `test_company_save_keeps_accounting_style`, Task 1).
2. **Non-owners can't flip the setting** (Accountant/Staff → 403), but everyone sees the mode the Owner picked (pinned in Task 1).
3. **A cash↔bank transfer or a refund out of the bank** shows as a negative QR/cheque row and is counted in `bank_paid`, not `bank_received` (pinned in Task 1 and Task 3).
4. **Switching Advanced off while on `/accounting?tab=bank` or `/reports?tab=trial`** must fall back to the simple view or the first report, not a blank panel (pinned in Task 3).
5. **Editing an old sale that was saved with `cash_sale:true, account:'1010'`** must open with "QR or cheque" selected, not Cash (pinned in Task 4).

---

### Task 1: Company setting, endpoint, and QR/bank totals (backend)

**Files:**
- Create: `migrations/versions/010_accounting_style.py`
- Modify: `api/models.py` (Tenant), `api/schemas.py` (new `AccountingStyleIn`), `api/main.py` (`user_info` company dict at line ~158; new route next to `PUT /api/v1/company` at ~287), `api/reports.py` (`summary`, ~line 70)
- Regenerate: `openapi.json`, `web/generated/api.ts` (`npm run api:types`)
- Test: `tests/test_accounting_style.py`

**Interfaces:**
- Produces: `PUT /api/v1/company/accounting-style` body `{"advanced": bool}` → returns the same `user_info` payload as `/me`. Owner only.
- Produces: `/me` → `company.advanced_accounting: bool`.
- Produces: `GET /api/v1/reports/summary` adds `bank_received: str` and `bank_paid: str`, the period's (default: this month) total debits and credits on account `1010`, as money strings.

- [ ] **Step 1: Write the failing tests** in `tests/test_accounting_style.py` (use the `client`/`trading` fixtures and `post_doc` from `tests/conftest.py`):
  - `test_new_company_is_simple`: `client.get('/api/v1/me').json()['company']['advanced_accounting'] is False`.
  - `test_owner_turns_advanced_on_and_off`: PUT `{"advanced": true}` → 200 and the body's `company.advanced_accounting is True`; `/me` agrees; PUT false → False.
  - `test_company_save_keeps_accounting_style`: turn advanced on, then `PUT /api/v1/company` with `{"name":"Himal Traders"}`, then `/me` still has `advanced_accounting is True`.
  - `test_staff_cannot_change_accounting_style`: create a Staff user the way `tests/test_team.py` does, sign in as them, PUT → 403.
  - `test_summary_reports_bank_in_and_out`: post a `receipt` of 5000 into `account:'1010'` against the customer and an `expense` of 1200 from `account:'1010'`; `summary['bank_received'] == '5000.00'` and `summary['bank_paid'] == '1200.00'`.
- [ ] **Step 2: Run them to see them fail.** `.venv/Scripts/python.exe -m pytest tests/test_accounting_style.py -q` → fails (KeyError / 404).
- [ ] **Step 3: Implement.**
  - `Tenant.advanced_accounting: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa.false())`.
  - Migration `010` (`revision="010"`, `down_revision="009"`): add the column only if it's missing (same guard style as `009_product_pricing.py`), `server_default=sa.false()`, `nullable=False`; downgrade drops it.
  - `AccountingStyleIn(Input): advanced: bool`. **Don't** add the field to `CompanyIn`.
  - Route: `require(user, {"Owner"})`, `tenant_lock`, set the field, `a.audit(db, user, "company.accounting_style", tenant.id)`, return `user_info(db, user)`.
  - Add `"advanced_accounting": company.advanced_accounting` to the `/me` company dict.
  - In `summary`, inside the existing `ledger_rows` loop, add up `line.debit`/`line.credit` for `line.account == "1010"` into `bank_in`/`bank_out` and return them as `bank_received`/`bank_paid` via `money()`.
- [ ] **Step 4: Run the tests to see them pass**, then the whole suite: `.venv/Scripts/python.exe -m pytest -q` → all pass. Run `.venv/Scripts/python.exe -m alembic upgrade head`; `alembic current` → `010 (head)`.
- [ ] **Step 5: Regenerate the types.** `npm run api:types`; `git diff --stat openapi.json web/generated/api.ts` shows the new route and fields.
- [ ] **Step 6: Checkpoint** (commit when the user has agreed to commits; see the handoff).

### Task 2: "Accounting style" in Settings

**Files:**
- Modify: `web/api.ts` (`Me.company` gains `advanced_accounting: boolean`; `Summary` gains `bank_received: string; bank_paid: string`), `web/context.tsx` (export `useAdvanced(): boolean` → `useApp().me.company.advanced_accounting === true`), `web/settings.tsx` (`Company()` at line 52), `web/style.css`

**Interfaces:**
- Consumes: the Task 1 endpoint and the `/me` field.
- Produces: `useAdvanced()` from `web/context.tsx`, used by Tasks 3 and 4.

- [ ] **Step 1: Add a separate panel** at the top of `Company()`, *outside* the details `<form>`: heading "Accounting style", and a two-option radio group (`role="radiogroup"`, real `<input type="radio">`, each option a ≥44px tall card with a label and a one-line description, exactly as the spec words them). Choosing an option immediately PUTs `/company/accounting-style` and on success `cache.setQueryData(['me'], data)`. Show busy, `<ErrorNotice>` on error, and `<Success>` "Accounting style saved." Disable the radios while it's saving.
- [ ] **Step 2: Verify in the browser** (demo owner): switch to Advanced and reload, and Advanced stays selected. Save the Company details form, and the style stays Advanced. Switch back to Simple.
- [ ] **Step 3: Checkpoint.**

### Task 3: Simple Accounting page and advanced gating

**Files:**
- Create: `web/money-flow.tsx`, the simple view, `export default function MoneyFlow()`
- Modify: `web/accounting.tsx` (the default export renders `<MoneyFlow/>` when `!useAdvanced()`, else the current page unchanged), `web/reports.tsx` (filter `'balance'` and `'trial'` out of the tab list when `!useAdvanced()`; an unknown or hidden `tab` falls back to `'profit'`), `web/style.css`

**Interfaces:**
- Consumes: `useAdvanced()`, `Summary.bank_received`, `Summary.bank_paid`, `Summary.cash_in_hand`, `Summary.expenses`, `Summary.checks`, and `GET /journals` (type `Journal` in `accounting.tsx`; export it from there).

- [ ] **Step 1: Write the movement mapping** in `money-flow.tsx`: `toMovements(journals: Journal[]): {id:string; documentId:string; date:string; description:string; method:'cash'|'qr'; amount:number}[]`. That's one row per ledger line on `1000` (`'cash'`) or `1010` (`'qr'`), `amount = debit − credit`, newest first. A transfer gives two rows, which is expected.
- [ ] **Step 2: Build the view** following the spec's wireframe:
  - Heading "Accounting", the description "Money in and out of your shop.", and the action "Record expense" → `/new/expense` (roles Owner/Accountant, same rule as today).
  - Three tiles in the existing `.metric-row three` style: Cash in drawer = `cash_in_hand` with "Should match your till when you count it". QR & cheque = `bank_received` with "received this month", plus the small lines "Rs {bank_paid} paid out" and "From payments recorded in Hisaab". Spent this month = `expenses`.
  - If `checks.journal_balanced && checks.inventory_reconciled` is false, show a warning `.notice` saying "Your books need a check. Ask your accountant, or turn on Advanced accounting in Settings to review." Otherwise show nothing about integrity.
  - "Money in and out" panel with filter buttons All / Cash / QR & cheque (`aria-pressed`). Each row shows the date, the description, a method label ("Cash" / "QR or cheque"), and the signed amount (green "+" in, ink "−" out). The whole row is a link to `/documents/{documentId}`. Show 50 rows with "Show more" (the same limit style as the journal list).
  - Use the existing `<QueryState>` for loading and error states. Empty state: title "Nothing recorded yet", description "Sales and expenses you record appear here."
- [ ] **Step 3: Gate the advanced page.** With simple mode on, `/accounting?tab=bank` (or any `tab`) renders `MoneyFlow`, and `/reports?tab=trial` shows Profit & loss.
- [ ] **Step 4: Verify in the browser** in both modes: the simple view has no "Debit", "Credit", "Journal", "1000" or "1010" text (`page.getByText` count 0), and advanced looks the same as before. Switch modes while on `?tab=bank` and while on `/reports?tab=trial`; both fall back without a blank panel. A cash→bank transfer shows one "+" QR row and one "−" Cash row.
- [ ] **Step 5: Checkpoint.**

### Task 4: "Paid by" on sales, plainer payment labels

**Files:**
- Modify: `web/transactions.tsx` (the sale `cash_sale` checkbox; the `'Cash or bank'` select on receipt/payment/expense), `web/overview.tsx` (the `'Bank accounts'` figure), `web/style.css`

**Interfaces:**
- Consumes: the existing draft fields `cash_sale: boolean` and `account: '1000'|'1010'`.

- [ ] **Step 1: Replace the checkbox** with a `fieldset` and legend "Paid by", containing three radio buttons styled as a segmented control (each ≥44px): Cash / QR or cheque / Not paid yet. The selected one is worked out from the draft (`!cash_sale` → Not paid yet; `account==='1010'` → QR or cheque; else Cash), and choosing one sets both fields using the mapping in Global Constraints. The default for a new sale is unchanged in data terms. Keep the walk-in rules exactly as they are today; if walk-in forces payment, hide "Not paid yet" the same way the current checkbox is constrained.
- [ ] **Step 2: Relabel** the select options to "Cash" / "QR, bank or cheque" and the label to "Paid with" / "Paid from" (receipt / payment & expense). On Overview, rename "Bank accounts" to "QR, bank & cheque", with the hint "From payments recorded in Hisaab".
- [ ] **Step 3: Update `e2e/workflows.spec.ts`** wherever it ticks "Fully paid in cash at the time of sale" (search for it) to click the "Cash" radio in the "Paid by" group.
- [ ] **Step 4: Verify in the browser.** Post a sale with "QR or cheque", and the simple Accounting QR tile goes up by that amount while Cash in drawer doesn't change. Reopen that sale's draft copy or edit, and "QR or cheque" is selected. A "Not paid yet" sale appears under "To collect" on Overview.
- [ ] **Step 5: Checkpoint.**

### Task 5: Jobs empty-state padding and pinned footer

**Files:**
- Modify: `web/jobs.tsx` (the "No jobs yet" block), `web/style.css` (`.empty-jobs` ~line 1088, `.main-shell` line 89, `.app-footer` line 130)

- [ ] **Step 1: Pad the empty state.** Give the Jobs empty block the shared panel padding (`var(--space-panel)`) and a gap between the title and the text, keeping it left-aligned as now. Put "Start tracking as a job" in curly quotes, and add a "Go to Sales" link button so the next step is one tap away.
- [ ] **Step 2: Pin the footer.** `.main-shell { display:flex; flex-direction:column; min-height:100vh }`, the main content `flex:1`, `.app-footer { margin-top:auto }`. Check that the print styles and the mobile drawer still work.
- [ ] **Step 3: Verify** at 360/768/1440: on the empty Jobs page the footer sits at the bottom of the viewport, and on long pages it follows the content.
- [ ] **Step 4: Checkpoint.**

### Task 6: Whole-feature check (CLAUDE.md Section 4)

- [ ] **Step 1:** `.venv/Scripts/python.exe -m pytest -q` → all pass; `npm run build` → no type errors.
- [ ] **Step 2:** `npx playwright test` → all pass. In `e2e/roles.spec.ts`, also check that `/accounting` renders an `h1` for every role in simple mode.
- [ ] **Step 3:** Take full-page screenshots at 360/768/1440 of the simple Accounting page, advanced Accounting, Settings → Company, the new sale form, and the empty Jobs page. Look at each one.
- [ ] **Step 4:** Run the Section 2 audit and `npx @axe-core/cli http://127.0.0.1:5188/accounting` (signed in through Playwright if axe can't sign in itself). Fix serious and critical issues, take the screenshots again, and repeat until a full pass finds nothing.
- [ ] **Step 5:** Report honestly: what changed, which checks ran and what they found, and what's still not right.
