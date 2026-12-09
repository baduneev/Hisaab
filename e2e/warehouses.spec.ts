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
