# Warehouse books: every record, balance and report follows a warehouse

Date: 2026-12-08. Status: proposed, waiting for approval.

## Why

Businesses using Hisaab run more than one shop or store (the demo has Kathmandu and Pokhara).
Sales and warehouse staff work in one place; the owner wants to look at one place or all of
them. Today only stock is split by warehouse. Cash, bank, who owes what, profit and every list
are one pile for the whole company, so the owner can't tell how Pokhara is doing and staff see
each other's work.

Success: the owner switches "Viewing" from All to Pokhara and every screen (Overview, lists,
Inventory, cash drawer, bank, reports, Excel backup) shows Pokhara only. A Pokhara staff member
only ever sees and records Pokhara.

## Goals

1. Every posted accounting entry line belongs to exactly one warehouse.
2. Each warehouse's books balance on their own; added together they equal today's company books.
3. Owner and Accountant: a "Viewing" switcher (All warehouses, or one) in the top bar.
4. Sales and Warehouse staff: the owner assigns their warehouse; they are held to it by the server.
5. Cash drawer and bank balance per warehouse, and a form to move money between warehouses.

## Non-goals

- Separate VAT returns or PAN per warehouse (the company stays the tax entity).
- Per-warehouse permissions for Owner/Accountant (they always see everything).
- Separate customer or product lists per warehouse: contacts and products stay shared.
- Separate document numbering per warehouse (INV-2083/84-00025 stays company-wide).

## Anti-goals (would be a failure even if it works)

- "All warehouses" totals that differ from the sum of the warehouses.
- A warehouse whose trial balance or balance sheet doesn't balance.
- Staff seeing another warehouse's figures through any screen, search, report, PDF or export.
- Losing or reshuffling history: every existing figure for the company must stay the same in "All".

## Approaches considered

- **A. Warehouse on every ledger line (chosen by the user).** One rule for everything: filter
  lines by warehouse. Reports, balances and the balance sheet work per warehouse automatically.
- B. Separate cash and bank accounts per warehouse. Solves cash only; P&L, receivables and lists
  would still need A's filter, and the chart of accounts grows with every warehouse.

## Design

### Data

- `ledger_lines.warehouse_id` (required after migration). Set by posting from the document's
  warehouse; lines of a two-warehouse document (transfer, cash move) carry their own side.
- `users.warehouse_id` (nullable): the assigned warehouse for Sales, Warehouse and Viewer staff.
  Null means "all warehouses", today's behaviour, for any role.
- `documents.warehouse_id` becomes required for every kind except quotation and purchase order,
  which already carry one when they have lines. Receipts, payments, expenses, journals and
  opening balances get one too.
- New account `1900 Between warehouses` (asset). Hidden in the Simple accounting style.
  Its company-wide total is always zero.

### Posting rules

- Single-warehouse documents: all lines take `doc.warehouse_id`. Each journal must balance.
- Stock transfer A→B at cost X: A: Cr 1200 Inventory X, Dr 1900 X; B: Dr 1200 X, Cr 1900 X.
  Today a transfer posts no journal; it will post this one.
- New kind `cash_transfer` ("Move money between warehouses", prefix MV): from warehouse and
  account (cash or bank) to warehouse and account, amount. A: Cr from-account, Dr 1900;
  B: Dr to-account, Cr 1900. Also allows cash → bank inside one warehouse (a deposit, no 1900).
- Every journal must balance within each warehouse (server check at posting, like today's
  balance check).
- Receipts and payments take the warehouse of the invoice/bill they settle. An unallocated one
  takes the form's warehouse. Allocating an advance to an invoice in another warehouse is refused:
  "This advance was received in Pokhara warehouse. Move it with Move money between warehouses,
  or allocate it to a Pokhara invoice." (Keeps each warehouse's receivables honest.)
- Returns take the original document's warehouse. Refunds take the return's.
- Advanced journal entries: each line picks a warehouse (default: the form's).

### Who sees what

- Owner/Accountant: `Viewing` switcher in the top bar, stored per user in the browser
  (`hisaab.warehouse`), sent as `?warehouse=<id>` (empty = All). New records made while viewing
  one warehouse default to it; while viewing All, forms that need a warehouse ask for it.
- Staff with an assigned warehouse: no switcher, the warehouse name shows instead. The server
  ignores any `warehouse` parameter they send and uses their own; posting, editing, PDFs and
  lookups of another warehouse's documents return 404, like another company's.
- Team & roles: a "Works in" select per member (All warehouses, or one), owner only.

### What follows the selected warehouse

Filtered: Overview (all cards, cash and bank included), Sales, Purchases, Jobs, Accounting
(money in and out, cash drawer, bank), Inventory and stock, all reports (P&L, cash flow, trial
balance, balance sheet, aging, inventory valuation, product margins, VAT summary), contact
statements and balances (a customer's balance shows what they owe this warehouse), search,
Insights, the Excel backup (file name gets the warehouse: "Hisaab backup - Co - Pokhara - date").
Not filtered: contacts and products lists themselves, company settings, team, audit history
(Owner only, whole company).

### Stock transfer form

"From warehouse" = the user's warehouse (fixed for staff, defaults to the switcher for owners);
"To warehouse" lists the others. A transfer shows in both warehouses' lists.

### Migration of existing data

- Existing ledger lines take their document's warehouse; documents without one (receipts,
  payments, expenses, journals, opening balances) get the warehouse of the invoice/bill they
  settle where there is one, otherwise the company's first warehouse.
- Existing transfers get their missing inventory journal posted (value = the moved stock value
  recorded in stock_movements), so per-warehouse inventory matches per-warehouse stock.
- Check after migrating: company totals per account unchanged; every warehouse balances.
- Shown once to the owner: "Older payments and expenses that didn't say where they happened were
  put in Kathmandu warehouse. You can move money with Move money between warehouses."

### Warehouses with history

A warehouse that has entries can't be deleted (there is no delete today; keep it that way).

## Constraints

- SQLite and PostgreSQL both (tests run on both); Alembic migration, reversible.
- Existing tests keep passing; the demo seed puts each demo record in a sensible warehouse.
- CLAUDE.md UI rules: the switcher is a plain select in the existing top bar, no new visual style.
- Nepali translations for every new label.

## Left to the builder

- Exact SQL/indexing for warehouse filters; whether reports take `warehouse_id` as a parameter
  everywhere (they should) or a scoped query helper.
- How the browser passes the warehouse (query param on `api()` vs header), as long as it is one
  place in `web/api.ts`.
- Copy for empty states ("No sales in Pokhara warehouse this month").

## Open questions for the user

None blocking. Calls I made that the user should check:
1. Contacts and products stay shared between warehouses.
2. Document numbers stay company-wide.
3. Advances can't be allocated across warehouses (move the money instead).
4. Records without a warehouse go to the first warehouse during migration.
5. Viewers can be assigned a warehouse too.
