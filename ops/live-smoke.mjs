import { chromium } from '@playwright/test';
import assert from 'node:assert/strict';

const origin = new URL(process.env.HISAAB_WEB_URL);
assert.equal(origin.protocol, 'https:', 'Set HISAAB_WEB_URL to the client HTTPS origin');
const roles = ['Owner', 'Accountant', 'Sales', 'Warehouse', 'Viewer'];
for (const role of roles) {
  for (const key of ['EMAIL', 'PASSWORD']) {
    assert.ok(process.env[role.toUpperCase() + '_' + key], 'Missing ' + role + ' ' + key);
  }
}
const browser = await chromium.launch();
try {
  for (const role of roles) {
    const context = await browser.newContext({ baseURL: origin.origin });
    try {
      const page = await context.newPage();
      await page.goto('/');
      await page.getByLabel('Email address').fill(process.env[role.toUpperCase() + '_EMAIL']);
      await page.getByLabel('Password', { exact: true }).fill(process.env[role.toUpperCase() + '_PASSWORD']);
      await page.getByRole('button', { name: 'Sign in', exact: true }).click();
      await page.locator('main#main').waitFor();
      const response = await context.request.get('/api/v1/me');
      assert.equal(response.status(), 200);
      const me = await response.json();
      assert.equal(me.role, role);
      assert.equal(me.company.demo, false);
      assert.equal(me.tax_billing_enabled, false);
      const users = await context.request.get('/api/v1/users');
      assert.equal(users.status(), role === 'Owner' ? 200 : 403);
      const session = (await context.cookies()).find(c => c.name === 'hisaab_session');
      assert.ok(session?.secure && session.httpOnly && session.sameSite === 'Strict');
      await context.request.post('/api/v1/auth/logout');
      assert.equal((await context.request.get('/api/v1/me')).status(), 401);
      console.log(role + ': HTTPS session, access and logout passed');
    } finally {
      await context.close();
    }
  }
} finally {
  await browser.close();
}
