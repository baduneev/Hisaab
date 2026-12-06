# Hisaab interface design plan

Written before the December 2026 UI pass, following `CLAUDE.md`. Update it when the direction changes.

> **Superseded.** The owner later chose a different direction: a mint and forest-green light theme with Plus Jakarta Sans, a card dashboard, animated SVG charts (`web/charts.tsx`) and a bottom tab bar on phones. The grounding in section 1 still holds; the colour, type and layout choices below describe the earlier ledger design and are kept for reference only.

## 1. Grounding

1. **Product.** A bookkeeping and stock book for wholesale traders in Nepal (rice, oil, dal and sugar distributors in Teku, Pokhara and Birgunj). It records sales, purchases, receipts and stock, and produces the reports their accountant needs.
2. **Users and situation.** The owner or accountant works at a desk in the godown office on an ordinary laptop in a bright room, switching between English and Nepali and between BS and AD dates. Sales and warehouse staff use phones at the counter or on delivery rounds, mostly to record a receipt or check stock.
3. **One job per screen.** Overview: know where the money stands and who to chase today. Sales and Purchases: find a document and act on it. Contacts: read one party's statement. Inventory: see what is low. Reports: hand figures to the accountant.

## 2. The trader's world

- The **bahi-khata**: the red cloth-bound ledger opened fresh at Laxmi Puja, with each page split into two halves and a red double rule in the margin.
- Ledger paper: cool off-white with faint blue ruling, not cream.
- Blue-black fountain-pen and ballpoint ink on that paper.
- **Double underlines under totals**, the bookkeeper's mark that a figure is final.
- Carbon-copy bill books, rubber "PAID" stamps, BS month names (Mangsir, Poush).
- Painted shop signboards with squared, wide numerals.
- Marigold garlands (sayapatri) from Tihar, when the new books open.
- Jute sacks stencilled "25 KG", tally marks in chalk on the godown wall.

## 3. Plan

### Colour

| Name | Hex | Role |
|---|---|---|
| Ledger paper | `#F3F5F4` | App background: cool, faintly grey-green, never cream |
| Sheet | `#FFFFFF` | Panels, tables, forms |
| Blue-black ink | `#1B2A47` | Text, primary buttons, current navigation item |
| Ruling blue | `#D3DDEA` (strong `#B9C7DA`) | Table rules, borders, input outlines |
| Bahi red | `#B42318` | Money at risk only: overdue, late, negative, destructive. One exception: the margin rule of the overview ledger |
| Settled green | `#2E6B4E` | Paid, reconciled, received |
| Marigold | `#E5A12A` | Fill only (never text): today's marker, the selected-period tint |

Muted text `#566177` passes AA on both sheet and paper. The focus ring is `#2F55A4`, at least 3:1 on both.

### Type

**Anek Devanagari** (Ek Type), self-hosted and variable in weight and width. It was designed for Latin and Devanagari together, so the English and Nepali interfaces share one voice. Its squared figures recall painted signboards, and it has true tabular figures for money columns.

- Display figures: weight 650, width 112%.
- Headings: weight 600, width 100%, tracking −0.015em.
- Body: weight 420, 15px base, line-height 1.5, at most 70ch.
- Dense tables: width 94% so long party names and amounts fit without wrapping.
- Scale: 13 / 15 / 18 / 22 / 28 / 40.

### Layout

The shell is a full-height sidebar on desktop. On phones it becomes a bottom tab bar (Overview, Sales, Contacts, Stock, More), because phone users switch between a few screens with one thumb.

Two overview options were sketched:

```
A  greeting band + inline figures + goal gauge     B  khata page + collect-first list
+----------------------------------------------+   +---------------------------+-----------+
| Namaste, Aarav   4 figures inline   (gauge)  |   | THIS MONTH  ‖  WHERE THE  | Collect   |
+----------------------+-----------------------+   | sales       ‖  MONEY IS   | first     |
| chart                | activity feed         |   | − cost      ‖  cash       | 5 oldest  |
+----------------------+-----------------------+   | ═ gross     ‖  bank       | invoices  |
| table                | dark highlight card   |   | − expenses  ‖  to collect|           |
+----------------------------------------------+   | ═ net       ‖  to pay     |           |
                                                   +---------------------------+-----------+
                                                   | daily sales (cost|profit) | Reorder   |
                                                   +---------------------------+-----------+
```

**Chosen: B**, built with the khata page full width and the grid below as "Collect first" on the left, and daily sales above "Reorder soon" on the right. A needs a monthly goal, which Hisaab does not record, and its gauge would be invented data. B shows only figures the books already hold, laid out the way a trader already reads them. Content is left-aligned and figures are right-aligned on ledger columns.

### Signature move

**The khata page.** The top of the overview is drawn as one opened ledger page. On the left half is this month's trading: sales, less cost, gross profit, less expenses, net profit. On the right half is where the money is: cash in hand, bank, to collect, to pay. A red double margin rule divides the halves, and each total has a double underline. On first load the ruling draws in from left to right before the figures appear; this is the app's only automatic animation, and it is skipped under reduced motion.

The double underline then becomes the house convention for totals in every report and statement. That is information, not decoration.

### Principles

1. **Read money like a ledger.** Right-aligned tabular figures, totals double-underlined, the BS date first when the BS calendar is on.
2. **Red means money at risk.** Never use it to decorate.
3. **Open with what to do next.** Each screen leads with the action or the people to chase, in both languages equally.

## 4. Review against CLAUDE.md section 2

| Draft choice | Problem | Change |
|---|---|---|
| Existing warm cream paper + terracotta accent + General Sans | The "cream + terracotta" AI default | Cool ledger paper, blue-black ink, bahi red reserved for risk; Anek Devanagari instead of General Sans |
| Four boxed KPI tiles across the top | Stat-row tell | The figures move into the khata page as ledger lines with real arithmetic between them |
| Line chart of daily sales with one dot | Generic chart that shows nothing with sparse data | Daily bars split into cost and gross profit (parts of a whole), one slot per day of the period so quiet days show as gaps; empty state when nothing was sold |
| Dark "highlight" card copied from inspiration | Decoration without a job | Dropped |
| Hamburger-only mobile navigation | Desktop stacked onto a phone | Bottom tab bar, transaction lists as two-line rows grouped by date |
| Uniform card radius and shadow on everything | SaaS-card kit | Panels 10px with no shadow; only the khata page and dialogs lift |

Would this plan fit another product? A bank could use a navy and white palette, but not a two-half ledger page with a red margin rule, BS months, double-underlined totals and a Devanagari-first typeface. That specificity is concentrated in the overview and in money formatting. The rest stays quiet.

## 5. Notes from the build

- Cost bars use `#7F93B3`, not ruling blue, so the bars reach 3:1 against the sheet.
- Low stock badges are amber, not red: red stays reserved for money.
- Restraint pass: the "Worth a look" strip lost its dashed box and its icon tile.
- Kept with a reason: the three-figure strips on Inventory, Contacts and Accounting. They are real ledger figures for that page (products, below reorder, stock value), not marketing stats.
