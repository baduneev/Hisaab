import { test, expect, type Page } from '@playwright/test';
// axe is installed outside the repo so package.json stays untouched; set AXE_PATH to run the scan.
const AXE = process.env.AXE_PATH;

async function signIn(page: Page) {
  await page.goto('/');
  await page.getByLabel('Email address').fill('owner@hisaab.demo');
  await page.getByLabel('Password', { exact: true }).fill('Hisaab-demo-2026!');
  await Promise.all([page.waitForResponse(r => r.url().endsWith('/api/v1/auth/login') && r.ok()), page.getByRole('button', { name: 'Sign in', exact: true }).click()]);
  await page.waitForLoadState('networkidle');
  await page.getByLabel('Viewing warehouse').selectOption({ label: 'Kathmandu warehouse' });
}

async function setVat(page: Page, on: boolean) {
  const c = (await (await page.request.get('/api/v1/me')).json()).company;
  const r = await page.request.put('/api/v1/company', { data: { name: c.name, pan: c.pan || '', address: c.address || '', phone: c.phone || '', email: c.email || '', invoice_note: c.invoice_note || '', vat_registered: on } });
  expect(r.ok()).toBeTruthy();
}

async function product(page: Page, line: number, query: string) {
  const box = page.getByRole('combobox', { name: `Product ${line}`, exact: true });
  await box.click(); await box.fill(query);
  await page.getByRole('option', { name: new RegExp(query, 'i') }).first().click();
}

test.describe('forms and states', () => {
  test.beforeEach(async ({ page }) => { await signIn(page); await setVat(page, true); });
  test.afterEach(async ({ page }) => { await setVat(page, false); });

  test('BUG-007: a VAT draft shows the total it will post at', async ({ page }) => {
    await page.goto('/new/sale');
    await product(page, 1, 'Basmati');
    await page.getByLabel('Unit price 1').fill('1000');
    await page.getByLabel('Add 13% VAT').check();
    await expect(page.locator('.bill-breakdown').getByText('Rs. 1,130.00')).toBeVisible();
    await page.getByRole('button', { name: 'Save draft', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Post transaction', exact: true })).toBeVisible();
    await expect(page.locator('.document-totals')).toContainText('Rs. 1,130.00', { timeout: 3000 });
  });

  test('server rejection keeps what was typed and says what to fix', async ({ page }) => {
    await page.goto('/new/sale');
    await product(page, 1, 'Basmati');
    await page.getByLabel('Quantity 1').fill('99999');
    await page.getByLabel('Unit price 1').fill('1500');
    await page.getByRole('button', { name: 'Save draft', exact: true }).click();
    await page.getByRole('button', { name: 'Post transaction', exact: true }).click();
    const alert = page.getByRole('alert').filter({ hasText: /stock/i });
    await expect(alert).toBeVisible();
    await expect(page.getByRole('button', { name: 'Post transaction', exact: true })).toBeEnabled();
    await expect(page.getByText('Draft', { exact: true }).first()).toBeVisible();
  });

  test('client validation: empty price and over-100% discount block saving', async ({ page }) => {
    let sent = 0;
    page.on('request', r => { if (r.method() === 'POST' && r.url().endsWith('/api/v1/documents')) sent++; });
    await page.goto('/new/sale');
    await product(page, 1, 'Basmati');
    await page.getByLabel('Unit price 1').fill('');
    await page.getByRole('button', { name: 'Save draft', exact: true }).click();
    expect(await page.getByLabel('Unit price 1').evaluate((e: HTMLInputElement) => e.validity.valid)).toBe(false);
    await page.getByLabel('Unit price 1').fill('500');
    await page.getByRole('group', { name: 'Discount type 1' }).getByRole('button', { name: '%' }).click();
    await page.getByLabel('Discount 1').fill('150');
    await expect(page.getByRole('alert').filter({ hasText: /100/ })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Save draft', exact: true })).toBeDisabled();
    expect(sent).toBe(0);
  });

  test('empty discount box means no discount, not an error', async ({ page }) => {
    await page.goto('/new/sale');
    await product(page, 1, 'Basmati');
    await page.getByLabel('Unit price 1').fill('1000');
    await page.getByLabel('Discount 1').fill('');
    await page.getByRole('button', { name: 'Save draft', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Post transaction', exact: true })).toBeVisible();
    const id = page.url().split('/').pop();
    const doc = await (await page.request.get(`/api/v1/documents/${id}`)).json();
    expect(Number(doc.payload.lines[0].discount)).toBe(0);
  });

  test('typed draft survives an expired session', async ({ page, context }) => {
    await page.goto('/new/expense');
    await page.getByLabel(/Amount/).first().fill('777');
    await page.waitForTimeout(800);
    await context.clearCookies();
    await page.getByRole('button', { name: 'Save draft', exact: true }).click();
    await expect(page.getByText(/session expired|sign in/i).first()).toBeVisible();
    await signIn(page);
    await page.goto('/new/expense');
    await expect(page.getByLabel(/Amount/).first()).toHaveValue('777');
  });

  test('offline: saving is disabled and the reason is visible', async ({ page, context }) => {
    await page.goto('/new/expense');
    await page.waitForLoadState('networkidle');
    await page.getByLabel(/Amount/).first().fill('4321');
    await page.waitForTimeout(800);
    await context.setOffline(true);
    await page.evaluate(() => window.dispatchEvent(new Event('offline')));
    await expect(page.getByRole('button', { name: 'Save draft', exact: true })).toBeDisabled();
    await expect(page.getByText(/offline/i).first()).toBeVisible();
    await expect(page.getByLabel(/Amount/).first()).toHaveValue('4321');
    await context.setOffline(false);
  });
});

test('keyboard: sign-in can be done with Tab and Enter only, focus is visible', async ({ page }) => {
  await page.goto('/');
  const order: string[] = [];
  for (let i = 0; i < 6; i++) {
    await page.keyboard.press('Tab');
    const info = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement;
      if (!el || el === document.body) return { label: 'BODY', outline: true };
      const style = getComputedStyle(el);
      return { label: el.getAttribute('aria-label') || (el as HTMLInputElement).labels?.[0]?.textContent || el.textContent?.trim().slice(0, 30) || el.tagName, outline: style.outlineStyle !== 'none' || style.boxShadow !== 'none' };
    });
    order.push(info.label);
    console.log('tab stop', i + 1, info.label);
    expect(info.outline, `no visible focus on ${info.label}`).toBe(true);
  }
  expect(order.join(' | ')).toMatch(/Email address.*Password/);
  await page.getByLabel('Email address').focus();
  await page.keyboard.type('owner@hisaab.demo'); await page.keyboard.press('Tab');
  await page.keyboard.type('Hisaab-demo-2026!');
  await Promise.all([page.waitForResponse(r => r.url().endsWith('/api/v1/auth/login') && r.ok()), page.keyboard.press('Enter')]);
});

// Excluded: color-contrast on .donut-center is a false positive. The centre is white (see QA_REPORT.md); axe reads the green ring behind it.
const KNOWN = (line: string) => /color-contrast .*donut-center/.test(line);

test('accessibility scan of the main screens', async ({ page }) => {
  test.setTimeout(120_000);  // 11 screens; the 30 s default is too short when other tests run alongside
  test.skip(!AXE, 'set AXE_PATH to the @axe-core/playwright package');
  const { default: AxeBuilder } = await import(AXE!);
  await page.goto('/');
  const results: string[] = [];
  const scan = async (name: string) => {
    await page.waitForLoadState('networkidle');
    const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
    for (const v of r.violations.filter((x: { impact: string }) => ['serious', 'critical'].includes(x.impact)))
      results.push(`${name}: [${v.impact}] ${v.id} (${v.nodes.length}) ${v.nodes.slice(0, 2).map((n: { target: string[] }) => n.target.join(' ')).join(' ; ')}`);
  };
  await scan('sign-in');
  await signIn(page);
  await setVat(page, true);
  try {
    for (const [name, path] of [['overview', '/'], ['sales', '/sales'], ['new sale', '/new/sale'], ['purchases', '/purchases'], ['contacts', '/contacts'], ['inventory', '/inventory'], ['jobs', '/jobs'], ['accounting', '/accounting'], ['reports', '/reports'], ['settings', '/settings']]) {
      await page.goto(path); await scan(name);
    }
  } finally { await setVat(page, false); }
  console.log(results.length ? results.join('\n') : 'no serious or critical violations');
  expect(results.filter(x => !KNOWN(x))).toEqual([]);
});

test('BUG-008: screen readers can read money amounts', async ({ page }) => {
  await signIn(page);
  await page.goto('/'); await page.waitForLoadState('networkidle');
  // The headline balance as a screen reader in reading mode meets it: today an empty node.
  const read = await page.locator('.hero-figure').first().ariaSnapshot();
  expect(read).toMatch(/Rs\.\s?[0-9,]+/);
});

// BUG-002 and BUG-009: the new refund and reverse-payment buttons, driven through the page.
async function postDoc(page: Page, data: Record<string, unknown>) {
  const draft = await page.request.post('/api/v1/documents', { data });
  expect(draft.ok(), await draft.text()).toBeTruthy();
  const posted = await page.request.post(`/api/v1/documents/${(await draft.json()).id}/post`, { headers: { 'Idempotency-Key': crypto.randomUUID() } });
  expect(posted.ok(), await posted.text()).toBeTruthy();
  return posted.json();
}

async function paidSale(page: Page, price: string) {
  const me = await (await page.request.get('/api/v1/me')).json();
  const customer = await (await page.request.post('/api/v1/contacts', { data: { name: `QA refund ${crypto.randomUUID().slice(0, 6)}`, kind: 'customer' } })).json();
  const service = await (await page.request.post('/api/v1/products', { data: { name: `QA service ${crypto.randomUUID().slice(0, 6)}`, sku: `QA-${crypto.randomUUID().slice(0, 8)}`, track_stock: false } })).json();
  const warehouse = (await (await page.request.get('/api/v1/warehouses')).json())[0].id;
  const sale = await postDoc(page, { kind: 'sale', date: me.today, contact_id: customer.id, warehouse_id: warehouse, lines: [{ product_id: service.id, quantity: '1', unit_price: price }] });
  const receipt = await postDoc(page, { kind: 'receipt', date: me.today, contact_id: customer.id, amount: price, account: '1000', allocations: [{ document_id: sale.id, amount: price }] });
  return { me, customer, service, warehouse, sale, receipt };
}

test('BUG-009: reversing a bounced receipt makes the invoice due again', async ({ page }) => {
  await signIn(page);
  const { sale, receipt } = await paidSale(page, '700');
  await page.goto(`/documents/${receipt.id}`);
  page.once('dialog', d => d.accept());
  await page.getByRole('button', { name: 'Reverse payment', exact: true }).click();
  await expect(page.getByRole('link', { name: 'See reversal' })).toBeVisible();
  expect((await (await page.request.get(`/api/v1/documents/${sale.id}`)).json()).outstanding).toBe('700.00');
});

test('BUG-002: a returned paid sale can be refunded to the customer', async ({ page }) => {
  await signIn(page);
  const { me, customer, service, warehouse, sale } = await paidSale(page, '450');
  const credit = await postDoc(page, { kind: 'sale_return', date: me.today, contact_id: customer.id, warehouse_id: warehouse, reference_id: sale.id, lines: [{ product_id: service.id, quantity: '1' }] });
  await page.goto(`/documents/${credit.id}`);
  await page.getByRole('link', { name: 'Refund customer' }).click();
  await expect(page.getByRole('heading', { name: 'Refund to customer' })).toBeVisible();
  await expect(page.getByLabel('Amount (NPR)')).toHaveValue('450.00');
  await expect(page.getByText('Allocate to an invoice')).toHaveCount(0);
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await page.getByRole('button', { name: 'Post transaction', exact: true }).click();
  await expect(page.getByText(/Posted and preserved/)).toBeVisible();
  expect((await (await page.request.get(`/api/v1/contacts/${customer.id}/statement`)).json()).balance).toBe('0.00');
});

test('Excel backup belongs to the signed-in company and is named after it', async ({ page }) => {
  await signIn(page);
  const me = await (await page.request.get('/api/v1/me')).json();
  await page.getByLabel('Viewing warehouse').selectOption({ label: 'All warehouses' });
  await page.getByRole('button', { name: 'Excel backup' }).first().click();
  const [download, request] = await Promise.all([
    page.waitForEvent('download'),
    page.waitForRequest(r => r.url().includes('/api/v1/exports/workbook')),
    page.getByRole('button', { name: 'Download Excel file' }).click(),
  ]);
  expect(new URL(request.url()).searchParams.get('company')).toBe(me.tenant_id);
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kathmandu' }).format(new Date());  // the Nepal day, from the server
  expect(download.suggestedFilename()).toBe(`Hisaab backup - ${me.company.name} - ${today}.xlsx`);
});

test('Excel backup is refused, with a reason, when another company is now signed in', async ({ page }) => {
  await signIn(page);
  await page.route('**/api/v1/exports/workbook*', route => route.fulfill({ status: 409, contentType: 'application/json',
    body: JSON.stringify({ detail: 'You are now signed in to a different company. Sign in to the company this backup belongs to, then try again.' }) }));
  await page.getByRole('button', { name: 'Excel backup' }).first().click();
  let downloaded = false; page.on('download', () => { downloaded = true; });
  await page.getByRole('button', { name: 'Download Excel file' }).click();
  await expect(page.getByRole('dialog')).toContainText('signed in to a different company');
  expect(downloaded).toBe(false);
});
