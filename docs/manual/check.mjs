import { chromium } from '@playwright/test';
import { pathToFileURL } from 'node:url';
const url = pathToFileURL(process.argv[2]).href;
const out = process.argv[3];
const b = await chromium.launch();
for (const [w, h, scheme] of [[360, 800, 'light'], [768, 1024, 'light'], [1440, 900, 'light'], [1440, 900, 'dark']]) {
  const p = await (await b.newContext({ viewport: { width: w, height: h }, colorScheme: scheme })).newPage();
  const errs = []; p.on('console', m => { if (['error', 'warning'].includes(m.type())) errs.push(m.text()); }); p.on('pageerror', e => errs.push(String(e)));
  await p.goto(url); await p.evaluate(async () => { for (const i of document.images) { i.loading = 'eager'; } await Promise.all([...document.images].map(i => i.decode().catch(() => {}))); });
  const sw = await p.evaluate(() => document.documentElement.scrollWidth);
  await p.screenshot({ path: `${out}/manual-${w}-${scheme}.png`, fullPage: true });
  await p.screenshot({ path: `${out}/manual-${w}-${scheme}-top.png` });
  console.log(w, scheme, 'scrollWidth', sw, 'errors', errs);
  if (w === 1440 && scheme === 'light') {
    try { const { default: AxeBuilder } = await import(process.env.AXE_PATH || '@axe-core/playwright'); const r = await new AxeBuilder({ page: p }).analyze(); console.log('axe', r.violations.map(v => `${v.impact} ${v.id} x${v.nodes.length}`)); } catch (e) { console.log('axe unavailable', e.message); }
  }
  await p.close();
}
await b.close();
