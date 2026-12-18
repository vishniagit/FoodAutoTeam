/** PP3 feature flow and dark-theme sweep in one Chromium instance. */
const { fixturePassword } = require('./fixture-password.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const base = `http://${process.env.PP3_LOOPBACK || '127.0.0.1'}:13242`;
const stand = process.env.PP3_STAND;
const shots = process.env.PP3_SHOTS;
const fixtures = JSON.parse(fs.readFileSync(path.join(stand, 'routes.json'), 'utf8'));
const visual = fixtures.visual;
const known = new Map([[visual.idea, 'comparison'], [visual.sample, 'sample'], [visual.launch, 'launch'], [visual.purchase, 'purchase']]);
fs.mkdirSync(shots, { recursive: true });
Object.assign(process.env, {
  BASE: base, ROLES: 'head,manager', WIDTHS: '1440,390', THEMES: 'dark', ROUTES: visual.idea,
  MATRIX: '0', REDUCED_MOTION: 'reduce', MAX_TABS: '0', EVIDENCE: 'none',
  OUT: path.join(stand, 'sweep'), HEAD_LOGIN: 'pp3-head', HEAD_PASSWORD: fixturePassword(),
  MANAGER_LOGIN: 'pp3-manager', MANAGER_PASSWORD: fixturePassword(),
  CHECKS: 'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,v20',
});
const scope = (page) => page.locator('[data-pp2="comparison"]').last();
const dialog = (page) => page.getByRole('dialog').last();
const show = (page, name) => page.getByRole('button', { name, exact: true }).filter({ visible: true }).first().click();
async function compare(page) {
  const button = page.locator('[data-pp1]').last().getByRole('button', { name: 'Сравнение и выбор', exact: true });
  await button.scrollIntoViewIfNeeded().catch(() => {});
  for (let attempt = 0; attempt < 3 && !await scope(page).isVisible(); attempt++) {
    await button.click();
    await scope(page).waitFor({timeout: 2500}).catch(() => {});
  }
  await scope(page).getByRole('heading', { name: 'Сравнение и выбор', exact: true }).waitFor();
}
async function photo(page, name, anchor) {
  if (anchor) await anchor.evaluate(el => el.scrollIntoView({ block: 'start' }));
  await page.mouse.move(2, 2);
  await page.screenshot({path: path.join(shots, name + '.png')});
}

async function onState({page, role, width, route}) {
  const view = known.get(route);
  page.setDefaultTimeout(12000);
  if (view === 'comparison') {
    await compare(page);
    await scope(page).getByText('Условия комитета', {exact: true}).filter({visible: true}).waitFor();
    assert.equal(await scope(page).locator('.pp2-matrix').isVisible(), width === 1440);
    assert.equal(await scope(page).locator('.pp2-narrow').isVisible(), width === 390);
    assert.equal(await scope(page).getByRole('button', {name: 'Выбрать поставщика'}).count(), role === 'head' ? 1 : 0);
    await photo(page, `${role}-${view}-${width}-dark`, scope(page));
  } else if (view === 'sample') {
    await page.locator('[data-pp3="sample"]').getByText('Сверено с ТЗ', {exact: false}).first().waitFor();
    assert.equal(await page.getByText(/800(?:,00)?\s₽/).count() > 0, role === 'head');
    assert.ok(await page.locator('.pp3-checklist dt').evaluateAll(labels =>
      labels.every(label => label.scrollWidth <= label.clientWidth + 1)), 'Checklist labels fit their columns');
    await photo(page, `${role}-${view}-${width}-dark`, page.locator('[data-pp3="sample"]'));
  } else if (view === 'launch') {
    const choice = page.locator('[data-pp3="launch-choice"]').filter({visible: true});
    await choice.getByRole('link', {name: 'Принят', exact: true}).waitFor();
    assert.match(await choice.innerText(), /Ягодная фабрика/);
    await photo(page, `${role}-${view}-${width}-dark`, page.locator(".ak3-milestones"));
  } else if (view === 'purchase') {
    await page.locator('[data-pp3="order-prefill"]').waitFor();
    assert.equal(await dialog(page).getByLabel('Количество, шт.').inputValue(), '120');
    await photo(page, `${role}-${view}-${width}-dark`);
  }
}

async function flow(browser) {
  const page = await browser.newPage({ viewport: {width: 1440, height: 900}, colorScheme: 'dark',
    serviceWorkers: 'block', locale: 'ru-RU', timezoneId: 'Europe/Moscow' });
  page.setDefaultTimeout(15000);
  try {
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      return url.origin === base || ['blob:', 'data:'].includes(url.protocol) ? route.continue() : route.abort();
    });
    await page.route('**/api/v3/me', async route => {
      const response = await route.fetch();
      if (!response.ok()) return route.fulfill({response});
      const me = await response.json();
      if (me.prefs) me.prefs = {...me.prefs, theme: 'dark', open_tabs: [], reduced_motion: true,
        help_progress: Object.fromEntries(['shell', 'home', 'new-products', 'supply'].flatMap(section =>
          [1, 2, 3].map(n => [`${section}-v${n}`, 'skipped']))), onboarding: {dismissed: true}};
      await route.fulfill({response, json: me});
    });
    const session = await page.request.post(base + '/api/auth/local/login', {headers: {origin: base},
      data: {login: 'pp3-head', password: fixturePassword()}});
    assert.ok(session.ok());
    await page.goto(base + fixtures.flow.idea, {waitUntil: 'domcontentloaded'});
    await compare(page);
    const first = scope(page).locator('.pp3-candidate-actions').first();
    await first.getByRole('button', {name: 'Заказать образец', exact: true}).click();
    await dialog(page).getByLabel('Количество, шт.').fill('10');
    await dialog(page).getByLabel('Стоимость партии, ₽').fill('750');
    await dialog(page).getByLabel('Ожидаемое получение').fill(new Date(Date.now() + 86400000 * 8).toISOString().slice(0, 10));
    await dialog(page).getByRole('button', {name: 'Сохранить', exact: true}).click();
    await dialog(page).getByRole('link', {name: 'Образцы', exact: true}).click();
    await show(page, 'Назначить проверяющих');
    await dialog(page).getByLabel('Проверяющий', {exact: true}).selectOption('pp3-head');
    await dialog(page).getByRole('checkbox', {name: 'Ольга, руководитель', exact: true}).check();
    await dialog(page).getByRole('button', {name: 'Сохранить', exact: true}).click();
    await page.getByRole('dialog', {name: 'Назначить проверяющих', exact: true}).waitFor({state: 'hidden'});
    await show(page, 'Отметить отправку');
    await dialog(page).getByLabel('Трек или реквизиты', {exact: true}).fill('Трек 102');
    await dialog(page).getByRole('button', {name: 'Сохранить', exact: true}).click();
    await show(page, 'Отметить получение');
    await dialog(page).getByLabel('Партия', {exact: true}).fill('ПП 19/11');
    await dialog(page).getByRole('button', {name: 'Сохранить', exact: true}).click();
    await show(page, 'Заполнить чек-лист');
    for (const input of await dialog(page).getByLabel('Комментарий', {exact: true}).all()) await input.fill('Соответствует ТЗ');
    await photo(page, 'head-checklist-1440-dark');
    await dialog(page).getByRole('button', {name: 'Сохранить', exact: true}).click();
    await show(page, 'Принять образец');
    await dialog(page).getByLabel('Замечания', {exact: true}).fill('Маркировка и дегустация подтверждены');
    await dialog(page).getByRole('button', {name: 'Сохранить', exact: true}).click();
    await page.getByText('Образец · Принят', {exact: true}).waitFor();
    await page.goto(base + fixtures.flow.idea, {waitUntil: 'domcontentloaded'});
    await compare(page);
    await scope(page).locator('.pp3-candidate-actions').first().getByRole('button', {name: 'Выбрать поставщика'}).click();
    await dialog(page).getByRole('button', {name: 'Обновить предпросмотр', exact: true}).click();
    await dialog(page).getByText(/Совпадает регистрационный номер/).waitFor();
    await dialog(page).getByLabel('Способ переноса').selectOption('existing');
    await dialog(page).getByLabel('Карточка в справочнике').selectOption({label: 'Ягодная фабрика'});
    await dialog(page).getByRole('button', {name: 'Обновить предпросмотр', exact: true}).click();
    await photo(page, 'head-preview-1440-dark');
    await dialog(page).getByRole('button', {name: 'Подтвердить выбор', exact: true}).click();
    await dialog(page).getByText(/Выбор сохранён/).waitFor();
    await page.keyboard.press('Escape');
    await show(page, 'Сверить перед закупкой');
    await dialog(page).getByRole('button', {name: 'Обновить предпросмотр', exact: true}).click();
    await dialog(page).getByRole('link', {name: 'Перейти в закупки', exact: true}).click();
    await page.locator('[data-pp3="order-prefill"]').waitFor();
    assert.equal(await dialog(page).getByLabel('Количество, шт.').inputValue(), '120');
    const created = page.waitForResponse(response => response.url().endsWith('/v3/supply/procurement/orders') &&
      response.request().method() === 'POST');
    await dialog(page).getByRole('button', {name: 'Создать заказ', exact: true}).click();
    const response = await created;
    assert.equal(response.status(), 201, await response.text());
    const order = await response.json();
    assert.equal((order.data ?? order).status, 'draft');
    console.log('PP3 Playwright: заказ образца, назначение, получение, чек-лист, принятие, выбор и черновик закупки');
  } catch (error) {
    console.error(await dialog(page).innerText({timeout: 2000}).catch(() => 'Диалог закрыт'));
    await page.screenshot({path: path.join(stand, 'failed-flow.png')}).catch(() => {});
    throw error;
  } finally {
    await page.close();
  }
}

require('./sweep.cjs').main({
  async onState(context) {
    try {
      await onState(context);
    } catch (error) {
      console.error(context.role, context.width, context.route, error.stack);
      console.error(await context.page.locator('[data-pp1]').last().innerText({timeout: 2000}).catch(() => 'Панель поставщиков не открылась'));
      await context.page.screenshot({path: path.join(stand, 'failed-state.png')}).catch(() => {});
      throw error;
    }
  },
  afterSweep: browser => { if (!browser) throw new Error('Обход не завершён'); return flow(browser); },
  routesForRole: role => [visual.idea, visual.sample, visual.launch, ...(role === 'head' ? [visual.purchase] : [])],
}).catch(error => { console.error(error); process.exitCode = 1; });
