// Form-side copy of api/vat.py: Nepal 13% VAT on the bill's taxable total, shared across lines.
// Works in whole paisa (BigInt) with half-up rounding, so the preview matches what the server posts.

export const VAT_RATE = 13;
const toPaisa = (rupees: number) => BigInt(Math.round(rupees * 100));
const toRupees = (paisa: bigint) => Number(paisa) / 100;
/** a / b rounded half-up, for non-negative a and positive b. */
const divRound = (a: bigint, b: bigint) => (2n * a + b) / (2n * b);

function share(total: bigint, weights: bigint[]): bigint[] {
  const whole = weights.reduce((s, w) => s + w, 0n);
  if (whole === 0n) return weights.map(() => 0n);
  const parts = weights.map(w => divRound(total * w, whole));
  let biggest = 0;
  weights.forEach((w, i) => { if (w > weights[biggest]) biggest = i; });
  parts[biggest] += total - parts.reduce((s, p) => s + p, 0n);
  return parts;
}

/** (net, tax) in rupees per line. `amounts` are qty × price − discount; VAT-inclusive when `inclusive`. */
export function splitVat(amounts: number[], rates: number[], inclusive: boolean): [number, number][] {
  const paisa = amounts.map(a => toPaisa(Math.max(a, 0)));
  const result: [bigint, bigint][] = paisa.map(a => [a, 0n]);
  const taxed = rates.flatMap((r, i) => r === VAT_RATE ? [i] : []);
  if (taxed.length) {
    const weights = taxed.map(i => paisa[i]);
    const gross = weights.reduce((s, w) => s + w, 0n);
    if (inclusive) share(divRound(gross * 100n, 113n), weights).forEach((net, k) => { const i = taxed[k]; result[i] = [net, paisa[i] - net]; });
    else share(divRound(gross * 13n, 100n), weights).forEach((tax, k) => { const i = taxed[k]; result[i] = [paisa[i], tax]; });
  }
  return result.map(([n, t]) => [toRupees(n), toRupees(t)]);
}

/** Rupee discount for one line from a % or Rs entry, rounded to paisa. */
export function lineDiscount(qty: number, price: number, mode: 'rs' | 'pct', value: number): number {
  if (!Number.isFinite(value) || value <= 0) return 0;
  if (mode === 'rs') return toRupees(toPaisa(value));
  return toRupees(divRound(toPaisa(qty * price) * toPaisa(value), 10000n));
}

/** Share a whole-bill discount across lines in proportion to their value (remainder on the largest line). */
export function spreadBillDiscount(lineAmounts: number[], total: number): number[] {
  return share(toPaisa(Math.max(total, 0)), lineAmounts.map(a => toPaisa(Math.max(a, 0)))).map(toRupees);
}

export type Breakdown = { subtotal: number; discount: number; taxable: number; vat: number; total: number };

/** The figures shown above the total. `gross` = qty × price per line, `discounts` = final rupee discount per line. */
export function breakdown(gross: number[], discounts: number[], rates: number[], inclusive: boolean): Breakdown {
  const amounts = gross.map((g, i) => g - discounts[i]);
  const split = splitVat(amounts, rates, inclusive);
  const sum = (xs: number[]) => toRupees(xs.reduce((s, x) => s + toPaisa(x), 0n));
  const taxable = sum(split.filter((_, i) => rates[i] === VAT_RATE).map(([n]) => n));
  const vat = sum(split.map(([, t]) => t));
  return { subtotal: sum(gross), discount: sum(discounts), taxable, vat, total: sum(split.map(([n, t]) => n + t)) };
}
