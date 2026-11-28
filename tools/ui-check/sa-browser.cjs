/* Offline Chromium acceptance for the site settings and separate Tilda origin. */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require(process.env.PW);
const platform = 'http://127.0.0.1:13292';
const api = 'http://127.0.0.1:13293';
const tilda = 'http://127.0.0.1:13294';
const allowed = new Set([platform, api, tilda]);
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
  await page.getByRole('tab', { name: 'Сайт и API', exact: true }).waitFor();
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
    await editor.getByRole('textbox', { name: 'Разрешённые сайты, по одному в строке' }).fill(tilda);
    assert.equal(await editor.getByRole('checkbox', { name: 'Точные остатки' }).isDisabled(), true);
    await editor.getByRole('button', { name: 'Сохранить' }).click();
    const issued = page.getByRole('dialog', { name: 'Ключ создан' });
    const key = await issued.getByRole('textbox', { name: 'Новый ключ' }).inputValue();
    assert.match(key, /^stp_[a-zA-Z0-9]{40}$/);
    await issued.getByRole('button', { name: 'Закрыть', exact: true }).click();

    await page.getByRole('button', { name: 'Блок для Tilda', exact: true }).click();
    const block = page.getByRole('dialog', { name: 'Блок для Tilda' });
    await block.locator('input[type=password]').fill(key);
    await block.getByRole('button', { name: 'Подставить ключ' }).click();
    const html = await block.getByRole('textbox', { name: 'HTML для Tilda' }).inputValue();
    assert.ok(html.includes(key));
    const documentHtml = '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Витрина SlimTeam</title>' +
      html.replace(platform, api) + '</html>';
    await fs.writeFile(path.join(artifact, 'index.html'), documentHtml);
    await block.getByRole('button', { name: 'Закрыть', exact: true }).click();

    await page.getByRole('tab', { name: 'Товары на сайте', exact: true }).click();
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
    await readonly.getByRole('tab', { name: 'Товары на сайте', exact: true }).click();
    await readonly.getByRole('button', { name: 'Гранола тестовая' }).waitFor();
    assert.equal(await readonly.getByRole('button', { name: 'Опубликовать все активные с карточками' }).count(), 0);
    await manager.close();

    const visitor = await context(browser, 390);
    const storefront = await visitor.newPage();
    await storefront.goto(tilda);
    await storefront.getByRole('heading', { name: 'Гранола тестовая' }).waitFor();
    await storefront.getByRole('combobox', { name: 'Категория' }).selectOption('sweets');
    await storefront.getByText('Нет опубликованных товаров в этой категории.').waitFor();
    await storefront.getByRole('combobox', { name: 'Категория' }).selectOption('breakfast');
    await storefront.getByRole('button', { name: 'Подробнее' }).click();
    const details = storefront.getByRole('dialog', { name: 'Подробнее о товаре' });
    await details.getByText(/Овёс, яблоко/).waitFor();
    await details.getByText(/На 100 г/).waitFor();
    await details.getByRole('button', { name: 'Закрыть' }).click();
    await storefront.screenshot({ path: path.join(artifact, 'tilda.png'), animations: 'disabled', fullPage: true });
    // Serve the exact same block from a different Origin without opening a fourth port.
    await storefront.route(platform + '/sa-tilda-denied', route => route.fulfill({ contentType: 'text/html', body: documentHtml }));
    await storefront.goto(platform + '/sa-tilda-denied');
    assert.equal(new URL(storefront.url()).origin, platform);
    await storefront.getByText(/Проверьте, что адрес сайта разрешён для ключа API/).waitFor();
    await visitor.close();
    console.log('Chromium: ключ, права менеджера, публикация, JSON, Tilda и отказ по Origin — OK');
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
