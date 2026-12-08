// Prints index.html to Hisaab-user-manual.pdf (A4).
import { chromium } from '@playwright/test';
import { pathToFileURL, fileURLToPath } from 'node:url';
const dir = fileURLToPath(new URL('.', import.meta.url));
const b = await chromium.launch();
const p = await (await b.newContext({ colorScheme: 'light' })).newPage();
await p.goto(pathToFileURL(dir + 'index.html').href);
await p.evaluate(async () => { for (const i of document.images) i.loading = 'eager'; await Promise.all([...document.images].map(i => i.decode().catch(() => {}))); await document.fonts.ready; });
await p.pdf({ path: dir + 'Hisaab-user-manual.pdf', format: 'A4', printBackground: true, margin: { top: '14mm', bottom: '16mm', left: '14mm', right: '14mm' },
  displayHeaderFooter: true, headerTemplate: '<span></span>',
  footerTemplate: '<div style="font:8px sans-serif;color:#587063;width:100%;text-align:center">Hisaab user manual, page <span class="pageNumber"></span> of <span class="totalPages"></span></div>' });
await b.close();
console.log('ok');
