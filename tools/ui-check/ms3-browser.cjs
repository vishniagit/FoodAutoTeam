/** Run one Playwright browser for MS3 interactions and visual coverage. */
const { fixturePassword } = require('./fixture-password.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const base = 'http://127.0.0.1:13250';
const directory = path.resolve(process.argv[2]);
if (path.dirname(directory) !== '/tmp' || !path.basename(directory).startsWith('codex-MS3-'))
  throw new Error('Use a /tmp/codex-MS3-* directory');
assert.ok(process.env.AXE && fs.existsSync(process.env.AXE), 'Set AXE to the installed axe.min.js');
const routes = {
  wb: '/sales?tab=ads&marketing=campaigns&provider=wb&period=2026-11-13%3A2026-11-19&compare=previous_period',
  ozon: '/sales?tab=ads&marketing=campaigns&provider=ozon&period=2026-11-13%3A2026-11-19&compare=previous_period',
  seo: '/insights?tab=seo&period=2026-11-13%3A2026-11-19',
  sync: '/settings?tab=synchronizations',
};
const phrase = 'фруктовый мармелад без сахара с лимоном и апельсином для большой подарочной коробки к празднику';
const password = fixturePassword();
const shots = path.join(directory, 'screens');
fs.mkdirSync(shots, {recursive: true});
Object.assign(process.env, {
  BASE: base, HEAD_LOGIN: 'ms3-head', MANAGER_LOGIN: 'ms3-manager',
  HEAD_PASSWORD: password, MANAGER_PASSWORD: password,
  ROLES: 'head,manager', WIDTHS: '1440,390', THEMES: 'light,dark',
  ROUTES: Object.values(routes).join(','), MATRIX: '1', MAX_TABS: '0',
  CHECKS: 'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,v20',
  OUT: path.join(directory, 'sweep'), REDUCED_MOTION: 'reduce', EVIDENCE: 'sample',
});
const checked = new Set();
const failures = [];
const wired = new WeakSet();
const supplementalErrors = [];

const visible = (page, text) => page.getByText(text, {exact: true}).filter({visible:true}).first();
const button = (page, name) => page.getByRole('button', {name, exact: true}).filter({visible:true}).first();
const table = (page, id) => page.locator(`[data-table-id="${id}"]`).filter({visible: true}).first();

async function selectSku(page, label) {
  await page.getByRole('combobox', {name: 'SKU', exact:true}).filter({visible:true}).first().click();
  await page.getByRole('option', {name: label}).filter({visible:true}).first().click();
}

async function onState({page, role, theme, width, route}) {
  const view = Object.keys(routes).find(key => routes[key] === route);
  if (!view) return;
  const state = `${role}-${view}-${width}-${theme}`;
  if (checked.has(state)) return;
  if (!wired.has(page)) {
    wired.add(page);
    page.on('pageerror', error => console.error('pageerror', error.stack));
    await page.route('**/api/v3/explain', async route => route.fulfill({response: await route.fetch({
      maxRedirects:0, headers:{...route.request().headers(), origin:base},
    })}));
  }
  page.setDefaultTimeout(7000);

  try {
    if (view === 'wb') {
      const clusters = table(page, 'ads-search.clusters');
      if (!await clusters.isVisible()) {
        await button(page, 'Кампания 81').click();
        await table(page, 'ads-search.wb.products').getByRole('button', {name:'Фруктовый мармелад без сахара',exact:true}).first().click();
      }
      await clusters.getByText(phrase, {exact: true}).first().waitFor();
      const waste = clusters.getByText('Тратит без заказов', {exact: true});
      await page.locator('.ms3-campaign-strip').first().waitFor();
      assert.equal(await page.getByText('WB не передаёт выручку по кластерам.', {exact:true}).count(), 0);
      if (role === 'head') {
        await waste.first().waitFor();
        await clusters.getByText('300,00 ₽', {exact: true}).first().waitFor();
        if (!(await page.getByText('Черновик минус-фраз', {exact:true}).first().isVisible())) throw new Error('Head cannot open the draft form');
        if (width === 1440) await clusters.getByRole('button', {name:'Цена заказа',exact:true}).waitFor();
      } else {
        assert.equal(await waste.count(), 0);
        assert.equal(await clusters.getByText(/₽/).count(), 0);
      }
    } else if (view === 'ozon') {
      const products = table(page, 'ads-search.ozon.products');
      if (!await products.isVisible()) await button(page, 'Товары с оплатой за клик').click();
      await products.getByText('Мармелад Ozon', {exact: true}).first().waitFor();
      assert.equal(await page.getByText('Ozon Performance не подключён.', {exact:true}).count(), 0);
      await page.locator('.ms3-campaign-meta').first().waitFor();
      await page.locator('.kpi-grid .kpi-comparison').filter({hasText:/100/}).first().waitFor();
      if (role === 'head') await products.getByText('80,12 ₽', {exact: true}).first().waitFor();
    } else if (view === 'seo') {
      await page.getByRole('heading', {name:'Поиск и SEO', level:1}).waitFor();
      assert.equal(await page.locator('.live-nav-row [aria-current="page"]').count(), 1);
      const check = table(page, 'seo.card');
      if (!await check.isVisible()) await selectSku(page, /MAR-123/);
      await check.getByText(phrase, {exact:true}).first().waitFor();
      await check.getByText(/апельсином/).first().waitFor();
      await visible(page, 'По рекламным показам WB; запросы без рекламы не видны.').waitFor();
      await table(page, 'seo.clusters').getByRole('button', {name:'мармелад лимонный',exact:true}).first().click();
      await page.locator('figure').filter({hasText:/Ср. позиция/}).first().waitFor();
      await page.getByRole('link', {name:'Открыть в фабрике карточек'}).waitFor();
      await table(page, 'seo.zones').getByText('95,00 %', {exact:true}).first().waitFor();
      if (role === 'head') {
        const position = page.locator('[data-chart-id="seo.avg_position"]');
        const orders = page.locator('[data-chart-id="seo.orders"]');
        await position.waitFor();
        await orders.locator('.chart-total').getByText(/2.*шт/).waitFor();
        assert.equal(await position.locator('.chart-total').count(), 0);
        await page.locator('[data-screen-block="seo-dynamics"]')
          .filter({visible:true}).first().screenshot({path:path.join(shots, `seo-dynamics-${width}-${theme}.png`), animations:'disabled'});
      }
    } else {
      await visible(page, 'Ozon Performance не подключён.').waitFor();
      assert.equal(await page.getByText('Поисковые запросы WB', {exact:true}).count(), 0);
    }

    await page.mouse.move(1, 1);
    if (view !== 'sync') {
      await page.locator(view === 'wb' ? '[data-table-id="ads-search.clusters"]' :
        view === 'ozon' ? '[data-table-id="ads-search.ozon.products"]' : '[data-table-id="seo.clusters"]')
        .filter({visible:true}).first().scrollIntoViewIfNeeded();
    }
    await page.screenshot({path: path.join(shots, state + '.png'), animations: 'disabled'});
    checked.add(state);
  } catch (error) {
    const note = `${state} · ${String(error.message || error).slice(0, 750)}`;
    failures.push(note);
    console.error(note);
    await page.screenshot({path:path.join(shots, state + '-failed.png')}).catch(() => {});
  }
}

async function fixturePage(browser, login) {
  const page = await browser.newPage({viewport:{width:1440,height:900}, locale:'ru-RU', serviceWorkers:'block',
    reducedMotion:'reduce', timezoneId:'Europe/Moscow'});
  page.setDefaultTimeout(8000);
  page.on('console', message => { if (message.type() === 'error') supplementalErrors.push(message.text()); });
  page.on('pageerror', error => supplementalErrors.push(error.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== base && !['data:', 'blob:'].includes(url.protocol)) return route.abort();
    return route.continue();
  });
  await page.route('**/api/v3/me', async route => {
    const response = await route.fetch();
    if (!response.ok() || route.request().method() !== 'GET') return route.fulfill({response});
    const body = await response.json();
    const sections = ['shell', 'home', 'sales', 'settings', 'insights'];
    await route.fulfill({response, json:{...body, prefs:{...body.prefs,
      onboarding:{...body.prefs.onboarding,dismissed:true},
      help_progress:Object.fromEntries(sections.flatMap(section => [1,2,3].map(v => [`${section}-v${v}`, 'skipped'])))}}});
  });
  const response = await page.request.post(base + '/api/auth/local/login', {
    data: {login, password}, headers:{origin:base}, maxRedirects:0,
  });
  assert.ok(response.ok(), `Local sign-in status ${response.status()}`);
  return page;
}

async function checkOzonEmpty(browser) {
  const empty = await fixturePage(browser, 'ms3-empty');
  try {
    const fallback = empty.waitForResponse(response => new URL(response.url()).pathname === '/api/v3/sales/ads' && response.ok());
    await empty.goto(base + routes.ozon);
    await visible(empty, 'Ozon Performance не подключён.').waitFor();
    await fallback;
    await empty.screenshot({path:path.join(shots,'ozon-not-connected.png'), animations:'disabled'});
    assert.equal(await empty.getByText(/Кампании — только WB/).count(), 0);
    assert.equal(await empty.locator('main .kpi-grid').count(), 0);
  } finally {
    await empty.close();
  }
  assert.deepEqual(supplementalErrors, [], 'No browser errors on empty Ozon');
}

async function afterSweep(browser) {
  if (failures.length) console.error(failures.join('\n'));
  await checkOzonEmpty(browser);

  const head = await fixturePage(browser, 'ms3-head');
  await head.goto(base + routes.seo);
  await selectSku(head, /Чай без рекламы/);
  await visible(head, 'По этому товару нет рекламных показов — кластеры появятся после запуска кампании').waitFor();
  await head.screenshot({path:path.join(shots,'seo-no-ads.png'), animations:'disabled'});
  await head.goto(base + routes.wb);
  await head.locator('.connection.connected').waitFor();
  await button(head, 'Кампания 81').click();
  await table(head, 'ads-search.wb.products').getByRole('button', {name:'Печенье',exact:true}).first().click();
  await visible(head, 'WB не вернул кластеры для этого SKU за выбранный период.').waitFor();
  await head.screenshot({path:path.join(shots,'wb-no-clusters.png'), animations:'disabled'});
  await selectSku(head, /123/);
  await visible(head,'Черновик минус-фраз').click();
  await head.getByRole('textbox', {name:'Новые минус-фразы'}).fill('подарочный опт');
  await head.getByRole('checkbox', {name:'Убрать «мармелад оптом»'}).check();
  const created = head.waitForResponse(res => res.request().method() === 'POST' && new URL(res.url()).pathname === '/api/v3/actions');
  await button(head, 'Сохранить черновик').click();
  const saved = await created;
  assert.equal(saved.status(), 201);
  const action = (await saved.json()).items[0];
  assert.deepEqual(action.request.body.norm_queries, ['подарочный опт']);
  await button(head, 'Открыть сохранённый черновик').click();
  const draft = head.getByRole('dialog',{name:'Черновик минус-фраз'});
  await draft.getByText('Было 1 → станет 1 (+1, −1)',{exact:true}).waitFor();
  await draft.locator('del').filter({hasText:'мармелад оптом'}).waitFor();
  await draft.getByText('Боевые записи выключены. Подтверждение запустит проверку без отправки на WB.', {exact:true}).waitFor();
  assert.equal(await head.locator('.connection-banner').count(), 0);
  assert.equal(await head.getByText(/Нет связи · Оболочка доступна/).count(), 0);
  await draft.getByRole('textbox').fill('Сухая проверка на фикстуре MS3');
  await head.screenshot({path:path.join(shots,'wb-draft.png'), animations:'disabled'});
  const confirmed = head.waitForResponse(res => res.request().method() === 'POST' && new URL(res.url()).pathname === `/api/v3/actions/${action.id}/confirm`);
  await draft.getByRole('button', {name:'Подтвердить действие', exact:true}).click();
  assert.equal((await confirmed).status(), 200);
  await head.close();
  assert.deepEqual(supplementalErrors, [], 'No browser errors in supplemental states');
  assert.equal(checked.size, 32, 'Expected coverage for the selected routes and viewports');
  console.log('32 browser states plus no-ad SKU, disconnected Ozon, empty cluster list and draft using real SSE');
}

if (require.main === module) require('./sweep.cjs').main({onState, afterSweep}).then(() => {
  const defects = JSON.parse(fs.readFileSync(path.join(directory, 'sweep', 'defects.json'), 'utf8'));
  const coverage = JSON.parse(fs.readFileSync(path.join(directory, 'sweep', 'coverage.json'), 'utf8'));
  assert.equal(coverage.length, 32);
  assert.equal(defects.length, 0, 'The browser sweep must have no defects or errors');
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});

module.exports = {checkOzonEmpty};
