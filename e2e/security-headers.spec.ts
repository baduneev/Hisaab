import { test, expect, type Page } from '@playwright/test';

// The built app is served with a Content-Security-Policy (api/main.py PAGE_HEADERS, vercel.json).
// These tests open the main screens under that policy and fail if the browser blocks anything.
// They skip against the Vite dev server, which sends no policy.

// The full Chromium build has the PDF viewer; the default headless shell downloads PDFs instead,
// which would hide a refused print frame.
test.use({ channel: 'chromium' });

const owner = { email: 'owner@hisaab.demo', password: 'Hisaab-demo-2026!' };

function watchForBlocks(page: Page) {
  const blocked: string[] = [];
  page.on('console', m => { if (/Content Security Policy|Refused to/i.test(m.text())) blocked.push(m.text()); });
  return blocked;
}

async function signIn(page: Page) {
  await page.goto('/');
  await page.getByLabel('Email address').fill(owner.email);
  await page.getByLabel('Password', { exact: true }).fill(owner.password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toBeVisible();
}

test.beforeEach(async ({ request }) => {
  const policy = (await request.get('/')).headers()['content-security-policy'];
  test.skip(!policy, 'served without a Content-Security-Policy (Vite dev server)');
});

test('the main screens load under the security policy with nothing blocked', async ({ page }) => {
  const blocked = watchForBlocks(page);
  await signIn(page);
  for (const path of ['/sales', '/new/sale', '/purchases', '/inventory', '/accounting', '/reports', '/settings', '/jobs']) {
    await page.goto(path);
    await expect(page.getByRole('main')).toBeVisible();
    await page.waitForLoadState('networkidle');
  }
  // The theme is set by the inline script in index.html before React loads.
  expect(await page.evaluate(() => document.documentElement.dataset.theme)).toMatch(/^(light|dark)$/);
  // The fonts are the app's own files.
  expect(await page.evaluate(() => document.fonts.check('16px "Plus Jakarta Sans Variable"'))).toBe(true);
  expect(blocked).toEqual([]);
});

test.describe('printing', () => {
  test('Print (A4) prints from a hidden frame instead of opening a new tab', async ({ page, context }) => {
    const blocked = watchForBlocks(page);
    await signIn(page);
    const sales = await (await page.request.get('/api/v1/documents?kind=sale')).json();
    const sale = sales.find((d: { status: string }) => d.status === 'posted');
    await page.goto(`/documents/${sale.id}`);
    await page.getByRole('button', { name: 'Print (A4)', exact: true }).click();
    // A refused frame turns into chrome-error://; an allowed one keeps the PDF's address. The check stops
    // there, because headless Chromium crashes once the PDF viewer opens the printer dialog.
    await expect.poll(() => page.frames().map(f => f.url()).some(u => u.includes(`/documents/${sale.id}/pdf?inline=true`)), { timeout: 10000 }).toBe(true);
    expect(page.frames().map(f => f.url())).not.toContain('chrome-error://chromewebdata/');
    expect(context.pages()).toHaveLength(1);
    expect(blocked).toEqual([]);
  });
});
