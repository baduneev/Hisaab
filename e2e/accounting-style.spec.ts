import { test, expect, type Page } from '@playwright/test';

async function setStyle(page: Page, advanced: boolean) {
  const r = await page.request.put('/api/v1/company/accounting-style', { data: { advanced } });
  expect(r.ok()).toBeTruthy();
}

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  await page.getByLabel('Email address').fill('owner@hisaab.demo');
  await page.getByLabel('Password', { exact: true }).fill('Hisaab-demo-2026!');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toBeVisible();
  await page.getByLabel('Viewing warehouse').selectOption({ label: 'Kathmandu warehouse' });
  await setStyle(page, false);
});

test.afterEach(async ({ page }) => { await setStyle(page, false); });

test('simple accounting shows money in plain words, with no accountant terms', async ({ page }) => {
  await page.goto('/accounting');
  const main = page.locator('main');
  await expect(main.getByText('Cash in drawer', { exact: true })).toBeVisible();
  await expect(main.getByText('QR & cheque', { exact: true }).first()).toBeVisible();
  await expect(main.getByText('Spent this month', { exact: true })).toBeVisible();
  await expect(main.getByRole('heading', { name: 'Money in and out' })).toBeVisible();
  await expect(main.getByRole('link', { name: 'Record expense' })).toBeVisible();
  for (const word of [/Debit/, /Credit/, /Journal/, /reconciliation/i, /^1010$/, /^1000$/, /Bank account/]) {
    await expect(main.getByText(word)).toHaveCount(0);
  }
  await page.goto('/reports');
  await expect(page.getByRole('button', { name: 'Trial balance', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Balance sheet', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Cash flow', exact: true })).toBeVisible();
});

test('hidden advanced tabs fall back to the simple view', async ({ page }) => {
  await page.goto('/accounting?tab=bank');
  await expect(page.getByRole('heading', { name: 'Money in and out' })).toBeVisible();
  await page.goto('/reports?tab=trial');
  await expect(page.getByRole('heading', { name: 'Profit & loss', exact: true })).toBeVisible();
});

test('owner turns on advanced accounting in settings and it survives a company save', async ({ page }) => {
  await page.goto('/settings?tab=company');
  await page.getByRole('radio', { name: /^Advanced/ }).check();
  await expect(page.getByText('Accounting style saved.')).toBeVisible();
  await page.getByRole('button', { name: /Save company/i }).click();
  await page.reload();
  await expect(page.getByRole('radio', { name: /^Advanced/ })).toBeChecked();
  await page.goto('/accounting');
  await expect(page.getByRole('button', { name: 'Journal entries' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Bank reconciliation' })).toBeVisible();
  await page.goto('/reports');
  await expect(page.getByRole('button', { name: 'Trial balance', exact: true })).toBeVisible();
});

test('a sale paid by QR is counted as QR money, not cash', async ({ page }) => {
  const before = await (await page.request.get('/api/v1/reports/summary')).json();
  await page.goto('/new/sale');
  const paidBy = page.getByRole('group', { name: 'Paid by' });
  await expect(paidBy.getByRole('radio', { name: 'Cash' })).toBeChecked();
  const box = page.getByRole('combobox', { name: 'Product 1', exact: true });
  await box.click(); await box.fill('Basmati'); await page.getByRole('option', { name: /Basmati/ }).first().click();
  await page.getByLabel('Quantity 1').fill('1');
  await paidBy.getByRole('radio', { name: 'QR or cheque' }).check();
  await page.reload();
  await expect(page.getByRole('group', { name: 'Paid by' }).getByRole('radio', { name: 'QR or cheque' })).toBeChecked();
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await page.getByRole('button', { name: 'Post transaction', exact: true }).click();
  await expect(page.getByText('Posted', { exact: true }).first()).toBeVisible();
  const id = page.url().split('/').pop();
  const doc = await (await page.request.get(`/api/v1/documents/${id}`)).json();
  expect(doc.payload.cash_sale).toBe(true);
  expect(doc.payload.account).toBe('1010');
  const after = await (await page.request.get('/api/v1/reports/summary')).json();
  expect(Number(after.bank_received) - Number(before.bank_received)).toBeCloseTo(Number(doc.total), 2);
  expect(Number(after.cash_in_hand)).toBeCloseTo(Number(before.cash_in_hand), 2);
});

test('payment forms and overview say QR, bank or cheque', async ({ page }) => {
  await page.goto('/new/receipt');
  const select = page.getByLabel('Paid with', { exact: true });
  await expect(select.locator('option')).toHaveText(['Cash', 'QR, bank or cheque']);
  await page.goto('/');
  await expect(page.getByText('QR, bank & cheque', { exact: true })).toBeVisible();
});

test('the footer sits at the bottom of a short page', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 2400 });
  await page.goto('/jobs');
  await expect(page.getByRole('heading', { name: 'Jobs', level: 1 })).toBeVisible();
  const bottom = await page.locator('.app-footer').evaluate(el => el.getBoundingClientRect().bottom);
  expect(bottom).toBeGreaterThan(2400 - 80);
});
