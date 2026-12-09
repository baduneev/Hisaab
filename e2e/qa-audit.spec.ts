import { test, expect, type Page } from '@playwright/test';

// QA audit, BUG-001: a sales draft with 13% VAT can be edited and saved.
// Fixed: kept as a regression test.

async function setVat(page: Page, on: boolean) {
  const me = await (await page.request.get('/api/v1/me')).json();
  const c = me.company;
  const r = await page.request.put('/api/v1/company', { data: { name: c.name, pan: c.pan || '', address: c.address || '', phone: c.phone || '', email: c.email || '', invoice_note: c.invoice_note || '', vat_registered: on } });
  expect(r.ok()).toBeTruthy();
}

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

test('BUG-001: editing a VAT draft saves the change', async ({ page }) => {
  await page.goto('/new/sale');
  const box = page.getByRole('combobox', { name: 'Product 1', exact: true });
  await box.click(); await box.fill('Basmati');
  await page.getByRole('option', { name: /Basmati/i }).first().click();
  await page.getByLabel('Unit price 1').fill('1000');
  await page.getByLabel('Add 13% VAT').check();
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Post transaction', exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Edit draft' }).or(page.getByRole('button', { name: 'Edit draft' })).first().click();
  await page.getByLabel('Unit price 1').fill('1200');
  await page.getByRole('button', { name: 'Save changes', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Post transaction', exact: true })).toBeVisible({ timeout: 5000 });
  await expect(page.getByText('Rs. 1,356.00').first()).toBeVisible();
});
