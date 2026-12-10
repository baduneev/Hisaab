import { test, expect, type Page } from '@playwright/test';

// QA audit, round 4 (10 Dec 2026). The BUG-019 test reproduces a finding in QA_REPORT.md that has since
// been fixed, and guards against it coming back.

const owner = { email: 'owner@hisaab.demo', password: 'Hisaab-demo-2026!' };

async function signIn(page: Page) {
  await page.goto('/');
  await page.getByLabel('Email address').fill(owner.email);
  await page.getByLabel('Password', { exact: true }).fill(owner.password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toBeVisible();
}

test('BUG-019: when loading the product list fails, the picker says so and offers no choice to create a product', async ({ page }) => {
  await signIn(page);
  // Only reading the list fails (a dropped request on a weak connection); saving still works.
  await page.route('**/api/v1/products', route => route.request().method() === 'GET'
    ? route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"Service unavailable"}' })
    : route.continue());
  await page.goto('/new/sale');
  const box = page.getByRole('combobox', { name: 'Product 1', exact: true });
  await box.click();
  await box.fill('Basmati');
  await page.waitForTimeout(6000); // past the data layer's retries
  await box.press('Enter');
  // "Basmati rice · 25 kg bag" exists. Pressing Enter must not open a form to create another "Basmati".
  await expect(page.getByRole('group', { name: 'New product' })).toHaveCount(0, { timeout: 2000 });
  await box.click();
  await box.fill('Basmati');
  await expect(page.getByRole('listbox')).toContainText('Couldn’t load your products');
  await expect(page.getByRole('listbox').getByRole('option')).toHaveCount(0);
});

test('probe: the picker while the warehouse switch reloads the list', async ({ page }) => {
  await signIn(page);
  await page.goto('/new/sale');
  const box = page.getByRole('combobox', { name: 'Product 1', exact: true });
  await expect(async () => { await box.click(); await box.fill('Basmati'); await expect(page.getByRole('listbox').getByRole('option').first()).toContainText('Basmati rice'); }).toPass();
  const switcher = page.getByLabel('Viewing warehouse');
  if (!(await switcher.count())) test.skip(true, 'no warehouse switcher on this page');
  await page.route('**/api/v1/products*', async route => { await new Promise(r => setTimeout(r, 3000)); await route.continue(); });
  const values = await switcher.locator('option').evaluateAll(os => os.map(o => (o as HTMLOptionElement).value));
  await switcher.selectOption(values[values.length - 1]);
  await box.click(); await box.fill('Basmati');
  const early = await page.getByRole('listbox').getByRole('option').allTextContents();
  console.log('PROBE after switch:', JSON.stringify(early));
});

// Accessibility scan of the screens added for units, SKUs and categories. Needs axe-core outside the
// project (AXE_PATH=<path to axe.min.js>), so it skips in a normal run.
for (const width of [1440, 360]) {
  test(`probe: axe scan of Settings > Company and the product form at ${width}px`, async ({ page }) => {
    test.skip(!process.env.AXE_PATH, 'set AXE_PATH to axe.min.js to run');
    await signIn(page);
    await page.setViewportSize({ width, height: 900 });
    const scan = async (name: string) => {
      await page.addScriptTag({ path: process.env.AXE_PATH! });
      const result = await page.evaluate(async () => (window as any).axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa'] }));
      const found = result.violations.map((v: any) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, targets: v.nodes.slice(0, 4).map((n: any) => n.target.join(' ')) }));
      console.log(`AXE ${width}px ${name}:`, JSON.stringify(found));
    };
    await page.goto('/settings?tab=company');
    await expect(page.getByRole('heading', { name: 'Units' })).toBeVisible();
    await scan('settings-company');
    await page.goto('/inventory');
    await page.getByRole('button', { name: 'Add product' }).first().click();
    await expect(page.getByLabel('Category')).toBeVisible();
    await scan('product-form');
    await page.getByLabel('Category').selectOption({ label: 'New category…' });
    await scan('product-form-new-category');
  });
}
