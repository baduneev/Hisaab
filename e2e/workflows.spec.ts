import { test, expect } from '@playwright/test';

test.afterEach(async ({page},info)=>{
  if(info.status!==info.expectedStatus){
    const invalid=await page.locator('.editor-form :invalid').evaluateAll(elements=>elements.map(element=>({tag:element.tagName,id:element.id,message:(element as HTMLInputElement).validationMessage})));
    await info.attach('invalid-fields',{body:JSON.stringify(invalid),contentType:'application/json'});
  }
});

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  await page.getByLabel('Email address').fill('owner@hisaab.demo');
  await page.getByLabel('Password', { exact: true }).fill('Hisaab-demo-2026!');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening), / })).toBeVisible();
});

/** Searches the invoice line's product picker and chooses the first match. */
async function pickProduct(page: import('@playwright/test').Page, line: number, query: string) {
  const box = page.getByRole('combobox', { name: `Product ${line}`, exact: true });
  await box.click();
  await box.fill(query);
  await page.getByRole('option', { name: new RegExp(query, 'i') }).first().click();
}

test('owner can inspect collection evidence and create a contact', async ({ page }) => {
  await page.getByRole('link', { name: 'Contacts', exact: true }).click();
  await page.getByRole('button', { name: 'Add contact' }).click();
  const name = `Browser customer ${Date.now()}`;
  await page.getByLabel('Contact name').fill(name);
  await page.getByRole('button', { name: 'Save contact' }).click();
  await expect(page.getByText(name, { exact: true }).first()).toBeVisible();
  await page.getByText(name, { exact: true }).first().click();
  await expect(page.getByRole('heading', { name: 'Customer statement' })).toBeVisible();
});

test('bilingual navigation and mobile layout remain usable', async ({ page }) => {
  await page.getByRole('button', { name: 'नेपाली' }).click();
  await expect(page.getByRole('heading', { level: 1, name: /^शुभ / })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator('.sales-chart')).toBeVisible();
  await expect(page.locator('.collection-panel tbody tr').first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await expect(page.getByRole('navigation', { name: 'छिटो नेभिगेसन' })).toBeVisible();
  await page.getByRole('button', { name: 'थप', exact: true }).click();
  await expect(page.getByRole('link', { name: 'बिक्री', exact: true })).toBeVisible();
});

test('invoice draft survives a reload and posts once', async ({ page }) => {
  await page.getByRole('link', { name: 'Sales', exact: true }).click();
  await page.getByRole('link', { name: 'New invoice', exact: true }).click();
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Pokhara Mart' });
  await pickProduct(page, 1, 'Basmati');
  await page.getByLabel('Quantity 1').fill('1');
  await page.getByLabel('Notes').fill('Browser verified draft');
  await page.reload();
  await expect(page.getByLabel('Notes')).toHaveValue('Browser verified draft');
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Post transaction', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Post transaction', exact: true }).click();
  await expect(page.getByText('Posted', { exact: true }).first()).toBeVisible();
  await expect(page.getByRole('link', { name: 'Download PDF' })).toBeVisible();
});

test('reports and AI explanations open supporting records', async ({ page }) => {
  await page.getByRole('link', { name: 'Reports', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Profit & loss', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Inventory valuation', exact: true }).click();
  await expect(page.getByText('Total inventory value', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: /Insights/ }).click();
  await page.getByRole('button', { name: 'Which customers should I follow up with?' }).click();
  await expect(page.getByRole('heading', { name: 'What your records show' })).toBeVisible();
  await expect(page.locator('.evidence-links a').first()).toBeVisible();
});

test('offline drafts survive and financial posting waits for a connection', async ({ page, context }) => {
  await page.goto('/new/expense');
  await page.getByLabel('Notes').fill('Offline expense recovery');
  await context.setOffline(true);
  await expect(page.getByText(/You are offline/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save draft', exact: true })).toBeDisabled();
  await context.setOffline(false);
  await page.reload();
  await expect(page.getByLabel('Notes')).toHaveValue('Offline expense recovery');
  await expect(page.getByRole('button', { name: 'Save draft', exact: true })).toBeEnabled();
});

test('capture desktop and mobile with no application crashes', async ({ page }, testInfo) => {
  const crashes: string[] = [];
  page.on('pageerror', error => crashes.push(error.message));
  await page.setViewportSize({ width: 1440, height: 1000 });
  await expect(page.locator('.sales-chart')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('overview-desktop.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: testInfo.outputPath('overview-mobile.png'), fullPage: true });
  await page.getByRole('button', { name: 'नेपाली' }).click();
  await page.screenshot({ path: testInfo.outputPath('overview-nepali.png'), fullPage: true });
  expect(crashes).toEqual([]);
});

test('restored invoice waits for warehouse choices before it can be saved',async({page})=>{
  await page.goto('/new/sale');
  await page.getByLabel('Customer', { exact: true }).selectOption({label:'Pokhara Mart'});
  await pickProduct(page, 1, 'Basmati');
  await page.getByLabel('Notes').fill('Slow warehouse restoration');
  await page.route('**/api/v1/warehouses',async route=>{await new Promise(resolve=>setTimeout(resolve,2000));await route.continue();});
  await page.reload();
  await expect(page.getByLabel('Notes')).toHaveValue('Slow warehouse restoration');
  await expect(page.getByRole('button',{name:'Save draft',exact:true})).toBeDisabled();
  await expect(page.getByRole('button',{name:'Save draft',exact:true})).toBeEnabled();
});

test('new sale defaults to walk-in and can create a made-to-order item from search', async ({ page }) => {
  await page.goto('/new/sale');
  await expect(page.getByLabel('Customer', { exact: true })).toHaveValue(/.+/);
  const box = page.getByRole('combobox', { name: 'Product 1', exact: true });
  await box.click();
  await box.fill('Wedding card print');
  await page.getByRole('option', { name: /Create/ }).click();
  await page.getByLabel('Service or made-to-order').check();
  await expect(page.getByLabel(/Stock on hand/)).toHaveCount(0);
});

test('print shop flow: add stock, invoice tracked as a job, A4 print', async ({ page }) => {
  const sku = 'E2E-' + Date.now().toString(36);
  await page.goto('/inventory');
  await page.getByRole('button', { name: 'Add product' }).click();
  await page.getByLabel('Product name', { exact: true }).fill('Shield ' + sku);
  await page.getByLabel('SKU', { exact: true }).fill(sku);
  await page.getByLabel('Sale price (NPR)').fill('900');
  await page.getByRole('button', { name: 'Save product' }).click();
  await page.getByPlaceholder(/Search products/).fill(sku);
  const row = page.getByRole('row').filter({ hasText: sku });
  await expect(row.getByRole('cell', { name: 'Out of stock' })).toBeVisible();
  await row.getByRole('button', { name: 'Add stock' }).click();
  await page.getByLabel(/^Quantity/).fill('5');
  await page.getByLabel(/Cost per unit/).fill('400');
  await page.locator('.modal').getByRole('button', { name: 'Add stock' }).click();
  await expect(row.getByRole('cell', { name: 'In stock' })).toBeVisible();

  await page.goto('/new/sale');
  const box = page.getByRole('combobox', { name: 'Product 1', exact: true });
  await box.click(); await box.fill(sku);
  await page.getByRole('option', { name: new RegExp(sku) }).click();
  await page.getByLabel(/Job details/).fill('Engraved plate ' + sku);
  await page.getByLabel(/Track as a job/).check();
  await page.getByRole('button', { name: /Save draft/ }).click();
  await expect(page.getByRole('heading', { name: 'Job status' })).toBeVisible();
  await expect(page.getByText('Engraved plate ' + sku)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Print (A4)' })).toBeVisible();
  const id = page.url().split('/').pop();
  const pdf = await page.request.get(`/api/v1/documents/${id}/pdf?inline=true`);
  expect(pdf.headers()['content-disposition']).toContain('inline');
  await page.goto('/jobs');
  await expect(page.locator('.job-items', { hasText: `Shield ${sku} (Engraved plate` })).toBeVisible();
});

test('quotation takes an advance, converts to an invoice, and the advance is applied', async ({ page }) => {
  await page.goto('/new/quotation');
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Pokhara Mart' });
  const box = page.getByRole('combobox', { name: 'Product 1', exact: true });
  await box.click(); await box.fill('Basmati'); await page.getByRole('option', { name: /Basmati/ }).first().click();
  await page.getByLabel('Quantity 1').fill('2');
  await page.getByRole('button', { name: /Save draft/ }).click();
  await expect(page.getByRole('button', { name: 'Post transaction' })).toBeVisible();
  await page.getByRole('button', { name: 'Post transaction' }).click();
  await expect(page.getByText('Posted', { exact: true }).first()).toBeVisible();
  const quoteUrl = page.url();
  await page.getByRole('link', { name: 'Record advance payment' }).click();
  await expect(page.getByText(/Advance payment for/)).toBeVisible();
  await page.getByLabel(/^Amount/).fill('1000');
  await page.getByRole('button', { name: /Save draft/ }).click();
  await page.getByRole('button', { name: 'Post transaction' }).click();
  await expect(page.getByText('Posted', { exact: true }).first()).toBeVisible();
  await page.goto(quoteUrl);
  await expect(page.getByText('Advance received')).toBeVisible();
  await page.getByRole('link', { name: 'Convert to invoice' }).click();
  await expect(page.getByText(/Converting/)).toBeVisible();
  await expect(page.getByLabel('Customer', { exact: true })).toHaveValue(/.+/);
  await page.getByRole('button', { name: /Save draft/ }).click();
  await page.getByRole('button', { name: 'Post transaction' }).click();
  await expect(page.getByText('Posted', { exact: true }).first()).toBeVisible();
  await expect(page.getByText(/Made from quotation/)).toBeVisible();
  await expect(page.getByText('Pokhara Mart').first()).toBeVisible();
  const id = page.url().split('/').pop();
  const invoice = await (await page.request.get(`/api/v1/documents/${id}`)).json();
  expect(Number(invoice.total) - Number(invoice.outstanding)).toBe(1000);
});

test('quantity arrows step by whole numbers and decimals can still be typed', async ({ page }) => {
  await page.goto('/new/sale');
  const qty = page.getByLabel('Quantity 1');
  await qty.fill('2'); await qty.press('ArrowUp');
  await expect(qty).toHaveValue('3');
  await qty.fill('2.5');
  await expect(qty).toHaveValue('2.5');
  expect(await qty.evaluate((el: HTMLInputElement) => el.checkValidity())).toBe(true);
});
