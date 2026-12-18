// Reuse the standard sweep's single browser for the dark-theme matrix and PP1 mutations.
const { fixturePassword } = require('./fixture-password.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const base = process.env.BASE || 'http://127.0.0.1:13242';
const out = process.env.PP1_SHOTS;
const directory = process.env.PP1_STAND_DIR;
const flowId = process.env.PP1_FLOW_ID || 'pp1-flow';
if (!out || !directory) throw new Error('PP1_SHOTS and PP1_STAND_DIR must point at the PP1 fixture directories');
fs.mkdirSync(out, {recursive: true});

// Focus and menu audits may close an inspector. Open each viewport from its URL.
process.env.MATRIX = '0';
const addresses = ['empty', 'running', 'ready'].map(state => `/new-products?kind=idea&selected=pp1-${state}`);

async function capture({page, role, theme, width, route}) {
  const state = route.match(/selected=pp1-(empty|running|ready)$/)?.[1];
  assert.ok(state);
  const block = page.locator('[data-pp1]').last();
  const states = {
    empty: 'Нет данных. Поиск для этой идеи ещё не запускали.',
    running: 'ИИ ищет производителей…',
    ready: 'Ягодная фабрика',
  };
  await block.getByText(states[state], {exact: true}).first().waitFor({timeout: 15000});
  await block.evaluate(element => element.scrollIntoView({block: 'start'}));
  await page.screenshot({path: path.join(out, `${role}-${state}-${width}-${theme}.png`)});
  if (state === 'ready') {
    const candidate = block.locator('.pp1-candidate').first();
    await candidate.locator('summary', {hasText: 'Доказательства'}).click();
    const source = candidate.getByRole('link', {name: 'Ягодная фабрика'}).first();
    assert.equal(await source.getAttribute('href'), 'https://factory.example/products');
    const columns = await candidate.locator('.pp1-row').evaluate(row => getComputedStyle(row).gridTemplateColumns.split(' ').length);
    assert.equal(columns, width === 390 ? 1 : 4);
    await candidate.evaluate(element => element.scrollIntoView({block: 'start'}));
    await page.screenshot({path: path.join(out, `${role}-evidence-${width}-${theme}.png`)});
    await block.evaluate(element => element.scrollIntoView({block: 'start'}));
  }
  assert.ok(await block.evaluate(element => element.scrollWidth <= element.clientWidth + 1), 'PP1 block fits its viewport');
}

async function session(browser, role, width = 1440) {
  const page = await browser.newPage({viewport: {width, height: 900}, serviceWorkers: 'block', colorScheme: 'dark'});
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    return url.origin === base ? route.continue() : route.abort();
  });
  await page.route('**/api/v3/me', async route => {
    const response = await route.fetch();
    const me = await response.json();
    if (me.prefs) me.prefs = {...me.prefs, theme: 'dark', open_tabs: [], reduced_motion: true,
      help_progress: Object.fromEntries(['shell', 'home', 'new-products'].flatMap(s =>
        [1, 2, 3].map(n => [`${s}-v${n}`, 'skipped']))), onboarding: {dismissed: true}};
    await route.fulfill({response, json: me});
  });
  const login = await page.request.post(`${base}/api/auth/local/login`, {
    headers: {origin: base}, data: {login: `pp1-${role}`, password: fixturePassword()},
  });
  assert.ok(login.ok(), `Sign-in as ${role}: ${login.status()}`);
  return page;
}

async function runFlow(browser) {
  fs.writeFileSync(path.join(directory, 'run-flow'), '');
  const marketplace = await session(browser, 'mp-only');
  const denied = await marketplace.request.get(`${base}/api/v3/new-products/ideas/pp1-ready/supplier-research/briefs`);
  assert.equal(denied.status(), 403);
  await marketplace.close();

  const page = await session(browser, 'buyer', 390);
  try {
    const url = `${base}/new-products?kind=idea&selected=${encodeURIComponent(flowId)}`;
    await page.goto(url);
    const block = page.locator('[data-pp1]');
    await block.getByRole('button', {name: 'Подготовить ТЗ', exact: true}).click();
    assert.ok(await block.locator('option[value=china]').isDisabled());
    await block.getByLabel('География', {exact: true}).selectOption('eaeu');
    await block.getByLabel('Пробная и серийная партии').fill('Пробная партия 1 500 шт.');
    await block.getByRole('button', {name: 'Сохранить черновик'}).click();
    await block.getByText('Черновик ждёт согласования продактом.').waitFor();
    const approver = await session(browser, 'approver');
    try {
      await approver.goto(url);
      await approver.locator('[data-pp1]').getByRole('button', {name: 'Согласовать публичное ТЗ'}).click();
      await approver.locator('[data-pp1]').getByText(/Редакция ТЗ 1 · Согласовано/).waitFor();
    } finally {
      await approver.close();
    }
    await page.reload();
    await block.getByRole('button', {name: 'Найти поставщиков'}).click();
    await block.getByText(/Поиск в очереди|ИИ ищет производителей/).first().waitFor();
    const candidate = block.locator('.pp1-candidate').first();
    assert.equal(await candidate.locator('.pp1-row strong').textContent({timeout: 15000}), 'Ягодная фабрика');
    await candidate.locator('summary', {hasText: 'Проверка закупщика'}).click();
    await candidate.getByLabel('Комментарий закупщика').fill('Сайт и минимальную партию сверили');
    await candidate.getByRole('button', {name: 'Сохранить проверку'}).click();
    await candidate.getByRole('checkbox', {name: 'В короткий список: Ягодная фабрика'}).check();
    await block.getByRole('button', {name: 'Опубликовать список'}).click();
    await block.getByText('Опубликованный короткий список', {exact: true}).waitFor();
    await block.getByText('Показать список', {exact: true}).click();
    await block.getByRole('region', {name: 'Короткий список', exact: true})
      .getByText('Сайт и минимальную партию сверили').waitFor();
    const queue = await (await page.request.get(`${base}/api/v3/jobs`)).json();
    const entry = queue.items.find(item => item.code === 'supplier_deep_research' &&
      item.href && new URL(item.href, base).searchParams.get('selected') === flowId);
    assert.equal(entry.status, 'done');
    assert.ok(new URL(entry.href, base).searchParams.get('supplierRun'));
    await page.goto(base + entry.href);
    assert.equal(await block.locator('.pp1-candidate .pp1-row strong').first().textContent(), 'Ягодная фабрика');
    console.log('PP1 Playwright: buyer draft → confirmation → queue → evidence → review → publication → result link; marketplace-only 403');
  } finally {
    await page.close();
  }
}

require('./sweep.cjs').main({onState: capture, afterSweep: runFlow, routesForRole: () => addresses})
  .catch(error => { console.error(error); process.exitCode = 1; });
