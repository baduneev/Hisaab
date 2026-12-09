import { test, expect, type Page, type APIRequestContext } from '@playwright/test';

const owner = { email: 'owner@hisaab.demo', password: 'Hisaab-demo-2026!' };
type Me = { warehouse_id: string | null; warehouses: { id: string; name: string }[] };

async function signIn(page: Page, account: { email: string; password: string }) {
  await page.goto('/');
  await page.getByLabel('Email address').fill(account.email);
  await page.getByLabel('Password', { exact: true }).fill(account.password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toBeVisible();
}
const figure = async (page: Page) => Number(((await page.locator('.balance-main .hero-figure').innerText()).replace('Rs.', '').replace(/[^0-9.-]/g, '')));
async function warehouses(request: APIRequestContext) {
  const login = await request.post('/api/v1/auth/login', { data: owner });
  expect(login.ok()).toBeTruthy();
  const me: Me = await (await request.get('/api/v1/me')).json();
  const pokhara = me.warehouses.find(w => w.name.startsWith('Pokhara'))!;
  expect(pokhara).toBeTruthy();
  return { me, pokhara };
}

test('owner switches to Pokhara and the overview cash changes', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  const expected = Number((await (await request.get('/api/v1/reports/summary?warehouse=' + pokhara.id)).json()).cash);
  await signIn(page, owner);
  const picker = page.getByLabel('Viewing warehouse');
  await expect(picker).toHaveValue('');
  await expect(page.locator('.balance-main .hero-figure')).toBeVisible();
  const before = await figure(page);
  await picker.selectOption({ label: pokhara.name });
  await expect.poll(() => figure(page)).toBe(expected);
  expect(expected).not.toBe(before);
});

test('the choice survives a reload', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  await signIn(page, owner);
  await page.getByLabel('Viewing warehouse').selectOption({ label: pokhara.name });
  await page.reload();
  await expect(page.getByLabel('Viewing warehouse')).toHaveValue(pokhara.id);
  await page.getByLabel('Viewing warehouse').selectOption({ label: 'All warehouses' });
  await page.reload();
  await expect(page.getByLabel('Viewing warehouse')).toHaveValue('');
});

test('staff see their warehouse name and no switcher', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  const account = { email: 'sales-' + crypto.randomUUID() + '@test.invalid', password: crypto.randomUUID() };
  const added = await request.post('/api/v1/users', { data: { ...account, role: 'Sales', name: 'Pokhara counter' } });
  expect(added.status()).toBe(201);
  const patched = await request.patch('/api/v1/users/' + (await added.json()).id, { data: { warehouse_id: pokhara.id } });
  expect(patched.ok()).toBeTruthy();
  await signIn(page, account);
  await expect(page.getByLabel('Viewing warehouse')).toHaveCount(0);
  await expect(page.locator('.topbar').getByText('Pokhara warehouse')).toBeVisible();
});

test('a one-warehouse company has no switcher', async ({ page }) => {
  await page.route(/\/api\/v1\/(me|auth\/login)$/, async route => {
    const response = await route.fetch();
    if (!response.ok()) return route.fulfill({ response });
    const me = await response.json();
    await route.fulfill({ response, json: { ...me, warehouses: me.warehouses.slice(0, 1) } });
  });
  await signIn(page, owner);
  await expect(page.locator('.topbar')).toBeVisible();
  await expect(page.getByLabel('Viewing warehouse')).toHaveCount(0);
});

async function staffIn(request: APIRequestContext, role: string, warehouseId: string) {
  const account = { email: role.toLowerCase() + '-' + crypto.randomUUID() + '@test.invalid', password: crypto.randomUUID() };
  const added = await request.post('/api/v1/users', { data: { ...account, role, name: role + ' in Pokhara' } });
  expect(added.status()).toBe(201);
  const id = (await added.json()).id;
  const patched = await request.patch('/api/v1/users/' + id, { data: { warehouse_id: warehouseId } });
  expect(patched.ok()).toBeTruthy();
  return { account, id };
}

test('transfer starts from my warehouse', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  const { account } = await staffIn(request, 'Warehouse', pokhara.id);
  await signIn(page, account);
  await page.goto('/new/transfer');
  const from = page.getByLabel('From warehouse', { exact: true });
  await expect(from).toBeDisabled();
  await expect(from.locator('option:checked')).toHaveText('Pokhara warehouse');
  const to = page.getByLabel('To warehouse', { exact: true });
  await expect(to.locator('option')).not.toHaveCount(0);
  const names = await to.locator('option').allTextContents();
  expect(names.some(n => n.includes('Pokhara'))).toBe(false);
  expect(names.some(n => n.includes('Kathmandu'))).toBe(true);
});

test('owner viewing All must choose a warehouse for an expense', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  await signIn(page, owner);
  await page.goto('/new/expense');
  await expect(page.getByLabel('Warehouse', { exact: true })).toHaveValue('');
  await page.getByLabel('Amount (NPR)', { exact: true }).fill('150');
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await expect(page.getByText('Choose the warehouse this money belongs to')).toBeVisible();
  await expect(page).toHaveURL(/\/new\/expense/);
  await page.getByLabel('Warehouse', { exact: true }).selectOption({ label: pokhara.name });
  await expect(page.getByText('Choose the warehouse this money belongs to')).toHaveCount(0);
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await expect(page).toHaveURL(/\/documents\//);
  // Viewing Pokhara pre-fills it.
  await page.getByLabel('Viewing warehouse').selectOption({ label: pokhara.name });
  await page.goto('/new/expense');
  await expect(page.getByLabel('Warehouse', { exact: true })).toHaveValue(pokhara.id);
});

test('owner moves money from Pokhara cash to Kathmandu cash', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  const cashIn = async () => Number((await (await request.get('/api/v1/reports/summary?warehouse=' + pokhara.id)).json()).cash_in_hand);
  const before = await cashIn();
  await signIn(page, owner);
  await page.goto('/accounting');
  await page.getByRole('link', { name: 'Move money between warehouses' }).click();
  await expect(page.getByRole('heading', { name: /Move money between warehouses/ })).toBeVisible();
  await page.getByLabel('From warehouse', { exact: true }).selectOption({ label: pokhara.name });
  await page.getByLabel('From account', { exact: true }).selectOption({ label: 'Cash in hand' });
  await page.getByLabel('To warehouse', { exact: true }).selectOption({ label: 'Kathmandu warehouse' });
  await page.getByLabel('To account', { exact: true }).selectOption({ label: 'Cash in hand' });
  await page.getByLabel('Amount (NPR)', { exact: true }).fill('1000');
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await page.getByRole('button', { name: 'Post transaction', exact: true }).click();
  await expect(page.getByText('Posted', { exact: true }).first()).toBeVisible();
  expect(await cashIn()).toBe(before - 1000);
  await page.getByLabel('Viewing warehouse').selectOption({ label: pokhara.name });
  await page.goto('/');
  const after = Number((await (await request.get('/api/v1/reports/summary?warehouse=' + pokhara.id)).json()).cash);
  await expect.poll(() => figure(page)).toBe(after);
});

test('owner sets Works in for a staff member', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  const name = 'Counter ' + crypto.randomUUID().slice(0, 8);
  const added = await request.post('/api/v1/users', { data: { email: 'sales-' + crypto.randomUUID() + '@test.invalid', password: crypto.randomUUID(), role: 'Sales', name } });
  expect(added.status()).toBe(201);
  const id = (await added.json()).id;
  await signIn(page, owner);
  await page.goto('/settings?tab=team');
  const works = page.getByLabel(`Works in: ${name}`);
  await expect(works).toHaveValue('');
  await works.selectOption({ label: pokhara.name });
  await expect.poll(async () => ((await (await request.get('/api/v1/users')).json()) as { id: string; warehouse_id: string | null }[]).find(u => u.id === id)?.warehouse_id).toBe(pokhara.id);
  await page.reload();
  await expect(page.getByLabel(`Works in: ${name}`)).toHaveValue(pokhara.id);
});

test('owner viewing All must choose a warehouse for an unallocated receipt, and a sale', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  await signIn(page, owner);
  await page.goto('/new/receipt');
  await page.getByLabel('Customer', { exact: true }).selectOption({ label: 'Pokhara Mart' });
  await page.getByLabel('Amount (NPR)', { exact: true }).fill('125');
  await expect(page.getByLabel('Warehouse', { exact: true })).toHaveValue('');
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await expect(page.getByText('Choose the warehouse this money belongs to')).toBeVisible();
  await expect(page).toHaveURL(/\/new\/receipt/);
  await page.getByLabel('Warehouse', { exact: true }).selectOption({ label: pokhara.name });
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await expect(page).toHaveURL(/\/documents\//);
  await page.goto('/new/sale');
  await expect(page.getByLabel('Warehouse', { exact: true })).toHaveValue('');
  const box = page.getByRole('combobox', { name: 'Product 1', exact: true });
  await box.click();
  await box.fill('Basmati');
  await page.getByRole('option', { name: /Basmati/i }).first().click();
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await expect(page.getByText('Choose the warehouse for this sale')).toBeVisible();
  await expect(page).toHaveURL(/\/new\/sale/);
});

test('Works in is reachable on a phone from the Manage dialog', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  const name = 'Phone ' + crypto.randomUUID().slice(0, 8);
  const added = await request.post('/api/v1/users', { data: { email: 'sales-' + crypto.randomUUID() + '@test.invalid', password: crypto.randomUUID(), role: 'Sales', name } });
  expect(added.status()).toBe(201);
  await signIn(page, owner);
  await page.setViewportSize({ width: 390, height: 800 });
  await page.goto('/settings?tab=team');
  await page.getByRole('button', { name: 'Manage ' + name }).click();
  const works = page.getByLabel('Works in', { exact: true });
  await works.selectOption({ label: pokhara.name });
  await expect.poll(async () => ((await (await request.get('/api/v1/users')).json()) as { name: string; warehouse_id: string | null }[]).find(u => u.name === name)?.warehouse_id).toBe(pokhara.id);
});

// --- follow-ups from the whole-branch review ---

test('Works in is for staff only: hidden for an Accountant, offered when adding a Sales member', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  const accountant = 'Acct ' + crypto.randomUUID().slice(0, 8);
  const added = await request.post('/api/v1/users', { data: { email: 'acct-' + crypto.randomUUID() + '@test.invalid', password: crypto.randomUUID(), role: 'Accountant', name: accountant } });
  expect(added.status()).toBe(201);
  await signIn(page, owner);
  await page.goto('/settings?tab=team');
  await expect(page.getByLabel(`Works in: ${accountant}`)).toHaveCount(0);
  await expect(page.getByRole('row', { name: new RegExp(accountant) })).toContainText('All warehouses');
  const form = page.locator('form', { has: page.getByRole('button', { name: 'Add member' }) });
  await form.getByLabel('Role', { exact: true }).selectOption('Accountant');
  await expect(form.getByLabel('Works in')).toHaveCount(0);
  await form.getByLabel('Role', { exact: true }).selectOption('Sales');
  const name = 'Counter ' + crypto.randomUUID().slice(0, 8);
  await form.getByLabel('Full name').fill(name);
  await form.getByLabel('Email address').fill('new-' + crypto.randomUUID() + '@test.invalid');
  await form.getByLabel('Initial password').fill('A-long-password-2026');
  await form.getByLabel('Works in').selectOption({ label: pokhara.name });
  await form.getByRole('button', { name: 'Add member' }).click();
  await expect(page.getByText('Team member added.')).toBeVisible();
  await expect(page.getByLabel(`Works in: ${name}`)).toHaveValue(pokhara.id);
});

test('opening balances import asks which warehouse when viewing all, and names it in the preview', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  await signIn(page, owner);
  await page.goto('/settings?tab=imports');
  await page.getByLabel('Import type').selectOption('opening_balances');
  const day = new Date().toISOString().slice(0, 10);
  await page.getByLabel('CSV contents').fill(`date,account,debit,credit\n${day},1000,10,0\n${day},3000,0,10\n`);
  await page.getByRole('button', { name: 'Preview import' }).click();
  await expect(page.getByText('Choose the warehouse this money belongs to')).toBeVisible();
  await expect(page.getByText('validated rows')).toHaveCount(0);
  await page.getByLabel('Warehouse', { exact: true }).selectOption({ label: pokhara.name });
  await page.getByRole('button', { name: 'Preview import' }).click();
  await expect(page.getByText(`These opening balances go into ${pokhara.name}.`)).toBeVisible();
});

test('opening balances import follows the warehouse being viewed', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  await signIn(page, owner);
  await page.getByLabel('Viewing warehouse').selectOption({ label: pokhara.name });
  await page.goto('/settings?tab=imports');
  await page.getByLabel('Import type').selectOption('opening_balances');
  await expect(page.getByLabel('Warehouse', { exact: true })).toHaveValue(pokhara.id);
  await expect(page.getByLabel('Warehouse', { exact: true })).toBeDisabled();
});

test('quick-add stock waits for a warehouse when viewing all', async ({ page }) => {
  await signIn(page, owner);
  await page.goto('/new/sale');
  const box = page.getByRole('combobox', { name: 'Product 1', exact: true });
  await box.click();
  await box.fill('Brand new thing');
  await page.getByRole('option', { name: /Brand new thing/i }).first().click();
  await expect(page.getByLabel('Stock on hand')).toBeDisabled();
  await expect(page.getByText('Choose the warehouse first')).toBeVisible();
  await page.getByLabel('Warehouse', { exact: true }).selectOption({ index: 1 });
  await expect(page.getByLabel('Stock on hand')).toBeEnabled();
  await expect(page.getByText('Choose the warehouse first')).toHaveCount(0);
});

test('a report for one warehouse says so, and so does its CSV file name', async ({ page, request }) => {
  const { pokhara } = await warehouses(request);
  await signIn(page, owner);
  await page.goto('/reports');
  await expect(page.locator('.report-title')).not.toContainText(pokhara.name);
  await page.getByLabel('Viewing warehouse').selectOption({ label: pokhara.name });
  await expect(page.locator('.report-title')).toContainText(pokhara.name);
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Export CSV' }).click();
  expect((await download).suggestedFilename()).toBe(`profit - ${pokhara.name}.csv`);
});

test('the owner sees where older entries were put, once', async ({ page }) => {
  let dismissed = false;
  await page.route(/\/api\/v1\/(me|auth\/login)$/, async route => {
    const response = await route.fetch();
    if (!response.ok()) return route.fulfill({ response });
    const me = await response.json();
    await route.fulfill({ response, json: { ...me, warehouse_notice: dismissed ? null : { warehouse: 'Kathmandu warehouse', count: 3 } } });
  });
  await page.route(/\/api\/v1\/company\/warehouse-notice\/dismiss$/, async route => {
    dismissed = true;
    const me = await (await page.request.get('/api/v1/me')).json();
    await route.fulfill({ json: { ...me, warehouse_notice: null } });
  });
  await signIn(page, owner);
  const notice = page.getByRole('status').filter({ hasText: "Older payments and expenses that didn't say where they happened were put in Kathmandu warehouse." });
  await expect(notice).toContainText('You can move money with Move money between warehouses.');
  await notice.getByRole('button', { name: 'Got it' }).click();
  await expect(notice).toHaveCount(0);
});
