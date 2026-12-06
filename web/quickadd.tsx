import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Plus, UserRound, X } from 'lucide-react';
import { send, type Contact, type Product } from './api';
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
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const defaulted = useRef(false);

  async function create(path: string, body?: unknown) {
    setBusy(true); setError(null);
    try {
      const contact = await send<Contact>(path, body);
      cache.setQueryData<Contact[]>([me.tenant_id, '/contacts'], list => list && !list.some(c => c.id === contact.id) ? [...list, contact] : list);
      cache.invalidateQueries({ queryKey: [me.tenant_id, '/contacts'] });
      onChange(contact.id); setAdding(false); setName('');
    } catch (failure) { setError(failure); } finally { setBusy(false); }
  }
  const addNamed = () => { if (name.trim().length >= 2) create('/contacts', { name: name.trim(), kind: customer ? 'customer' : 'supplier', credit_days: customer ? 0 : 30 }); };

  // New sales start on the walk-in customer, so a quick counter sale needs no customer step at all.
  useEffect(() => { if (walkIn && !value && !defaulted.current) { defaulted.current = true; create('/contacts/walk-in'); } }, [walkIn, value]); // eslint-disable-line react-hooks/exhaustive-deps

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
        hint={t('Only the name is needed. Add phone or PAN later from Contacts.', 'नाम मात्र पुग्छ। फोन वा प्यान पछि थप्न सकिन्छ।')} onChange={e => setName(e.target.value)} onKeyDown={enterTo(addNamed)}/>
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
export function QuickProduct({ onCreated, onCancel, priced, warehouseId }: { onCreated: (p: Product) => void; onCancel: () => void; priced: boolean; warehouseId: string }) {
  const { t, me } = useApp(); const cache = useQueryClient();
  const [name, setName] = useState(''); const [price, setPrice] = useState(''); const [unit, setUnit] = useState('piece');
  const [stock, setStock] = useState(''); const [cost, setCost] = useState('');
  const [busy, setBusy] = useState(false); const [error, setError] = useState<unknown>(null);
  async function add() {
    if (name.trim().length < 2) return;
    setBusy(true); setError(null);
    // A readable, unique code: first letters of the name plus a short time stamp.
    const sku = (name.trim().split(/\s+/).map(w => w[0]).join('').replace(/[^a-z0-9]/gi, '').toUpperCase().slice(0, 4) || 'P') + '-' + Date.now().toString(36).slice(-5).toUpperCase();
    try {
      const product = await send<Product>('/products', { name: name.trim(), sku, unit: unit.trim() || 'piece', sale_price: priced && price ? price : '0' });
      // Stock already on the shelf is recorded as opening stock, so the sale can be posted at a known cost.
      if (Number(stock) > 0 && warehouseId) {
        const opening = await send<{ id: string }>('/documents', { kind: 'opening_stock', date: me.today, warehouse_id: warehouseId, lines: [{ product_id: product.id, quantity: stock, unit_price: cost || '0' }] });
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
    {priced && <Field label={t('Selling price (Rs.)', 'बिक्री मूल्य (रु.)')} type="number" min="0" step="0.01" inputMode="decimal" value={price} onChange={e => setPrice(e.target.value)} onKeyDown={enterTo(add)}/>}
    <Field label={t('Unit', 'एकाइ')} value={unit} maxLength={30} onChange={e => setUnit(e.target.value)} onKeyDown={enterTo(add)}/>
    <Field label={t('Stock on hand', 'हातमा रहेको मौज्दात')} type="number" min="0" step="any" inputMode="decimal" value={stock} placeholder="0" onChange={e => setStock(e.target.value)} onKeyDown={enterTo(add)}/>
    <Field label={t('Cost price (Rs.)', 'लागत मूल्य (रु.)')} type="number" min="0" step="0.01" inputMode="decimal" value={cost} disabled={!(Number(stock) > 0)} onChange={e => setCost(e.target.value)} onKeyDown={enterTo(add)}/>
    <p className="quick-add-note">{t('Stock on hand is recorded as opening stock so this sale can be posted. Leave it at 0 if you will receive the stock through a purchase.', 'हातमा रहेको मौज्दात सुरुको मौज्दातको रूपमा राखिन्छ।')}</p>
    <div className="quick-add-actions">
      <Button type="button" busy={busy} disabled={name.trim().length < 2} onClick={add}><Plus size={15}/>{t('Add product', 'वस्तु थप्नुहोस्')}</Button>
      <button type="button" className="icon-button" aria-label="Cancel new product" onClick={onCancel}><X size={16}/></button>
    </div>
    <ErrorNotice error={error}/>
  </div>;
}
