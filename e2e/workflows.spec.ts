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
  await page.getByLabel('Viewing warehouse').selectOption({ label: 'Kathmandu warehouse' });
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
  await page.route('**/api/v1/warehouses*',async route=>{await new Promise(resolve=>setTimeout(resolve,2000));await route.continue();});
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

test('size-priced banner works out square feet, prints a job ticket without prices', async ({ page }) => {
  const sku = 'FLX-' + Date.now().toString(36);
  await page.goto('/inventory');
  await page.getByRole('button', { name: 'Add product' }).click();
  await page.getByLabel('Product name', { exact: true }).fill('Flex banner ' + sku);
  await page.getByLabel('SKU', { exact: true }).fill(sku);
  await page.getByText('Service or made-to-order').click();
  await page.getByRole('button', { name: 'By size' }).click();
  await expect(page.getByLabel('Base unit')).toHaveValue('sq ft');
  await page.getByLabel('Rate per sq ft (NPR)').fill('25');
  await page.getByRole('button', { name: 'Save product' }).click();
  await expect(page.locator('.modal')).toHaveCount(0);

  await page.goto('/new/sale');
  await pickProduct(page, 1, sku);
  await page.getByLabel('Width 1').fill('10');
  await page.getByLabel('Height 1').fill('4');
  await page.getByLabel('Copies 1').fill('2');
  await expect(page.getByLabel('Quantity 1')).toHaveValue('80');
  await expect(page.locator('.calc-result')).toContainText('Rs. 2,000');
  await expect(page.getByLabel('Job details 1')).toHaveValue('10 × 4 ft, 2 copies');
  // Inches convert to square feet: 36 x 24 in = 6 sq ft.
  await page.getByLabel('Measured in 1').selectOption('in');
  await page.getByLabel('Width 1').fill('36'); await page.getByLabel('Height 1').fill('24'); await page.getByLabel('Copies 1').fill('1');
  await expect(page.getByLabel('Quantity 1')).toHaveValue('6');
  await page.getByLabel('Job details 1').fill(await page.getByLabel('Job details 1').inputValue() + '; eyelets');
  await page.getByLabel('Width 1').fill('48');
  await expect(page.getByLabel('Job details 1')).toHaveValue('48 × 24 in; eyelets');
  await page.getByRole('button', { name: /Save draft/ }).click();
  await expect(page.getByRole('button', { name: 'Job ticket' })).toBeVisible();
  const id = page.url().split('/').pop();
  const ticket = await page.request.get(`/api/v1/documents/${id}/ticket?inline=true`);
  expect(ticket.status()).toBe(200);
  expect(ticket.headers()['content-type']).toContain('application/pdf');
});

test('quantity prices follow the quantity until a price is typed by hand', async ({ page }) => {
  const sku = 'VC-' + Date.now().toString(36);
  await page.goto('/inventory');
  await page.getByRole('button', { name: 'Add product' }).click();
  await page.getByLabel('Product name', { exact: true }).fill('Visiting cards ' + sku);
  await page.getByLabel('SKU', { exact: true }).fill(sku);
  await page.getByText('Service or made-to-order').click();
  await page.getByRole('button', { name: 'By quantity' }).click();
  await page.getByLabel(/Price each, below/).fill('3');
  await page.getByLabel(/^From quantity .* 1$/).fill('100'); await page.getByLabel('Price each (NPR) 1').fill('2');
  await page.getByRole('button', { name: 'Add quantity price' }).click();
  await page.getByLabel(/^From quantity .* 2$/).fill('500'); await page.getByLabel('Price each (NPR) 2').fill('1.6');
  await page.getByRole('button', { name: 'Save product' }).click();
  await expect(page.locator('.modal')).toHaveCount(0);

  await page.goto('/new/quotation');
  await pickProduct(page, 1, sku);
  const qty = page.getByLabel('Quantity 1'), price = page.getByLabel('Unit price 1');
  await qty.fill('50'); await expect(price).toHaveValue('3');
  await qty.fill('100'); await expect(price).toHaveValue('2');
  await qty.fill('1000'); await expect(price).toHaveValue('1.6');
  await price.fill('1.5');
  await qty.fill('600'); await expect(price).toHaveValue('1.5');
  await page.getByRole('button', { name: 'Use Rs. 1.60 each' }).click();
  await expect(price).toHaveValue('1.6');
});

test('appearance can follow the device', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto('/settings?tab=account');
  await page.getByRole('button', { name: 'Light', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.getByRole('button', { name: 'Match device' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.emulateMedia({ colorScheme: 'light' });
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.reload();
  await expect(page.getByRole('button', { name: 'Match device' })).toHaveAttribute('aria-pressed', 'true');
});

test('units come from Settings; a new product gets a category and an SKU made for it', async ({ page }) => {
  await page.goto('/settings?tab=company');
  const units = page.getByRole('list', { name: 'Units' });
  await expect(units.getByText('piece', { exact: true })).toBeVisible();
  if (!(await units.getByText('quintal', { exact: true }).count())) {
    await page.getByLabel('Add a unit').fill('quintal');
    await page.getByRole('button', { name: 'Add', exact: true }).click();
    await page.getByRole('button', { name: 'Save units' }).click();
    await expect(page.getByText('Units saved.')).toBeVisible();
  }
  // Size pricing needs sq ft, so it has no remove button.
  await expect(units.getByRole('button', { name: 'Remove sq ft' })).toHaveCount(0);

  const stamp = Date.now().toString(36);
  await page.goto('/inventory');
  await page.getByRole('button', { name: 'Add product' }).click();
  await page.getByLabel('Product name', { exact: true }).fill('Cement bag ' + stamp);
  await page.getByLabel('Category').selectOption({ label: 'New category…' });
  await page.getByLabel('New category name').fill('Cement ' + stamp);
  await expect(page.getByLabel('SKU', { exact: true })).toHaveValue(/^CEM-\d{4}$/);
  const sku = await page.getByLabel('SKU', { exact: true }).inputValue();
  await page.getByLabel('Base unit', { exact: true }).selectOption('quintal');
  await page.getByLabel('Sale price (NPR)').fill('1200');
  await page.getByRole('button', { name: 'Save product' }).click();
  await expect(page.locator('.modal')).toHaveCount(0);
  await page.getByPlaceholder(/Search products/).fill(sku);
  const row = page.getByRole('row').filter({ hasText: sku });
  await expect(row).toContainText('Cement ' + stamp);
  await expect(row).toContainText('quintal');

  // The next product in that category offers it in the list and the next code.
  await page.getByRole('button', { name: 'Add product' }).click();
  await page.getByLabel('Category').selectOption({ label: 'Cement ' + stamp });
  await expect(page.getByLabel('SKU', { exact: true })).toHaveValue('CEM-' + String(Number(sku.slice(4)) + 1).padStart(4, '0'));
});
