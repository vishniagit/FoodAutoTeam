/** The FF23 visual matrix and interactive acceptance share one Playwright browser. */
const { fixturePassword } = require('./fixture-password.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');

const origin = 'http://127.0.0.1:13216';
const warehouse = '/supply?tab=warehouse';
const settings = '/api/v3/settings/onec-stock';
const fixtureKey = 'onec_ff23_fixture_only';
const password = fixturePassword();
const output = process.env.OUT;
if (path.dirname(output || '') !== '/tmp' || !path.basename(output).startsWith('codex-FF23-')) {
  throw new Error('Set OUT to an owned /tmp/codex-FF23-* directory');
}

const supply = [
  'replenishment', 'stock', 'warehouse', 'fulfillment', 'wb', 'stuck', 'turnover', 'regions',
  'orders', 'suppliers', 'lots', 'shipments', 'conditions', 'parameters', 'risks', 'quarantine', 'issues',
];
const manager = new Set(['stock', 'warehouse', 'wb', 'stuck', 'turnover', 'regions']);
Object.assign(process.env, {
  BASE: origin, ROLES: 'head,manager', WIDTHS: '1440,390', THEMES: 'dark,light',
  HEAD_LOGIN: 'ff23-head', HEAD_PASSWORD: password,
  MANAGER_LOGIN: 'ff23-manager', MANAGER_PASSWORD: password,
  ROUTES: supply.map((tab) => '/supply?tab=' + tab).join(','),
  AUTH_ORIGIN: origin,
});

const {main} = require('./sweep.cjs');

async function signIn(context, role) {
  const response = await context.request.post(origin + '/api/auth/local/login', {
    headers: {origin}, data: {login: 'ff23-' + role, password},
  });
  assert.equal(response.ok(), true, `Fixture login failed for ${role}: ${response.status()}`);
}

async function checkWarehouse(browser) {
  for (const role of ['manager', 'head']) {
    const context = await browser.newContext({
      viewport: {width: 1440, height: 900}, serviceWorkers: 'block',
      permissions: ['clipboard-read', 'clipboard-write'],
    });
    try {
      await signIn(context, role);
      await context.route('**/*', async (route) => {
        if (new URL(route.request().url()).origin !== origin) return route.abort();
        return route.continue();
      });
      await context.route('**/api/v3/me', async (route) => {
        if (route.request().method() !== 'GET') return route.fallback();
        const response = await route.fetch();
        const data = await response.json();
        await route.fulfill({response, json: {...data, prefs: {...data.prefs,
          open_tabs: [], onboarding: {...data.prefs?.onboarding, dismissed: true},
          help_progress: Object.fromEntries(['shell', 'home', 'supply', 'settings'].map((name) => [name + '-v1', 'skipped'])),
        }}});
      });
      await context.route('**/api/v3/me/prefs', (route) => route.fulfill({json: {}}));
      const page = await context.newPage();
      await page.goto(origin + warehouse);
      await page.getByRole('heading', {name: 'Откуда эти данные'}).waitFor();
      await page.getByText('Строка 2: укажите количество с точностью до трёх знаков').waitFor();
      await page.getByText(/Устарели [0-9]+ д/).waitFor();
      await page.getByRole('heading', {name: 'Остатки по складам'}).waitFor();
      await page.getByRole('heading', {name: 'Ручная загрузка файла'}).waitFor();
      await page.getByRole('button', {name: 'Скопировать инструкцию'}).click();
      const instructions = await page.evaluate(() => navigator.clipboard.readText());
      assert.match(instructions, /X-Integration-Key/);
      assert.match(instructions, /dry_run/);
      assert.equal(instructions.includes(fixtureKey), false);
      if (role === 'manager') {
        assert.equal(await page.getByRole('button', {name: 'Выпустить новый ключ'}).count(), 0);
        assert.equal(await page.getByRole('button', {name: 'Проверить ключ'}).count(), 0);
        const productHeading = page.getByRole('heading', {name: 'Остатки по товарам'});
        try {
          await productHeading.scrollIntoViewIfNeeded({timeout: 12_000});
          await page.getByRole('button', {name: 'Сопоставить', exact: true}).first().waitFor();
        } catch (error) {
          console.error('Manager page', new URL(page.url()).pathname,
            await page.locator('main :is(h1,h2)').allTextContents());
          throw error;
        }
        continue;
      }
      await page.getByRole('heading', {name: 'Сверка с площадками'}).waitFor();
      await page.getByRole('button', {name: 'Сопоставить', exact: true}).click();
      await page.getByRole('button', {name: 'Показать все новые артикулы'}).waitFor();
      const before = (await (await context.request.get(origin + settings)).json()).last_load;
      await page.getByRole('button', {name: 'Проверить ключ'}).click();
      const dialog = page.getByRole('dialog', {name: 'Проверить ключ'});
      await dialog.getByLabel('Ключ для проверки').fill(fixtureKey);
      await dialog.getByRole('button', {name: 'Проверить ключ'}).click();
      await dialog.getByText('Ключ действует. Снимок не записан').waitFor();
      assert.equal(await dialog.getByLabel('Ключ для проверки').inputValue(), '');
      await page.keyboard.press('Escape');
      const after = (await (await context.request.get(origin + settings)).json()).last_load;
      assert.deepEqual(after, before);
      await page.goto(origin + '/home');
      await page.locator('main').getByText('Склад фулфилмента: остатки по API устарели', {exact: true}).waitFor();
      await page.getByRole('button', {name: /^Уведомления/}).click();
      await page.getByRole('dialog').getByText('Склад фулфилмента: остатки по API устарели', {exact: true}).waitFor();
      await page.goto(origin + warehouse);
      await page.getByRole('button', {name: 'Выпустить новый ключ', exact: true}).click();
      await page.getByRole('dialog').getByRole('button', {name: 'Подтвердить', exact: true}).click();
      await page.locator('[data-private="integration-key"]').waitFor();
      await page.getByRole('button', {name: 'Скрыть ключ', exact: true}).click();
      await page.locator('[data-private="integration-key"]').waitFor({state: 'hidden'});
      await page.getByRole('button', {name: 'Отозвать ключ', exact: true}).click();
      await page.getByRole('dialog').getByRole('button', {name: 'Подтвердить', exact: true}).click();
      await page.getByText('Ключ не выпущен', {exact: true}).waitFor();
    } finally {
      await context.close();
    }
  }
  await fs.writeFile(path.join(output, 'flow.json'), JSON.stringify({head: 'passed', manager: 'passed'}, null, 2) + '\n');
}

async function runFlowOnly() {
  const {chromium} = require(process.env.PW);
  const browser = await chromium.launch({
    executablePath: process.env.CH,
    args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage'],
  });
  try {
    await checkWarehouse(browser);
  } finally {
    await browser.close();
  }
}

const checks = {
  routesForRole: (role, routes) => role === 'head' ? routes :
    routes.filter((route) => manager.has(new URL(route, origin).searchParams.get('tab'))),
  async onState({page, role, theme, width, route, tab}) {
    if (route !== warehouse || tab) return;
    await page.getByText('Снимок получен с предупреждениями', {exact: true}).waitFor();
    await page.screenshot({path: path.join(output, `warehouse-${role}-${theme}-${width}.png`), fullPage: true});
  },
  afterSweep: checkWarehouse,
};
(process.argv.includes('--flow-only') ? runFlowOnly() : main(checks)).catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
