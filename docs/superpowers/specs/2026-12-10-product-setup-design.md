# Product setup: units, automatic SKU, category dropdown

Short design for a small change. Approved in conversation on 2026-12-10.

## Why

Adding a product means typing three things free-hand: base unit, SKU and category. Free text lets
"kg", "Kg" and "kgs" become three units and "Tiles" and "tiles" two categories, and the owner has to
invent a unique SKU every time. The owner wants these to come from the company's own lists.

## What gets built

1. **Units from Settings.** Each company keeps a list of units and one default unit.
   - Settings > Company gets a Units section where the Owner adds or removes units and picks the default.
   - New companies start with: piece, kg, gram, litre, ml, metre, bottle, box, bag, packet, pack,
     carton, dozen, set, pair, roll, sheet, sq ft, sq m, job. The default is piece.
   - Existing companies get that list plus every unit and pack unit their products already use.
   - Base unit and Pack unit on the product form (and Unit on quick add) are dropdowns from that list.
     A new product starts with the default unit.
   - The server refuses a product unit or pack unit that is not in the list, so CSV imports and API
     calls follow the same rule.
   - A unit still used by a product cannot be removed; the message names the units and how many
     products use them.
   - "By size" pricing still sets the unit to sq ft or sq m; those stay required in the list.
2. **Automatic SKU.**
   - Format: up to three ASCII letters or digits from the category, upper-cased, then a dash and a
     four-digit running number: Tiles gives `TIL-0007`. A category with no ASCII letters gives `ITM-`.
   - The number is one more than the highest number already used with that prefix in the company.
   - The product form pre-fills the SKU and updates it when the category changes, until the user
     types their own. A blank SKU on save, on quick add or in a CSV import is filled by the server.
   - SKUs stay unique per company, as now.
3. **Category dropdown.**
   - Category is a dropdown of the company's existing categories plus "New category…", which shows
     a text box.
   - A typed category that matches an existing one apart from case and spaces is saved under the
     existing spelling, on the form, the API and imports.

## Approaches considered

- Units: a free-text box with suggestions (rejected: still lets typos through and has no default);
  a company list enforced by the server (chosen).
- SKU: a plain running number `P-0001` (rejected: harder to recognise when searching); category
  prefix plus number (chosen).
- Category: a text box with browser suggestions (rejected: weak on phones, still allows near
  duplicates); a dropdown with "New category…" plus server-side matching (chosen).

## Non-goals

QR or cheque PDF import (deferred by the user). Renaming or merging units or categories in bulk.
