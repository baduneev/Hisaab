import { useApp } from './context';
import { npr, type Product } from './api';

/* Price rules a product can carry. The invoice form applies them as a suggestion; the
   person at the counter can still type any price on the line. */
export type Tier = { min_quantity: string; unit_price: string };
export type PriceRule = { method: 'area' | 'tiers'; area_unit?: 'sqft' | 'sqm'; tiers?: Tier[] } | null;
export type Size = { width: string; height: string; dim: string; copies: string };

const AREA = {
  sqft: { label: 'sq ft', dims: { ft: 1, in: 1 / 12 } as Record<string, number> },
  sqm: { label: 'sq m', dims: { m: 1, cm: 0.01 } as Record<string, number> },
};
export const areaLabel = (rule: PriceRule) => AREA[rule?.area_unit || 'sqft'].label;
export const ruleOf = (product?: Product): PriceRule => (product as (Product & { pricing?: PriceRule }) | undefined)?.pricing || null;
const trim = (n: number, places = 4) => String(Math.round(n * 10 ** places) / 10 ** places);

/* The highest tier the quantity reaches, or null below the first one. */
export function tierFor(rule: PriceRule, quantity: number) {
  if (rule?.method !== 'tiers') return null;
  let hit: Tier | null = null;
  for (const tier of [...(rule.tiers || [])].sort((a, b) => Number(a.min_quantity) - Number(b.min_quantity))) if (quantity >= Number(tier.min_quantity)) hit = tier;
  return hit;
}

/* Unit price a tiered product should carry at this quantity (pack lines priced per pack). */
export function tierPrice(product: Product | undefined, quantity: string, unit: 'base' | 'pack') {
  const rule = ruleOf(product);
  if (!product || rule?.method !== 'tiers') return null;
  const pack = unit === 'pack' ? Number(product.pack_size || 1) : 1;
  const tier = tierFor(rule, Number(quantity || 0) * pack);
  return trim(Number(tier ? tier.unit_price : product.sale_price || 0) * pack, 2);
}

/* Width x height x copies in the product's square unit, e.g. 10 x 4 ft x 2 = 80 sq ft. */
export function areaOf(rule: PriceRule, size: Size) {
  const w = Number(size.width), h = Number(size.height), copies = Number(size.copies || 1);
  if (!(w > 0 && h > 0 && copies > 0)) return null;
  const factor = AREA[rule?.area_unit || 'sqft'].dims[size.dim] ?? 1;
  const quantity = trim(w * factor * h * factor * copies, 2);
  const text = `${trim(w)} × ${trim(h)} ${size.dim}${copies !== 1 ? `, ${trim(copies)} copies` : ''}`;
  return Number(quantity) > 0 ? { quantity, text } : null;
}
export const blankSize = (rule: PriceRule): Size => ({ width: '', height: '', dim: rule?.area_unit === 'sqm' ? 'm' : 'ft', copies: '1' });

/* Put the size at the start of the line's job details, replacing an earlier size. */
export function withSize(description: string, previous: string | undefined, text: string) {
  const rest = previous && description.startsWith(previous) ? description.slice(previous.length).replace(/^[;,]\s*/, '') : description;
  return rest ? `${text}; ${rest}` : text;
}

type LineState = { quantity: string; unit_price: string; unit: 'base' | 'pack'; description?: string; size?: Size; size_text?: string; price_manual?: boolean };

/* The calculator shown under an invoice or quotation line for products with a price rule. */
export function LinePricing({ product, item, index, onChange }: { product?: Product; item: LineState; index: number; onChange: (value: Partial<LineState>) => void }) {
  const { t } = useApp();
  const rule = ruleOf(product);
  if (!product || !rule) return null;
  if (rule.method === 'area') {
    const size = item.size || blankSize(rule);
    const unitLabel = areaLabel(rule);
    const result = areaOf(rule, size);
    const update = (patch: Partial<Size>) => {
      const next = { ...size, ...patch };
      const area = areaOf(rule, next);
      onChange(area ? { size: next, quantity: area.quantity, unit: 'base', description: withSize(item.description || '', item.size_text, area.text), size_text: area.text } : { size: next });
    };
    const dims = Object.keys(AREA[rule.area_unit || 'sqft'].dims);
    return <fieldset className="line-calc">
      <legend>{t(`Size of the job (priced per ${unitLabel})`, `कामको नाप (प्रति ${unitLabel})`)}</legend>
      <label className="field"><span>{t('Width', 'चौडाइ')}</span><input aria-label={`${t('Width', 'चौडाइ')} ${index + 1}`} type="number" inputMode="decimal" min="0" step="any" value={size.width} onChange={e => update({ width: e.target.value })}/></label>
      <span className="calc-x" aria-hidden="true">×</span>
      <label className="field"><span>{t('Height', 'उचाइ')}</span><input aria-label={`${t('Height', 'उचाइ')} ${index + 1}`} type="number" inputMode="decimal" min="0" step="any" value={size.height} onChange={e => update({ height: e.target.value })}/></label>
      <label className="field calc-dim"><span>{t('In', 'एकाइ')}</span><select aria-label={`${t('Measured in', 'नाप एकाइ')} ${index + 1}`} value={size.dim} onChange={e => update({ dim: e.target.value })}>{dims.map(d => <option key={d} value={d}>{d}</option>)}</select></label>
      <label className="field calc-copies"><span>{t('Copies', 'प्रति')}</span><input aria-label={`${t('Copies', 'प्रति')} ${index + 1}`} type="number" inputMode="numeric" min="1" step="1" value={size.copies} onChange={e => update({ copies: e.target.value })}/></label>
      <output className="calc-result" aria-live="polite">{result ? <><b>{result.quantity} {unitLabel}</b> × {npr(item.unit_price || 0)} = <b>{npr(Number(result.quantity) * Number(item.unit_price || 0))}</b></> : t('Enter width and height to work out the quantity.', 'परिमाण निकाल्न चौडाइ र उचाइ लेख्नुहोस्।')}</output>
    </fieldset>;
  }
  const suggested = tierPrice(product, item.quantity, item.unit);
  const pack = item.unit === 'pack' ? Number(product.pack_size || 1) : 1;
  const active = tierFor(rule, Number(item.quantity || 0) * pack);
  const tiers = [...(rule.tiers || [])].sort((a, b) => Number(a.min_quantity) - Number(b.min_quantity));
  return <div className="line-calc tiers" aria-label={t(`Quantity prices for ${product.name}`, `${product.name} को परिमाण अनुसार मूल्य`)}>
    <span className="calc-label">{t('Quantity prices', 'परिमाण अनुसार मूल्य')}</span>
    <ul>{tiers.map(tier => <li key={tier.min_quantity} className={active === tier ? 'active' : ''}>{trim(Number(tier.min_quantity))}+ {product.unit}: <b>{npr(tier.unit_price)}</b></li>)}</ul>
    {item.price_manual && suggested && Number(suggested) !== Number(item.unit_price) && <button type="button" className="text-button" onClick={() => onChange({ unit_price: suggested, price_manual: false })}>{t(`Use ${npr(suggested)} each`, `${npr(suggested)} प्रयोग गर्नुहोस्`)}</button>}
  </div>;
}
