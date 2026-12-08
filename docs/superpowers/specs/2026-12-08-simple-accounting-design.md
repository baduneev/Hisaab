# Simple accounting by default, advanced as a setting

Date: 2026-12-08

## Why

Hisaab is aimed at middle-sized retailers in Nepal. The Accounting page talks like an
accountant: journal entries, debit/credit, trial balance, a bank balance, and a bank
reconciliation screen where you paste in a CSV and match lines by hand. Shop owners don't
understand it or need it. The bank balance confuses them most, because Hisaab isn't
connected to the bank. The figure is only the total of payments someone marked as "bank".

A second problem: a sale today only offers "Fully paid in cash at the time of sale". A QR
(Fonepay/eSewa) or cheque sale either inflates "Cash in hand" or shows up as money the
customer still owes. Either way, the dashboard figures a retailer cares about come out wrong.

## Goals

- Simple accounting is the default for every company. It shows what a retailer uses: cash in
  the drawer, money received by QR/cheque, expenses, and money moving in and out, in plain
  words with no debit/credit.
- QR and cheque payments are still visible in simple mode (the user asked for this). They're
  labelled for what they are, not as "bank balance".
- A company-wide **Advanced accounting** setting brings back every current accountant feature
  for bigger firms.
- Recording how a sale was paid takes one tap, with Cash, QR/cheque and "Not paid yet" (udharo)
  as the choices.
- Fix the cramped "No jobs yet" message and keep the footer at the bottom of short pages.

## Non-goals

- No live bank or QR-provider integration.
- No change to the double-entry engine or the database ledger. Simple mode is a different
  view of the same books.
- Advanced mode isn't a permission. Hiding links is a display choice, and roles still decide
  who may post what.

## Anti-goals (a failure even if it works)

- A simple-mode figure that a shop owner reads as their real bank balance.
- Any debit/credit, account codes (1000, 1010), "journal" or "reconciliation" wording in
  simple mode.
- Losing data or features when a firm switches modes in either direction.

## Approaches considered

1. **Hide bank completely in simple mode.** Rejected: QR and cheque money would be counted as
   cash or as unpaid, so the cash and "to collect" figures would be wrong.
2. **Keep bank, but drop reconciliation and debit/credit from the default view; relabel bank
   as QR/cheque money received** *(chosen; user agreed and asked to keep QR/cheque visible)*.
3. **Separate simple app or route.** Rejected: two pages to maintain for the same data.

## The design

### The setting

- New `advanced_accounting` boolean on the company (`tenants`), default `false`. Migration 010.
  Returned in `/me` under `company`. It's changed through its own endpoint
  (`PUT /api/v1/company/accounting-style`), because the Company details form overwrites every
  company field and would otherwise reset it.
- Settings → Company: an "Accounting style" choice, editable by the Owner only.
  - **Simple (recommended)**: "Cash, QR payments, expenses and who owes what. Best for shops."
  - **Advanced**: "Adds journal entries, bank balance and reconciliation, trial balance and
    balance sheet. For firms with an accountant."
- It applies to everyone in the company, on every device.

### Simple Accounting page (default)

```
Accounting
Money in and out of your shop.                         [ + Record expense ]

┌ Cash in drawer ─────┬ QR & cheque ─────────────┬ Spent this month ───┐
│ Rs 1,96,750         │ Rs 48,200 received        │ Rs 22,400           │
│ Should match your   │ this month                │ Rent, salaries,     │
│ till when you count │ From payments recorded    │ other expenses      │
│                     │ in Hisaab                 │                     │
└─────────────────────┴───────────────────────────┴─────────────────────┘

Money in and out          [ All ] [ Cash ] [ QR & cheque ]
06 Dec  Sale INV-2083/84-00058 · Ram Traders     Cash        + Rs 3,850
06 Dec  Rent for Mangsir                          QR/cheque   − Rs 15,000
...                                    (each row opens its document)
```

- The tiles come from existing data: cash = the cash balance; QR & cheque = this month's
  inflows to the bank account (outflows go in a small second line); spent = this month's
  posted expenses.
- The "Book integrity" tile is hidden. If the books are ever out of balance, a warning notice
  appears in its place.
- The list is the cash & bank movements as plain rows: date, what it was, Cash or QR/cheque,
  and a signed amount. No account table.
- Empty state: "Nothing recorded yet. Sales and expenses you record appear here."

### Advanced mode

The current Accounting page, unchanged: New journal, the three summary figures with Book
integrity, the Journal entries / Cash & bank ledger / Bank reconciliation tabs, the
debit/credit detail, and the Opening balances and Trial balance buttons.

Reports: **Trial balance** and **Balance sheet** appear only in advanced mode. Profit & loss,
cash flow, receivables, payables, inventory valuation and product margins stay in both modes.

### Recording payments (both modes)

- Sale form: replace the cash checkbox with a three-way choice:
  `Paid by: [Cash] [QR or cheque] [Not paid yet]`. Default: Cash.
  - Cash → `cash_sale=true, account=1000`; QR or cheque → `cash_sale=true, account=1010`;
    Not paid yet → `cash_sale=false`. The API doesn't change.
- Receipt, payment and expense forms: the "Cash or bank" select reads
  **Cash** / **QR, bank or cheque**.
- Overview: the "Bank accounts" figure is renamed **QR, bank & cheque**, with the hint
  "From payments recorded in Hisaab".

### Small fixes

- Jobs "No jobs yet": give it proper padding inside its white panel, and reuse the shared
  empty-state look where possible.
- Footer: the main column fills at least the screen height and the footer sits at its bottom,
  so it doesn't float halfway up a short page.

## Left to the builder

- Exact month boundaries for "this month" (follow how Overview already counts the current
  period).
- Whether the movement list needs paging (match the current journal list).
- Updating Playwright tests that use journals or reconciliation: switch the demo company to
  advanced mode in those tests first.
- Nepali translations for every new string, in the existing `t(en, ne)` style.
- Screenshots at 360/768/1440 and the CLAUDE.md audit before calling it done.
