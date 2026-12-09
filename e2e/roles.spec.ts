import { test, expect } from '@playwright/test';

const roles = ['Owner', 'Accountant', 'Sales', 'Warehouse', 'Viewer'] as const;

for (const role of roles) {
  test(role + ' can use its workspace at desktop and phone widths', async ({ page, request }) => {
    const owner = { email: 'owner@hisaab.demo', password: 'Hisaab-demo-2026!' };
    let account = owner;
    if (role !== 'Owner') {
      const login = await request.post('/api/v1/auth/login', { data: owner });
      expect(login.ok()).toBeTruthy();
      expect((await login.json()).company.demo).toBe(true);
      account = { email: role.toLowerCase() + '-' + crypto.randomUUID() + '@test.invalid', password: crypto.randomUUID() };
      const added = await request.post('/api/v1/users', { data: { ...account, role, name: role + ' browser test' } });
      expect(added.status()).toBe(201);
    }
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto('/');
    await page.getByLabel('Email address').fill(account.email);
    await page.getByLabel('Password', { exact: true }).fill(account.password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    const nav = page.getByRole('navigation', { name: 'Main navigation' });
    await expect(nav).toBeVisible();
    const destinations = await nav.getByRole('link').evaluateAll(links => links.map(link => link.getAttribute('href')!));
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      for (const path of [...destinations, '/settings']) {
        await page.goto(path);
        await expect(page.locator('main h1').first()).toBeVisible();
        await expect(page.locator('main .notice.error')).toHaveCount(0);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow, role + ' ' + path + ' at ' + width).toBeLessThanOrEqual(1);
      }
    }
    if (role === 'Warehouse' || role === 'Viewer') {
      await page.goto('/purchases');
      await expect(page.locator('a[href="/new/payment"]')).toHaveCount(0);
      if (role === 'Warehouse') await expect(page.locator('a[href="/new/goods_receipt"]').first()).toBeVisible();
      await page.goto('/new/payment');
      await expect(page.getByText('Transaction unavailable', { exact: true })).toBeVisible();
    }
    expect(errors).toEqual([]);
  });
}

test('sales receipt posts and links to its internal PDF', async ({page}) => {
  await page.goto('/');
  await page.getByLabel('Email address').fill('owner@hisaab.demo');
  await page.getByLabel('Password', {exact:true}).fill('Hisaab-demo-2026!');
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByRole('navigation',{name:'Main navigation'})).toBeVisible();
  await page.goto('/new/receipt');
  await page.getByLabel('Warehouse', { exact: true }).selectOption({ label: 'Pokhara warehouse' });
  await page.getByLabel('Customer', { exact: true }).selectOption({label:'Pokhara Mart'});
  await page.getByLabel('Amount (NPR)',{exact:true}).fill('125');
  await page.getByRole('button',{name:'Save draft',exact:true}).click();
  await page.getByRole('button',{name:'Post transaction',exact:true}).click();
  await expect(page.getByText('Posted',{exact:true}).first()).toBeVisible();
  const path = await page.getByRole('link',{name:'Download PDF'}).getAttribute('href');
  const pdf = await page.request.get(path!);
  expect(pdf.ok()).toBeTruthy();
  expect((await pdf.body()).subarray(0,5).toString()).toBe('%PDF-');
});

