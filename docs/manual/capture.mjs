// Captures the screenshots used in the Hisaab user manual (docs/manual/index.html).
//
// Run it against a throwaway demo copy, never against real company data. It signs in as the
// demo owner, adds a few realistic records (a draft, a return, two jobs), and saves:
//   img/<name>.jpg        one screenshot per screen
//   pins.json             where each numbered marker sits on each screenshot, in % of the image
//   aria/<name>.txt       the screen's accessible text, to check button names in the manual
//
//   MANUAL_URL=http://127.0.0.1:5198 node docs/manual/capture.mjs
import { chromium } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const BASE = process.env.MANUAL_URL || 'http://127.0.0.1:5198';
const here = (p) => fileURLToPath(new URL(p, import.meta.url));
for (const d of ['img', 'aria']) mkdirSync(here(`./${d}/`), { recursive: true });

const browser = await chromium.launch();
const desktop = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1.5, colorScheme: 'light', locale: 'en-GB', timezoneId: 'Asia/Kathmandu' });
const page = await desktop.newPage();
const pins = {};

async function signIn(p) {
  await p.goto(BASE + '/');
  await p.getByLabel('Email address').fill('owner@hisaab.demo');
  await p.getByLabel('Password', { exact: true }).fill('Hisaab-demo-2026!');
  await Promise.all([p.waitForResponse(r => r.url().endsWith('/api/v1/auth/login') && r.ok()), p.getByRole('button', { name: 'Sign in', exact: true }).click()]);
  await p.waitForLoadState('networkidle');
}
const api = async (method, path, data, headers) => {
  const r = await page.request.fetch(BASE + '/api/v1' + path, { method, data, headers });
  if (!r.ok()) throw new Error(`${method} ${path}: ${r.status()} ${await r.text()}`);
  return r.json();
};
const post = async (data) => { const d = await api('POST', '/documents', data); return api('POST', `/documents/${d.id}/post`, undefined, { 'Idempotency-Key': crypto.randomUUID() }); };
async function go(p, path) { await p.goto(BASE + path); await p.waitForLoadState('networkidle').catch(() => {}); await p.waitForTimeout(700); }

/**
 * Screenshot the viewport, or the element matching `area` (cropped to `maxH` px tall).
 * `marks` are [number, locator] pairs; each becomes a numbered pin at the left middle of that element.
 * Everything is measured in page coordinates so pins line up with the saved image.
 */
async function shot(p, name, marks = [], { area, top, maxH = 900, pad = 12 } = {}) {
  await p.waitForTimeout(600);
  const scroll = await p.evaluate(() => ({ x: scrollX, y: scrollY }));
  const doc = (b) => ({ x: b.x + scroll.x, y: b.y + scroll.y, width: b.width, height: b.height });
  let region;
  if (area) {
    const b = doc(await p.locator(area).first().boundingBox());
    const from = top ? doc(await top.first().boundingBox()).y - pad : Math.max(0, b.y - pad);
    region = { x: Math.max(0, b.x - pad), y: from, width: b.width + pad * 2, height: Math.min(b.y + b.height + pad - from, maxH) };
  } else region = { x: scroll.x, y: scroll.y, ...p.viewportSize() };
  const list = [];
  for (const [n, loc] of marks) {
    const raw = await loc.first().boundingBox().catch(() => null);
    if (!raw) { console.log(`  ! ${name}: marker ${n} not found`); continue; }
    const b = doc(raw);
    const x = (b.x - region.x) / region.width * 100, y = (b.y + b.height / 2 - region.y) / region.height * 100;
    if (x < 0 || x > 100 || y < 0 || y > 100) { console.log(`  ! ${name}: marker ${n} is outside the picture`); continue; }
    list.push({ n, x: +x.toFixed(2), y: +y.toFixed(2) });
  }
  pins[name] = { w: Math.round(region.width), h: Math.round(region.height), pins: list };
  await p.screenshot({ path: here(`./img/${name}.jpg`), type: 'jpeg', quality: 84, fullPage: true, clip: region });
  writeFileSync(here(`./aria/${name}.txt`), await p.locator('body').ariaSnapshot().catch(() => ''));
  console.log('  ✓', name, list.length ? `(${list.length} pins)` : '');
}
const role = (p, r, name) => p.getByRole(r, { name, exact: false });
const exact = (p, r, name) => p.getByRole(r, { name, exact: true });
const label = (p, l) => p.getByLabel(l, { exact: true });
const text = (p, t) => p.getByText(t, { exact: false });
async function pick(p, name, query) {
  const box = p.getByRole('combobox', { name, exact: true }).first();
  await box.click(); await box.fill(query);
  await p.getByRole('option', { name: new RegExp(query, 'i') }).first().click();
}
const contact = (p, name, value) => p.getByRole('combobox', { name, exact: true }).first().selectOption({ label: value });
const choose = (p, name, index) => p.getByRole('combobox', { name, exact: true }).first().selectOption({ index });
async function step(label, fn) { try { await fn(); } catch (e) { console.log(`  ! ${label}: ${e.message.split('\n')[0]}`); } }

// ---- signed out ----
await step('sign-in', async () => { await go(page, '/'); await shot(page, 'sign-in', [[1, page.getByLabel('Email address')], [2, page.getByLabel('Password', { exact: true })], [3, exact(page, 'button', 'Sign in')], [4, text(page, 'Forgot password')]], { area: '.signin-card' }); });
await signIn(page);
// ---- sample records the screenshots need ----
const me = await api('GET', '/me');
const contacts = await api('GET', '/contacts');
const products = await api('GET', '/products');
const warehouses = await api('GET', '/warehouses');
const who = (n) => contacts.find(c => c.name === n).id;
const sku = (s) => products.find(x => x.sku === s).id;
const docs = await api('GET', '/documents');
const firstSale = docs.filter(d => d.kind === 'sale' && d.status === 'posted').at(-1);
let ret, draft, quote;
await step('records', async () => {
  ret = await post({ kind: 'sale_return', date: me.today, contact_id: firstSale.contact_id, warehouse_id: firstSale.warehouse_id, reference_id: firstSale.id, lines: [{ product_id: firstSale.payload.lines[0].product_id, quantity: '1' }], notes: 'One bag arrived torn' });
  draft = await api('POST', '/documents', { kind: 'sale', date: me.today, contact_id: who('Annapurna Stores'), warehouse_id: warehouses[0].id, notes: 'Deliver on Friday',
    lines: [{ product_id: sku('RICE-25'), quantity: '4', unit_price: '2150' }, { product_id: sku('OIL-01'), quantity: '12', unit_price: '265', discount: '120' }] });
  quote = await post({ kind: 'quotation', date: me.today, contact_id: who('Everest Retail'), warehouse_id: warehouses[0].id, lines: [{ product_id: sku('TEA-05'), quantity: '20', unit_price: '380' }], notes: 'Festival gift packs' });
  await api('PUT', `/documents/${quote.id}/job`, { status: 'printing', delivery_date: null });
  const q2 = await post({ kind: 'quotation', date: me.today, contact_id: who('Newa Supermarket'), warehouse_id: warehouses[0].id, lines: [{ product_id: sku('SUG-01'), quantity: '50', unit_price: '110' }] });
  await api('PUT', `/documents/${q2.id}/job`, { status: 'received', delivery_date: null });
});
const all = await api('GET', '/documents');
const openSale = all.find(d => d.kind === 'sale' && d.status === 'posted' && Number(d.outstanding) > 0);
const receipt = all.find(d => d.kind === 'receipt' && d.status === 'posted');

const company = me.company;
const setVat = (on) => api('PUT', '/company', { name: company.name, pan: company.pan || '', address: company.address || '', phone: company.phone || '', email: company.email || '', invoice_note: company.invoice_note || '', vat_registered: on });

// ---- getting around ----
await step('overview', async () => {
  await go(page, '/');
  await shot(page, 'overview', [[1, page.locator('.sidebar nav')], [2, page.locator('.global-search')], [3, role(page, 'button', 'Switch calendar')], [4, exact(page, 'button', 'नेपाली')], [5, role(page, 'heading', 'Cash and bank')], [6, role(page, 'link', 'Record receipt')], [7, role(page, 'link', 'New invoice')]]);
  await text(page, 'Collect first').first().scrollIntoViewIfNeeded(); await page.evaluate(() => scrollBy(0, -90));
  await shot(page, 'overview-collect', [[1, role(page, 'heading', 'Collect first')], [2, role(page, 'heading', 'Supplier payments')], [3, role(page, 'heading', 'Reorder soon')]], { area: '#main', top: role(page, 'heading', 'Collect first'), maxH: 640, pad: 40 });
});

// ---- setting up ----
await step('settings-company', async () => {
  await go(page, '/settings?tab=company');
  await shot(page, 'settings-company', [[1, role(page, 'heading', 'Company details')], [2, label(page, 'Company is VAT registered')], [3, role(page, 'heading', 'Accounting style')], [4, role(page, 'heading', 'Branches & warehouses')]], { area: '#main', maxH: 1500 });
});
await step('settings-team', async () => {
  await go(page, '/settings?tab=team');
  await label(page, 'Full name').fill('Sita Gurung'); await label(page, 'Email address').fill('sita@example.np');
  await shot(page, 'settings-team', [[1, label(page, 'Full name')], [2, label(page, 'Role')], [3, label(page, 'Initial password')], [4, exact(page, 'button', 'Add member')]], { area: '#main', maxH: 1100 });
});
await step('contact-add', async () => {
  await go(page, '/contacts'); await exact(page, 'button', 'Add contact').first().click();
  await label(page, 'Contact name').fill('Sagarmatha Kirana Pasal'); await label(page, 'Phone').fill('9841000000'); await label(page, 'Address').fill('Baneshwor, Kathmandu'); await label(page, 'Credit days').fill('15');
  await shot(page, 'contact-add', [[1, label(page, 'Contact name')], [2, label(page, 'Contact type')], [3, label(page, 'Credit days')], [4, exact(page, 'button', 'Save contact')]], { area: '.modal' });
});
await step('contact-statement', async () => {
  await go(page, `/contacts/${firstSale.contact_id}`);
  await shot(page, 'contact-statement', [[1, role(page, 'heading', 'Customer statement')], [2, exact(page, 'button', 'Ledger')], [3, role(page, 'link', 'Record payment')]], { area: '#main', maxH: 900 });
});
await step('product-add', async () => {
  await go(page, '/inventory'); await exact(page, 'button', 'Add product').first().click();
  await label(page, 'Product name').fill('Beaten rice (chiura) · 1 kg'); await label(page, 'SKU').fill('CHI-01'); await label(page, 'Category').fill('Grains');
  await label(page, 'Base unit').fill('packet'); await label(page, 'Sale price (NPR)').fill('140'); await label(page, 'Reorder level').fill('20');
  await shot(page, 'product-add', [[1, label(page, 'Product name')], [2, label(page, 'SKU')], [3, label(page, 'Sale price (NPR)')], [4, label(page, 'Reorder level')], [5, role(page, 'checkbox', 'Service or made-to-order')], [6, exact(page, 'button', 'Save product')]], { area: '.modal', maxH: 2400 });
});
await step('inventory', async () => {
  await go(page, '/inventory');
  await shot(page, 'inventory', [[1, role(page, 'link', 'Receive stock')], [2, role(page, 'link', 'Adjust stock')], [3, role(page, 'link', 'Transfer stock')], [4, role(page, 'checkbox', 'Low stock only')]], { area: '#main', maxH: 1400 });
});
await step('imports', async () => {
  await go(page, '/settings?tab=imports');
  await shot(page, 'settings-imports', [[1, label(page, 'Import type')], [2, role(page, 'link', 'Download template')], [3, exact(page, 'button', 'Preview import')]], { area: '#main', maxH: 900 });
});

// ---- selling ----
await step('sale-new', async () => {
  await setVat(true);
  try {
  await go(page, '/new/sale');
  await contact(page, 'Customer', 'Annapurna Stores');
  await page.getByRole('radio', { name: 'Not paid yet' }).check();
  await shot(page, 'sale-new', [[1, role(page, 'combobox', 'Customer')], [2, label(page, 'Transaction date (AD)')], [3, label(page, 'Due date (AD)')], [4, page.getByRole('radio', { name: 'Cash' })], [5, role(page, 'checkbox', 'Track as a job')]], { area: '#main', maxH: 760 });
  await pick(page, 'Product 1', 'Basmati'); await label(page, 'Quantity 1').fill('5');
  await exact(page, 'button', 'Add line').click(); await pick(page, 'Product 2', 'Sunflower'); await label(page, 'Quantity 2').fill('12');
  await label(page, 'Discount 2').fill('5'); await page.getByRole('button', { name: '%', exact: true }).nth(1).click();
  await label(page, 'Add 13% VAT').check();
  const lines = page.getByRole('heading', { name: 'Products', exact: true }).locator('xpath=ancestor::section[1]');
  await lines.scrollIntoViewIfNeeded();
  await shot(page, 'sale-lines', [[1, role(page, 'combobox', 'Product 1')], [2, label(page, 'Quantity 1')], [3, label(page, 'Unit 1')], [4, label(page, 'Discount 2')], [5, exact(page, 'button', 'Add line')], [6, label(page, 'Bill discount')], [7, label(page, 'Add 13% VAT')], [8, page.locator('.bill-breakdown')]], { area: 'section:has(h2:text-is("Products"))', maxH: 1200 });
  await exact(page, 'button', 'Save draft').scrollIntoViewIfNeeded();
  await label(page, 'Notes').fill('Deliver to the Kalimati shop on Friday');
  await shot(page, 'sale-save', [[1, label(page, 'Notes')], [2, exact(page, 'button', 'Save draft')]], { area: 'section:has(textarea)', maxH: 600 });
  } finally { await setVat(false); }
});
await step('sale-draft', async () => {
  await go(page, `/documents/${draft.id}`);
  await shot(page, 'sale-draft', [[1, role(page, 'heading', 'Draft transaction')], [2, exact(page, 'button', 'Post transaction')], [3, role(page, 'link', 'Edit draft')]], { area: '#main', maxH: 820 });
});
await step('sale-posted', async () => {
  await go(page, `/documents/${openSale.id}`);
  await shot(page, 'sale-posted', [[1, role(page, 'link', 'Download PDF')], [2, exact(page, 'button', 'Print (A4)')], [3, role(page, 'link', 'Record payment')], [4, role(page, 'link', 'Create return')]], { area: '#main', maxH: 1100 });
});
await step('receipt-new', async () => {
  await go(page, `/new/receipt?reference=${openSale.id}`);
  await choose(page, 'Paid with', 1);
  await shot(page, 'receipt-new', [[1, role(page, 'combobox', 'Customer')], [2, label(page, 'Amount (NPR)')], [3, label(page, 'Paid with')], [4, label(page, 'Invoice to settle (optional)')], [5, label(page, 'Allocation amount')]], { area: '#main', maxH: 1200 });
});
await step('jobs', async () => {
  await go(page, '/jobs');
  await shot(page, 'jobs', [[1, role(page, 'heading', 'Received')], [2, role(page, 'button', 'Move to')], [3, role(page, 'link', 'New job invoice')]], { area: '#main', maxH: 760 });
  await go(page, `/documents/${quote.id}`);
  await shot(page, 'quotation', [[1, role(page, 'heading', 'Job status')], [2, role(page, 'link', 'Convert to invoice')], [3, role(page, 'link', 'Record advance payment')], [4, exact(page, 'button', 'Job ticket')]], { area: '#main', maxH: 1100 });
});

// ---- buying ----
await step('purchases', async () => {
  await go(page, '/purchases');
  await shot(page, 'purchases', [[1, role(page, 'link', 'New purchase order')], [2, exact(page, 'link', 'Goods receipt')], [3, exact(page, 'link', 'Supplier bill')], [4, exact(page, 'link', 'Supplier payment')]], { area: '#main', maxH: 760 });
});
await step('goods-receipt', async () => {
  await go(page, '/new/goods_receipt');
  await contact(page, 'Supplier', 'Nepal Agro Suppliers'); await pick(page, 'Product 1', 'sugar'); await label(page, 'Quantity 1').fill('2'); await label(page, 'Unit 1').selectOption({ index: 1 }).catch(() => {}); await label(page, 'Unit price 1').fill('2300');
  await shot(page, 'goods-receipt', [[1, role(page, 'combobox', 'Supplier')], [2, label(page, 'Warehouse')], [3, role(page, 'combobox', 'Product 1')], [4, label(page, 'Unit 1')], [5, label(page, 'Unit price 1')]], { area: '#main', maxH: 1300 });
});
await step('bill', async () => {
  await go(page, '/new/purchase_bill');
  await contact(page, 'Supplier', 'Nepal Agro Suppliers'); await choose(page, 'Original document', 1);
  await shot(page, 'bill', [[1, role(page, 'combobox', 'Supplier')], [2, label(page, 'Original document')], [3, label(page, 'Due date (AD)')]], { area: '#main', maxH: 900 });
});
await step('payment', async () => {
  await go(page, '/new/payment');
  await contact(page, 'Supplier', 'Nepal Agro Suppliers'); await label(page, 'Amount (NPR)').fill('25000'); await choose(page, 'Paid from', 1);
  await shot(page, 'payment', [[1, role(page, 'combobox', 'Supplier')], [2, label(page, 'Amount (NPR)')], [3, label(page, 'Paid from')], [4, label(page, 'Invoice to settle (optional)')]], { area: '#main', maxH: 1200 });
});

// ---- returns and corrections ----
await step('return', async () => {
  await go(page, `/documents/${ret.id}`);
  await shot(page, 'return', [[1, role(page, 'link', 'View original')], [2, role(page, 'link', 'Refund customer')]], { area: '#main', maxH: 1000 });
  await go(page, `/new/payment?refund=${ret.id}`);
  await shot(page, 'refund', [[1, role(page, 'heading', 'Refund to customer')], [2, label(page, 'Amount (NPR)')], [3, label(page, 'Paid from')]], { area: '#main', maxH: 1000 });
});
await step('reverse', async () => {
  await go(page, `/documents/${receipt.id}`);
  await shot(page, 'reverse', [[1, exact(page, 'button', 'Reverse payment')], [2, role(page, 'heading', 'Allocate an advance')]], { area: '#main', maxH: 1000 });
});

// ---- money and reports ----
await step('accounting', async () => {
  await go(page, '/accounting');
  await shot(page, 'accounting', [[1, page.locator('.money-tiles')], [2, exact(page, 'button', 'Cash')], [3, role(page, 'link', 'Record expense')]], { area: '#main', maxH: 1000 });
  await go(page, '/new/expense');
  await label(page, 'Amount (NPR)').fill('3200'); await choose(page, 'Expense category', 1); await label(page, 'Notes').fill('Shop electricity bill, Mangsir');
  await shot(page, 'expense', [[1, label(page, 'Amount (NPR)')], [2, label(page, 'Paid from')], [3, label(page, 'Expense category')]], { area: '#main', maxH: 1100 });
});
await step('reports', async () => {
  await go(page, '/reports');
  await shot(page, 'reports', [[1, page.locator('.report-nav')], [2, label(page, 'From (AD)')], [3, role(page, 'link', 'Export CSV')], [4, exact(page, 'button', 'Print')]], { area: '#main', maxH: 1000 });
});
await step('insights', async () => {
  await go(page, '/insights');
  await shot(page, 'insights', [[1, label(page, 'Your business question')], [2, role(page, 'button', 'Which customers should I follow up with?')], [3, role(page, 'heading', 'Signals worth your attention')]], { area: '#main', maxH: 1100 });
});

// ---- keeping the books safe ----
await step('backup', async () => {
  await go(page, '/'); await exact(page, 'button', 'Excel backup').first().click();
  await shot(page, 'backup', [[1, exact(page, 'button', 'Download Excel file')], [2, role(page, 'heading', 'Keep a file on this computer updated')]], { area: '.modal', maxH: 1200 });
});
await step('periods', async () => {
  await go(page, '/settings?tab=periods');
  await shot(page, 'periods', [[1, label(page, 'Lock through (AD)')], [2, role(page, 'checkbox', 'I reviewed the reports')], [3, exact(page, 'button', 'Lock period')]], { area: '#main', maxH: 800 });
});
await step('account', async () => {
  await go(page, '/settings?tab=account');
  await shot(page, 'account', [[1, role(page, 'heading', 'Change your password')], [2, role(page, 'heading', 'Language')], [3, role(page, 'heading', 'Appearance')]], { area: '#main', maxH: 1200 });
});

// ---- phone ----
await step('phone', async () => {
  const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, colorScheme: 'light', locale: 'en-GB', timezoneId: 'Asia/Kathmandu' });
  const p = await phone.newPage(); await signIn(p);
  await go(p, '/'); await shot(p, 'phone-overview');
  await go(p, '/new/sale'); await shot(p, 'phone-sale');
  await phone.close();
});

writeFileSync(here('./pins.json'), JSON.stringify(pins, null, 1));
await browser.close();
console.log(`Done: ${Object.keys(pins).length} screenshots.`);
