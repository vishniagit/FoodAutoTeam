/* Offline Chromium acceptance for the site settings. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require(process.env.PW);
const platform = 'http://127.0.0.1:13292';
const api = 'http://127.0.0.1:13293';
const allowed = new Set([platform, api]);
const artifact = process.env.SA_BROWSER_DIR;
const fixturePhoto = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 260"><rect width="360" height="260" fill="#edf3e9"/><rect x="110" y="35" width="140" height="190" rx="22" fill="#d9e8d2"/><circle cx="180" cy="137" r="50" fill="#96bc88"/><text x="180" y="141" text-anchor="middle" font-size="16" fill="#21351f">ГРАНОЛА</text></svg>';

async function context(browser, width = 1440) {
  const ctx = await browser.newContext({ viewport: { width, height: width < 500 ? 840 : 1000 }, serviceWorkers: 'block' });
  await ctx.route('**/*', async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (allowed.has(url.origin)) return route.continue();
    if (request.resourceType() === 'image')
      return route.fulfill({ contentType: 'image/svg+xml', body: fixturePhoto });
    return route.abort();
  });
  return ctx;
}

async function login(ctx, role) {
  const response = await ctx.request.post(platform + '/api/auth/local/login', {
    headers: { Origin: platform },
    data: { login: 'sa-' + role, password: 'sa-offline-fixture' },
  });
  assert.equal(response.status(), 200);
  const page = await ctx.newPage();
  await page.goto(platform + '/settings?tab=site');
  await page.getByRole('tab', { name: 'Интернет-магазин и API', exact: true }).waitFor();
  return page;
}

async function run() {
  const browser = await chromium.launch({ executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  try {
    const head = await context(browser);
    const page = await login(head, 'head');
    await page.getByRole('button', { name: 'Создать ключ', exact: true }).click();
    const editor = page.getByRole('dialog', { name: 'Создать ключ' });
    await editor.getByRole('textbox', { name: 'Название ключа' }).fill('Витрина стенда');
    assert.equal(await editor.getByRole('textbox', { name: 'Разрешённые адреса витрин, по одному в строке' }).inputValue(), '');
    assert.equal(await editor.getByRole('checkbox', { name: 'Точные остатки' }).isDisabled(), true);
    await editor.getByRole('button', { name: 'Сохранить' }).click();
    const issued = page.getByRole('dialog', { name: 'Ключ создан' });
    const key = await issued.getByRole('textbox', { name: 'Новый ключ' }).inputValue();
    assert.match(key, /^stp_[a-zA-Z0-9]{40}$/);
    await issued.getByRole('button', { name: 'Закрыть', exact: true }).click();

    await page.getByRole('tab', { name: 'Карточки товаров', exact: true }).click();
    await page.getByRole('button', { name: 'Опубликовать все активные с карточками' }).click();
    const batch = page.getByRole('dialog', { name: 'Опубликовать активные товары' });
    await batch.getByText(/Granola-01/).waitFor();
    assert.equal(await batch.getByText(/Архивный товар/).count(), 0);
    await batch.getByRole('button', { name: 'Опубликовать этот список' }).click();
    await batch.waitFor({ state: 'hidden' });
    await page.getByRole('button', { name: 'Гранола тестовая' }).click();
    const item = page.getByRole('dialog', { name: 'Гранола тестовая' });
    await item.getByText('Предпросмотр сохранённой карточки').waitFor();
    await item.getByText('JSON ответа').click();
    await item.getByText(/"price": 200/).waitFor();
    await item.getByRole('button', { name: 'Закрыть', exact: true }).click();
    await page.screenshot({ path: path.join(artifact, 'settings.png'), animations: 'disabled' });
    await head.close();

    const manager = await context(browser, 390);
    const readonly = await login(manager, 'manager');
    await readonly.getByRole('heading', { name: 'Ключи доступа' }).waitFor();
    assert.equal(await readonly.getByRole('button', { name: 'Создать ключ' }).count(), 0);
    await readonly.getByRole('tab', { name: 'Карточки товаров', exact: true }).click();
    await readonly.getByRole('button', { name: 'Гранола тестовая' }).waitFor();
    assert.equal(await readonly.getByRole('button', { name: 'Опубликовать все активные с карточками' }).count(), 0);
    await manager.close();

    console.log('Chromium: ключ, права менеджера, публикация и JSON — OK');
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
