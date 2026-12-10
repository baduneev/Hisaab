import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Plus, Search, UserRound, X } from 'lucide-react';
import { npr, num, send, type Contact, type Product } from './api';
import { useApp } from './context';
import { Button, ErrorNotice, Field, Select } from './components';

export const WALK_IN = 'Walk-in customer';

/* Enter inside a quick-add box adds the record instead of submitting the whole invoice. */
const enterTo = (action: () => void) => (e: KeyboardEvent<HTMLInputElement>) => { if (e.key === 'Enter') { e.preventDefault(); action(); } };

/**
 * Customer/supplier picker for transactions. Counter sales often have no name at all, so sales
 * and quotations start on the shared "Walk-in customer"; a name-only customer can be added here
 * without leaving the invoice. Phone, email and PAN stay optional and can be filled in later.
 */
export function ContactPicker({ value, onChange, contacts, customer, walkIn, label }: {
  value: string; onChange: (id: string) => void; contacts: Contact[]; customer: boolean; walkIn: boolean; label: string;
}) {
  const { t, me } = useApp(); const cache = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState(''); const [phone, setPhone] = useState(''); const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const defaulted = useRef(false);
  const current = useRef(value); current.current = value;

  async function create(path: string, body?: unknown, onlyIfEmpty = false) {
    setBusy(true); setError(null);
    try {
      const contact = await send<Contact>(path, body);
      cache.setQueryData<Contact[]>([me.tenant_id, '/contacts'], list => list && !list.some(c => c.id === contact.id) ? [...list, contact] : list);
      cache.invalidateQueries({ queryKey: [me.tenant_id, '/contacts'] });
      // The walk-in default loads in the background; never replace a customer picked meanwhile.
      if (!onlyIfEmpty || !current.current) onChange(contact.id);
      setAdding(false); setName(''); setPhone(''); setEmail('');
    } catch (failure) { setError(failure); } finally { setBusy(false); }
  }
  const addNamed = () => {
    if (email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) { setError(new Error(t('Check the email address, or leave it blank.', 'इमेल ठेगाना जाँच गर्नुहोस् वा खाली छोड्नुहोस्।'))); return; }
    if (name.trim().length >= 2) create('/contacts', { name: name.trim(), phone: phone.trim(), email: email.trim(), kind: customer ? 'customer' : 'supplier', credit_days: customer ? 0 : 30 }); };

  // New sales start on the walk-in customer, so a quick counter sale needs no customer step at all.
  useEffect(() => { if (walkIn && !value && !defaulted.current) { defaulted.current = true; const known = contacts.find(c => c.name === WALK_IN); if (known) onChange(known.id); else create('/contacts/walk-in', undefined, true); } }, [walkIn, value]); // eslint-disable-line react-hooks/exhaustive-deps

  const hasWalkIn = contacts.some(c => c.name === WALK_IN);
  return <div className="contact-picker">
    <Select label={label} required value={adding ? '__new' : value} disabled={busy && !adding} onChange={e => {
      const next = e.target.value; setError(null);
      if (next === '__new') { setAdding(true); return; }
      setAdding(false);
      if (next === '__walkin') { create('/contacts/walk-in'); return; }
      onChange(next);
    }}>
      <option value="">{customer ? t('Choose a customer', 'ग्राहक छान्नुहोस्') : t('Select a contact', 'सम्पर्क छान्नुहोस्')}</option>
      {walkIn && !hasWalkIn && <option value="__walkin">{t('Walk-in customer (no name)', 'नाम नभएको ग्राहक')}</option>}
      {[...contacts].sort((a, b) => (a.name === WALK_IN ? -1 : b.name === WALK_IN ? 1 : a.name.localeCompare(b.name))).map(c => <option key={c.id} value={c.id}>{c.name === WALK_IN ? t('Walk-in customer (no name)', 'नाम नभएको ग्राहक') : c.name}</option>)}
      <option value="__new">{customer ? t('+ New customer…', '+ नयाँ ग्राहक…') : t('+ New supplier…', '+ नयाँ आपूर्तिकर्ता…')}</option>
    </Select>
    {adding && <div className="quick-add" role="group" aria-label={customer ? 'New customer' : 'New supplier'}>
      <UserRound size={18} aria-hidden="true"/>
      <Field label={customer ? t('Customer name', 'ग्राहकको नाम') : t('Supplier name', 'आपूर्तिकर्ताको नाम')} value={name} autoFocus minLength={2} maxLength={180} autoComplete="off"
        hint={t('Only the name is required.', 'नाम मात्र अनिवार्य छ।')} onChange={e => setName(e.target.value)} onKeyDown={enterTo(addNamed)}/>
      <div className="quick-contact-extra">
        <Field label={t('Phone (optional)', 'फोन (ऐच्छिक)')} type="tel" inputMode="tel" autoComplete="off" maxLength={40} value={phone} onChange={e => setPhone(e.target.value)} onKeyDown={enterTo(addNamed)}/>
        <Field label={t('Email (optional)', 'इमेल (ऐच्छिक)')} type="email" inputMode="email" autoComplete="off" maxLength={254} value={email} onChange={e => setEmail(e.target.value)} onKeyDown={enterTo(addNamed)}/>
      </div>
      <div className="quick-add-actions">
        <Button type="button" busy={busy} disabled={name.trim().length < 2} onClick={addNamed}><Plus size={15}/>{t('Add', 'थप्नुहोस्')}</Button>
        <button type="button" className="icon-button" aria-label="Cancel" onClick={() => { setAdding(false); setName(''); setError(null); }}><X size={16}/></button>
      </div>
      <ErrorNotice error={error}/>
    </div>}
    {!adding && <ErrorNotice error={error}/>}
  </div>;
}

/** "+ New product" inside an invoice line: name and price now, the rest from Inventory later. */
export function QuickProduct({ onCreated, onCancel, priced, warehouseId, initialName = '' }: { onCreated: (p: Product) => void; onCancel: () => void; priced: boolean; warehouseId: string; initialName?: string }) {
  const { t, me } = useApp(); const cache = useQueryClient();
  const [name, setName] = useState(initialName); const [price, setPrice] = useState(''); const [unit, setUnit] = useState(me.company.default_unit); const units = me.company.units;
  // Printing jobs, design work and delivery are services: priced per invoice, never stocked.
  const [service, setService] = useState(false);
  const [stock, setStock] = useState(''); const [cost, setCost] = useState('');
  const [busy, setBusy] = useState(false); const [error, setError] = useState<unknown>(null);
  // Opening stock goes into one warehouse's books: the one chosen on the form, or the only one there is.
  const stockWarehouse = warehouseId || (me.warehouses.length === 1 ? me.warehouses[0].id : '');
  const noWarehouse = !stockWarehouse;
  async function add() {
    if (name.trim().length < 2) return;
    // Stock on the shelf needs a cost, or the books cannot value it.
    if (!service && !noWarehouse && Number(stock) > 0 && !(Number(cost) > 0)) { setError(new Error(t('Enter the cost price for the stock on hand.', 'मौज्दातको लागत मूल्य लेख्नुहोस्।'))); return; }
    setBusy(true); setError(null);
    try {
      const product = await send<Product>('/products', { name: name.trim(), unit, sale_price: priced && price ? price : '0', track_stock: !service });
      // Stock already on the shelf is recorded as opening stock, so the sale can be posted at a known cost.
      if (!service && Number(stock) > 0 && stockWarehouse) {
        const opening = await send<{ id: string }>('/documents', { kind: 'opening_stock', date: me.today, warehouse_id: stockWarehouse, lines: [{ product_id: product.id, quantity: stock, unit_price: cost || '0' }] });
        await send(`/documents/${opening.id}/post`, undefined, { 'Idempotency-Key': crypto.randomUUID() });
        cache.invalidateQueries({ queryKey: [me.tenant_id] });
      }
      cache.setQueryData<Product[]>([me.tenant_id, '/products'], list => list ? [...list, product] : list);
      cache.invalidateQueries({ queryKey: [me.tenant_id, '/products'] });
      onCreated(product);
    } catch (failure) { setError(failure); } finally { setBusy(false); }
  }
  return <div className="quick-add quick-product" role="group" aria-label="New product">
    <Field label={t('Product name', 'वस्तुको नाम')} value={name} autoFocus minLength={2} maxLength={180} autoComplete="off" onChange={e => setName(e.target.value)} onKeyDown={enterTo(add)}/>
    {priced && <Field label={t('Selling price (Rs.)', 'बिक्री मूल्य (रु.)')} type="number" min="0" step="any" inputMode="decimal" value={price} onChange={e => setPrice(e.target.value)} onKeyDown={enterTo(add)}/>}
    <Select label={t('Unit', 'एकाइ')} value={unit} onChange={e => setUnit(e.target.value)}>{units.map(u => <option key={u}>{u}</option>)}</Select>
    <label className="check-row quick-service"><input type="checkbox" checked={service} onChange={e => { setService(e.target.checked); if (e.target.checked && unit === me.company.default_unit && units.includes('job')) setUnit('job'); if (!e.target.checked && unit === 'job') setUnit(me.company.default_unit); }}/><span><strong>{t('Service or made-to-order', 'सेवा वा अर्डर अनुसार')}</strong> {t('No stock is kept; set the price on each invoice (printing jobs, design, delivery).', 'मौज्दात राखिँदैन; हरेक बीजकमा मूल्य राख्नुहोस्।')}</span></label>
    {!service && <>    <Field label={t('Stock on hand', 'हातमा रहेको मौज्दात')} type="number" min="0" step="any" inputMode="decimal" value={noWarehouse ? '' : stock} disabled={noWarehouse} placeholder="0" aria-describedby={noWarehouse ? 'quick-stock-hint' : undefined} onChange={e => setStock(e.target.value)} onKeyDown={enterTo(add)}/>
    <Field label={t('Cost price (Rs.)', 'लागत मूल्य (रु.)')} type="number" min="0" step="any" inputMode="decimal" value={cost} disabled={noWarehouse || !(Number(stock) > 0)} required={!noWarehouse && Number(stock) > 0} onChange={e => setCost(e.target.value)} onKeyDown={enterTo(add)}/>
    {noWarehouse && <p id="quick-stock-hint" className="quick-add-note">{t('Choose the warehouse first', 'पहिले गोदाम छान्नुहोस्')}</p>}
    <p className="quick-add-note">{t('Stock on hand is recorded as opening stock so this sale can be posted. Leave it at 0 if you will receive the stock through a purchase.', 'हातमा रहेको मौज्दात सुरुको मौज्दातको रूपमा राखिन्छ।')}</p></>}
    <div className="quick-add-actions">
      <Button type="button" busy={busy} disabled={name.trim().length < 2} onClick={add}><Plus size={15}/>{t('Add product', 'वस्तु थप्नुहोस्')}</Button>
      <button type="button" className="icon-button" aria-label="Cancel new product" onClick={onCancel}><X size={16}/></button>
    </div>
    <ErrorNotice error={error}/>
  </div>;
}

type ProductOption = Product & { track_stock?: boolean };

/** Ranks a product against what was typed: name starts first, then word starts, code and name matches. */
function score(p: ProductOption, query: string) {
  const q = query.trim().toLowerCase();
  if (!q) return 1;
  const name = p.name.toLowerCase(), sku = (p.sku || '').toLowerCase(), cat = (p.category || '').toLowerCase();
  const words = q.split(/\s+/);
  if (!words.every(w => name.includes(w) || sku.includes(w) || cat.includes(w))) return 0;
  return (name.startsWith(q) ? 100 : 0) + (name.split(/\s+/).some(w => w.startsWith(words[0])) ? 40 : 0) + (sku.startsWith(q) ? 30 : 0) + (name.includes(q) ? 20 : 0) + 1;
}

/**
 * Search-as-you-type product picker for invoice lines, like a prescription drug search:
 * type a few letters of the name or code, arrow to the match, press Enter. Each result shows
 * price and stock, and the last row creates a new product from what was typed.
 */
export function ProductPicker({ label, products, loading = false, failed = false, value, stock, usedIds, canCreate, onSelect, onCreate }: {
  label: string; products: ProductOption[]; loading?: boolean; failed?: boolean; value: string; stock: Record<string, number>; usedIds: string[];
  canCreate: boolean; onSelect: (p: ProductOption) => void; onCreate: (name: string) => void;
}) {
  const { t } = useApp(); const id = useId();
  const selected = products.find(p => p.id === value);
  const [query, setQuery] = useState(''); const [open, setOpen] = useState(false); const [active, setActive] = useState(0);
  const results = useMemo(() => products.map(p => [p, score(p, query)] as const).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1] || a[0].name.localeCompare(b[0].name)).slice(0, 8).map(([p]) => p), [products, query]);
  // No create row until the list has loaded, or when it failed to: Enter would otherwise start a duplicate of a product that exists.
  const createRow = canCreate && !loading && !failed && query.trim().length >= 2 && !products.some(p => [p.name, p.sku || ''].some(v => v.toLowerCase() === query.trim().toLowerCase()));
  const count = results.length + (createRow ? 1 : 0);
  useEffect(() => { setActive(0); }, [query]);
  function choose(index: number) {
    if (index < results.length) { onSelect(results[index]); setQuery(''); setOpen(false); }
    else if (createRow) { onCreate(query.trim()); setQuery(''); setOpen(false); }
  }
  function onKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setActive(a => Math.min(a + 1, Math.max(count - 1, 0))); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(a => Math.max(a - 1, 0)); }
    else if (e.key === 'Enter') { if (open && count) { e.preventDefault(); choose(active); } }
    else if (e.key === 'Escape') { setOpen(false); setQuery(''); }
  }
  const badge = (p: ProductOption) => p.track_stock === false
    ? <span className="pick-badge service">{t('Service', 'सेवा')}</span>
    : (stock[p.id] ?? 0) > 0 ? <span className="pick-badge in">{num(stock[p.id])} {p.unit}</span> : <span className="pick-badge out">{t('No stock', 'मौज्दात छैन')}</span>;
  return <div className="field product-picker">
    <label htmlFor={id}>{label}</label>
    <div className="pick-input">
      <Search size={16} aria-hidden="true"/>
      <input id={id} role="combobox" aria-expanded={open} aria-controls={`${id}-list`} aria-autocomplete="list" autoComplete="off" spellCheck={false}
        aria-activedescendant={open && count ? `${id}-opt-${active}` : undefined}
        placeholder={selected ? '' : t('Type product name or code…', 'वस्तुको नाम वा कोड लेख्नुहोस्…')}
        value={open || !selected ? query : selected.name}
        onFocus={() => { setOpen(true); setQuery(''); }} onBlur={() => setTimeout(() => setOpen(false), 150)}
        onChange={e => { setQuery(e.target.value); setOpen(true); }} onKeyDown={onKey}/>
      {selected && !open && badge(selected)}
    </div>
    {/* Hidden required input keeps the browser's "fill this in" check for an empty line. */}
    <input className="pick-required" tabIndex={-1} aria-hidden="true" required value={value} onChange={() => undefined}/>
    {open && <ul className="pick-list" id={`${id}-list`} role="listbox">
      {results.map((p, i) => <li key={p.id} id={`${id}-opt-${i}`} role="option" aria-selected={i === active} className={i === active ? 'active' : ''} onMouseDown={e => { e.preventDefault(); choose(i); }} onMouseEnter={() => setActive(i)}>
        <span className="pick-main"><strong>{p.name}</strong><small>{p.sku}{p.category && p.category !== 'General' ? ` · ${p.category}` : ''}{usedIds.includes(p.id) && p.id !== value ? ` · ${t('already on this invoice', 'यो बीजकमा छ')}` : ''}</small></span>
        <span className="pick-side">{Number(p.sale_price) > 0 && <span className="pick-price">{npr(p.sale_price)}</span>}{badge(p)}</span>
      </li>)}
      {createRow && <li id={`${id}-opt-${results.length}`} role="option" aria-selected={active === results.length} className={`pick-create ${active === results.length ? 'active' : ''}`} onMouseDown={e => { e.preventDefault(); choose(results.length); }} onMouseEnter={() => setActive(results.length)}>
        <Plus size={16}/><span>{t('Create', 'नयाँ बनाउनुहोस्')} “{query.trim()}”</span>
      </li>}
      {!count && <li className="pick-empty">{failed ? t('Couldn’t load your products. Check your connection and reload the page.', 'वस्तुहरू लोड हुन सकेनन्। इन्टरनेट जाँचेर पृष्ठ फेरि खोल्नुहोस्।') : loading ? t('Loading products…', 'वस्तुहरू लोड हुँदैछन्…') : query.trim().length < 2 && canCreate ? t('Keep typing to search or create a product', 'खोज्न वा नयाँ बनाउन लेख्नुहोस्') : t('No matching product', 'मिल्दो वस्तु छैन')}</li>}
    </ul>}
  </div>;
}
