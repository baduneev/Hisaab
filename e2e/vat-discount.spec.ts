import { test, expect, type Page } from '@playwright/test';

async function setVat(page: Page, on: boolean) {
  const me = await (await page.request.get('/api/v1/me')).json();
  const c = me.company;
  const r = await page.request.put('/api/v1/company', { data: { name: c.name, pan: c.pan || '', address: c.address || '', phone: c.phone || '', email: c.email || '', invoice_note: c.invoice_note || '', vat_registered: on } });
  expect(r.ok()).toBeTruthy();
}

async function product(page: Page, line: number, query: string) {
  const box = page.getByRole('combobox', { name: `Product ${line}`, exact: true });
  await box.click(); await box.fill(query);
  await page.getByRole('option', { name: new RegExp(query, 'i') }).first().click();
}

const row = (page: Page, label: string) => page.locator('.bill-breakdown div', { has: page.getByText(label, { exact: true }) }).locator('strong');

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  await page.getByLabel('Email address').fill('owner@hisaab.demo');
  await page.getByLabel('Password', { exact: true }).fill('Hisaab-demo-2026!');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toBeVisible();
  await page.getByLabel('Viewing warehouse').selectOption({ label: 'Kathmandu warehouse' });
  await setVat(page, true);
});

test.afterEach(async ({ page }) => { await setVat(page, false); });

test('percent discount shows rupees', async ({ page }) => {
  await page.goto('/new/sale');
  await product(page, 1, 'Basmati');
  await page.getByLabel('Quantity 1').fill('2');
  await page.getByLabel('Unit price 1').fill('1500');
  await page.getByRole('group', { name: 'Discount type 1' }).getByRole('button', { name: '%' }).click();
  await page.getByLabel('Discount 1').fill('10');
  await expect(page.getByText('= Rs. 300.00')).toBeVisible();
  await expect(row(page, 'Total')).toHaveText('Rs. 2,700.00');
});

test('bill discount spreads across lines', async ({ page }) => {
  await page.goto('/new/sale');
  await product(page, 1, 'Basmati');
  await page.getByLabel('Unit price 1').fill('1000');
  await page.getByRole('button', { name: 'Add line' }).click();
  await product(page, 2, 'Masoor');
  await page.getByLabel('Unit price 2').fill('3000');
  await page.getByRole('group', { name: 'Bill discount type' }).getByRole('button', { name: '%' }).click();
  await page.getByLabel('Bill discount', { exact: true }).fill('10');
  await expect(row(page, 'Discount')).toHaveText('− Rs. 400.00');
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Post transaction', exact: true })).toBeVisible();
  const id = page.url().split('/').pop();
  const doc = await (await page.request.get(`/api/v1/documents/${id}`)).json();
  expect(doc.payload.lines.map((l: { discount: string }) => Number(l.discount))).toEqual([100, 300]);
});

test('inclusive VAT matches the paper bill', async ({ page }) => {
  await page.goto('/new/sale');
  await product(page, 1, 'Basmati');
  await page.getByLabel('Unit price 1').fill('1130');
  await page.getByLabel('Add 13% VAT').check();
  await page.getByLabel('Prices include VAT').check();
  await expect(row(page, 'Taxable amount')).toHaveText('Rs. 1,000.00');
  await expect(row(page, 'VAT 13%')).toHaveText('+ Rs. 130.00');
  await expect(row(page, 'Total')).toHaveText('Rs. 1,130.00');
  await page.getByLabel('Physical VAT bill no.').fill('1042');
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await page.getByRole('button', { name: 'Post transaction', exact: true }).click();
  await expect(page.getByText('Posted', { exact: true }).first()).toBeVisible();
  await expect(page.getByText('Physical VAT bill no. 1042')).toBeVisible();
  const id = page.url().split('/').pop();
  const doc = await (await page.request.get(`/api/v1/documents/${id}`)).json();
  expect(doc.payload.net).toBe('1000.00');
  expect(doc.payload.tax).toBe('130.00');
  await page.goto('/accounting');
  await expect(page.getByText('VAT collected this month', { exact: true })).toBeVisible();
  await expect(page.getByText('Owed to IRD, before VAT on purchases')).toBeVisible();
});

test('exempt line has no VAT', async ({ page }) => {
  await page.goto('/new/sale');
  await product(page, 1, 'Basmati');
  await page.getByLabel('Unit price 1').fill('1000');
  await page.getByRole('button', { name: 'Add line' }).click();
  await product(page, 2, 'Masoor');
  await page.getByLabel('Unit price 2').fill('500');
  await page.getByLabel('Add 13% VAT').check();
  await page.getByLabel('VAT on line 2').uncheck();
  await expect(row(page, 'VAT 13%')).toHaveText('+ Rs. 130.00');
  await expect(row(page, 'Total')).toHaveText('Rs. 1,630.00');
});

test('discount over 100% is caught', async ({ page }) => {
  await page.goto('/new/sale');
  await product(page, 1, 'Basmati');
  await page.getByRole('group', { name: 'Discount type 1' }).getByRole('button', { name: '%' }).click();
  await page.getByLabel('Discount 1').fill('150');
  await expect(page.getByText("Discount can't be more than 100%")).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save draft', exact: true })).toBeDisabled();
});

test('non-VAT company sees no VAT', async ({ page }) => {
  await setVat(page, false);
  await page.goto('/new/sale');
  await expect(page.getByLabel('Bill discount', { exact: true })).toBeVisible();
  await expect(page.getByLabel('Add 13% VAT')).toHaveCount(0);
});

test('quotation with VAT converts with VAT', async ({ page }) => {
  await page.goto('/new/quotation');
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Pokhara Mart' });
  await product(page, 1, 'Basmati');
  await page.getByLabel('Unit price 1').fill('1130');
  await page.getByLabel('Add 13% VAT').check();
  await page.getByLabel('Prices include VAT').check();
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await page.getByRole('button', { name: 'Post transaction', exact: true }).click();
  await expect(page.getByText('Posted', { exact: true }).first()).toBeVisible();
  await page.getByRole('link', { name: 'Convert to invoice' }).click();
  await expect(page.getByText(/Converting/)).toBeVisible();
  await expect(page.getByLabel('Add 13% VAT')).toBeChecked();
  await expect(page.getByLabel('Prices include VAT')).toBeChecked();
  await expect(row(page, 'Total')).toHaveText('Rs. 1,130.00');
});
