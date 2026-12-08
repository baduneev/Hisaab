// Checks WCAG text contrast on every main screen, in light and dark themes, at phone and desktop sizes.
// Usage: node scripts/contrast-audit.mjs [baseURL]   (needs a demo API serving the built app)
import { chromium } from '@playwright/test';
import fs from 'node:fs';

const base = process.argv[2] || 'http://127.0.0.1:8018';
const audit = fs.readFileSync(new URL('./contrast-check.js', import.meta.url), 'utf8');
const routes = ['/', '/sales', '/purchases', '/contacts', '/inventory', '/accounting', '/reports', '/insights', '/settings', '/new/sale', '/new/purchase', '/new/receipt', '/search?q=rice', '/jobs'];
const browser = await chromium.launch();
let failures = 0;
for (const theme of ['light', 'dark']) for (const [w, h] of [[375, 812], [1440, 900]]) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, reducedMotion: 'reduce' });
  await ctx.addInitScript(t => { localStorage.setItem('hisaab.theme', t); document.documentElement.dataset.theme = t; }, theme);
  const page = await ctx.newPage();
  const login = await page.request.post(base + '/api/v1/auth/login', { data: { email: 'owner@hisaab.demo', password: 'Hisaab-demo-2026!' } });
  if (!login.ok()) throw new Error('demo login failed ' + login.status());
  const check = async label => { await page.waitForTimeout(400); const r = await page.evaluate(audit); if (r !== 'OK') { failures++; console.log(`\n[${theme} ${w}px] ${label}\n${r}`); } };
  for (const route of routes) {
    await page.goto(base + route); await page.waitForLoadState('networkidle');
    await check(route);
  }
  // Open states: product search list, new-customer box, add/edit product modal.
  await page.goto(base + '/new/sale'); await page.waitForLoadState('networkidle');
  const box = page.getByRole('combobox', { name: 'Product 1', exact: true });
  await box.waitFor({ timeout: 20000 });
  await box.click(); await check('picker open (empty query)');
  await box.fill('ric'); await check('picker with results');
  await page.keyboard.press('Escape');
  await page.getByLabel('Customer', { exact: true }).selectOption({ value: '__new' }).catch(() => {});
  await check('new customer box');
  await page.goto(base + '/inventory'); await page.waitForLoadState('networkidle');
  const edit = page.getByRole('button', { name: /^Edit / }).first();
  if (await edit.count()) { await edit.click(); await check('edit product modal'); await page.keyboard.press('Escape'); }
  // Price rules: the product form's size and quantity options, and the calculators on an invoice line.
  await page.getByRole('button', { name: 'Add product' }).click();
  await page.getByRole('button', { name: 'By size' }).click(); await check('product priced by size');
  await page.getByRole('button', { name: 'By quantity' }).click(); await check('product priced by quantity');
  await page.keyboard.press('Escape');
  const tag = `${theme}-${w}-${Date.now().toString(36)}`;
  for (const [sku, pricing] of [[`AUD-A-${tag}`, { method: 'area', area_unit: 'sqft' }], [`AUD-T-${tag}`, { method: 'tiers', tiers: [{ min_quantity: '100', unit_price: '2' }, { min_quantity: '500', unit_price: '1.5' }] }]]) {
    const made = await page.request.post(base + '/api/v1/products', { data: { name: `Audit ${sku}`, sku, unit: 'sq ft', sale_price: '25', track_stock: false, pricing } });
    if (!made.ok()) throw new Error('could not add audit product ' + made.status());
  }
  await page.goto(base + '/new/quotation'); await page.waitForLoadState('networkidle');
  for (const [line, sku] of [[1, `AUD-A-${tag}`], [2, `AUD-T-${tag}`]]) {
    if (line === 2) await page.getByRole('button', { name: /Add line/ }).click();
    const pick = page.getByRole('combobox', { name: `Product ${line}`, exact: true });
    await pick.click(); await pick.fill(sku); await page.getByRole('option', { name: new RegExp(sku) }).first().click();
  }
  await page.getByLabel('Width 1').fill('10'); await page.getByLabel('Height 1').fill('4'); await page.getByLabel('Quantity 2').fill('600');
  await check('invoice line calculators');
  await ctx.close();
}
await browser.close();
console.log(failures ? `\n${failures} screen(s) with low-contrast text` : 'All screens pass');
process.exit(failures ? 1 : 0);
