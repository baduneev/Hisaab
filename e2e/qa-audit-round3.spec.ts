import { test, expect, type Page } from '@playwright/test';

// QA audit, round 3 (10 Dec 2026). Each test reproduces a finding in QA_REPORT.md that has since been fixed,
// and guards against it coming back.

const owner = { email: 'owner@hisaab.demo', password: 'Hisaab-demo-2026!' };

async function signIn(page: Page) {
  await page.goto('/');
  await page.getByLabel('Email address').fill(owner.email);
  await page.getByLabel('Password', { exact: true }).fill(owner.password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toBeVisible();
}

test('BUG-013: while the product list is still loading, the picker offers no choice to create a product that may exist', async ({ page }) => {
  await signIn(page);
  // A slow connection: the product list takes 4 seconds to arrive.
  await page.route('**/api/v1/products', async route => {
    await new Promise(resolve => setTimeout(resolve, 4000));
    await route.continue();
  });
  await page.goto('/new/sale');
  const box = page.getByRole('combobox', { name: 'Product 1', exact: true });
  await box.click();
  await box.fill('Basmati');
  // "Basmati rice · 25 kg bag" already exists. Until the list arrives the picker says it is loading and offers
  // nothing, so Enter can't start a duplicate; then the existing product is the first choice.
  await expect(page.getByRole('listbox')).toContainText('Loading products…');
  await expect(page.getByRole('listbox').getByRole('option')).toHaveCount(0);
  await expect(page.getByRole('listbox').getByRole('option').first()).toContainText('Basmati rice', { timeout: 10000 });
});
