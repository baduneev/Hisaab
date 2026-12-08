# VAT and discount calculator on invoices

Date: 2026-12-08

## Why

Counter staff work out discounts and 13% VAT by hand, and mistakes creep in. VAT-registered
shops hand customers a physical VAT bill. Hisaab's bill is an internal record (a "kaccha bill").
Hisaab must still record the VAT correctly, or sales and profit are overstated by the VAT, and
the owner can't see how much VAT they collected.

## Goals

- Type a discount as **%** or **Rs**, per line and for the whole bill, and see the rupee amount
  straight away.
- For VAT-registered companies, **Add 13% VAT** to a sale or quotation, applied after discount.
  Prices can be typed **including VAT** (Rs 1,130 becomes Rs 1,000 + Rs 130 VAT).
- A breakdown above the total: subtotal, discount, taxable amount, VAT 13%, grand total. It
  matches what's written on the physical VAT bill, to the paisa.
- VAT is recorded in the books: sales are booked without VAT, and the VAT goes to Output VAT
  (2200, "VAT to pay").
- An optional **Physical VAT bill no.** field on sales, to match Hisaab records to paper bills.
- On simple Accounting, a **VAT collected this month** figure for VAT-registered companies.

## Non-goals

- Issuing real tax invoices, IRD/CBMS submission. `tax_invoice` stays blocked, and
  `TAX_BILLING_ENABLED` stays false.
- VAT on purchases (input VAT) and VAT returns. "VAT collected" is output VAT only.
- VAT rates other than 13% and 0%.

## Anti-goals

- A Hisaab total that differs from the physical VAT bill for the same items.
- VAT shown to, or accepted from, companies that aren't marked VAT registered.
- Any printout that could pass for a tax invoice. The existing "Not a VAT/tax invoice" line
  stays on every non-tax sale.

## Approaches considered

- **A. All maths in the browser.** Rejected: working back from VAT-inclusive prices can drift by
  a paisa, and edits lose the % that was typed.
- **B. Everything on the server.** Rejected as too heavy: the bill discount needs server-side
  allocation and more payload fields for little gain.
- **C. Mixed** *(chosen by the user)*. Discount % and the bill discount are converted to rupee
  line discounts in the form, which is exact. VAT, including VAT-inclusive pricing, is worked
  out on the server.

## The design

### Server

- **Internal VAT allowed:** a sale or quotation whose lines have `tax_rate` 13 is accepted when the
  company is `vat_registered`, whatever `TAX_BILLING_ENABLED` says and including demo
  companies. Only `tax_invoice=true` keeps the old IRD gate. A company that isn't VAT
  registered and sends a non-zero `tax_rate` gets 422 "Turn on 'Company is VAT registered' in
  Settings to add VAT." The only allowed rates are 0 and 13; anything else is 422.
- **VAT on the bill total, like a paper VAT bill:** the taxable total is the sum of the line
  nets with rate 13.
  - Prices exclusive of VAT (default): `vat = round2(taxable × 13 / 100)`.
  - `prices_include_vat: true`: the lines' (qty × price − discount) are VAT-inclusive amounts.
    `gross` is their sum, `taxable = round2(gross × 100 / 113)`, and `vat = gross − taxable`.
  - Each line's net and tax are then shared out in proportion, with the paisa remainder going
    to the largest line, so the lines add up exactly to the bill figures. The ledger is
    unchanged: net to 4000, VAT to 2200.
- **New payload fields** on DocumentIn: `prices_include_vat: bool = False`,
  `vat_bill_number: str ≤ 40 = ""`. Both are stored in the payload and returned.
- **Returns:** a sale return keeps working proportionally from the original lines, as it does today.
- **Summary:** `vat_collected` is this period's net credit to 2200.

### Invoice form (sale and quotation)

```
Products
 Product 1 [Basmati rice 25kg     ]  Qty [2]  Price [1,500]  Discount [10] [% | Rs]  = Rs 300   VAT ☑
 ...
                                          Bill discount  [ 5 ] [% | Rs]
 ☑ Add 13% VAT    ☐ Prices include VAT          (shown only to VAT-registered companies)

                                   Subtotal                 Rs 3,000.00
                                   Discount               − Rs   435.00
                                   Taxable amount           Rs 2,565.00
                                   VAT 13%                + Rs   333.45
                                   Total                    Rs 2,898.45
 Physical VAT bill no. [        ]  (optional)
```

- Line discount: the number field plus a **% / Rs** toggle. With %, the rupee amount shows under
  the field, and the line stores the rupee amount. The draft keeps the % so it survives a reload.
- Bill discount (% or Rs) is shared across lines in proportion to their value, with the
  remainder on the largest line, and added to each line's own discount. It can't exceed the bill.
- **Add 13% VAT** sets `tax_rate` 13 on every line. Each line then shows a **VAT** checkbox to
  mark a VAT-exempt item (rate 0).
- The breakdown replaces "Estimated net total". It uses the same formula as the server, so the
  posted figures match.
- Wrong input is caught on the spot: a discount over 100%, or over the line or bill value, shows
  an inline error and saving is blocked.
- Non-VAT companies see only the discount toggles and a breakdown without the VAT rows.

### Elsewhere

- The sale document view and PDF show the "Physical VAT bill no." when it's filled in. The PDF
  already prints the Subtotal/Tax rows and "Not a VAT/tax invoice".
- Simple Accounting: for VAT-registered companies, a "VAT collected this month" figure with the
  note "Owed to IRD, before VAT on purchases".

## Left to the builder

- Exact component layout and the Nepali wording for new strings.
- Whether the VAT switches sit above or below the product lines (whichever reads better on 360 px).
- Tests: server pytest for exclusive/inclusive VAT, remainder allocation, the non-registered
  rejection and the tax_invoice gate; a browser test for % discount, bill discount and an
  inclusive VAT total of Rs 1,130 → 1,000 + 130.
