/** MS1 acceptance on the isolated SQLite fixture and compiled preview. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const work = path.resolve(process.argv[2]);
assert.equal(path.dirname(work), '/tmp');
assert.ok(path.basename(work).startsWith('codex-MS1-'));
const fixture = JSON.parse(fs.readFileSync(path.join(work, 'stand-routes.json'), 'utf8'));
const base = 'http://127.0.0.1:13246';
const shots = path.join(work, 'shots');
fs.mkdirSync(shots, {recursive:true});

const product = '/products/sku';
const pulse = product + '?tab=pulse';
const calculator = '/new-products?tab=research';
const idea = '/new-products?kind=idea&selected=' + fixture.idea;
const replenishment = '/supply?tab=replenishment';
const settings = '/settings?tab=attention';
const common = ['/', '/products', product, pulse];
const cases = {
  head: [...common, replenishment, calculator, idea, settings, '/products/empty?tab=pulse', '/products/one-week?tab=pulse'],
  manager: common,
  buyer: [...common, replenishment],
};
Object.assign(process.env, {
  BASE:base, HEAD_LOGIN:'ms1-head', MANAGER_LOGIN:'ms1-manager', BUYER_LOGIN:'ms1-buyer',
  HEAD_PASSWORD:'MS1-local-fixture', MANAGER_PASSWORD:'MS1-local-fixture', BUYER_PASSWORD:'MS1-local-fixture',
  ROLES:'head,manager,buyer', WIDTHS:'1440,390', THEMES:'light,dark', ROUTES:'/products',
  MAX_TABS:'0', MATRIX:'0', REDUCED_MOTION:'reduce', OUT:path.join(work, 'sweep'),
  CHECKS:'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,v20',
  EVIDENCE:'none',
});
const wired = new WeakSet(), failures = [], screenshots = new Set(), exercised = new Set();
const selectors = ['**/api/v3/explain', '**/api/v3/new-products/unit-calculator*',
  '**/api/v3/new-products/ideas/*/unit-calculations*', '**/api/v3/products/*/pulse/export*'];

function watch(page, matcher) {
  return page.waitForResponse(response => matcher(new URL(response.url()), response.request().method(), response.request()), {timeout:7000})
    .then(async response => {
      assert.ok(response.ok(), `${response.status()} ${await response.text()}`);
      return response.json();
    });
}

async function shot(page, name, element) {
  if (screenshots.has(name)) return;
  screenshots.add(name);
  await element?.scrollIntoViewIfNeeded();
  await page.screenshot({path:path.join(shots, name + '.png'), animations:'disabled'});
}

async function explain(page, target, name) {
  const wait = () => watch(page, (url, method) => url.pathname === '/api/v3/explain' && method === 'POST');
  const [first] = await Promise.all([wait(), target.click({timeout:7000})]);
  assert.equal(first.breakdown.dimension, 'offer');
  const panel = page.getByRole('dialog', {name:'Почему так'});
  const offer = first.breakdown.items.find(row => Number(row.value) > 0);
  assert.ok(offer);
  const [child] = await Promise.all([wait(), panel.getByRole('button').filter({hasText:offer.label}).first().click()]);
  assert.equal(child.breakdown.dimension, 'day');
  assert.ok(child.rows.total);
  await panel.getByRole('heading', {name:'Как посчитано'}).waitFor();
  if (name) await shot(page, name);
  const day = child.breakdown.items[0];
  const [leaf] = await Promise.all([wait(), panel.getByRole('button').filter({hasText:day.label}).first().click()]);
  assert.equal(leaf.rows.items[0].source, 'marketplace_stock_days');
  await page.keyboard.press('Escape');
  await panel.waitFor({state:'hidden'});
}

function column(panel, caption, label, width) {
  return width === 1440 ? panel.getByRole('table', {name:caption}).getByRole('columnheader', {name:label})
    : panel.getByRole('list', {name:caption}).locator('dt').filter({hasText:label}).first();
}

const funnel = 'Воронка по неделям';
const emptyProvider = /по этой площадке нет данных. Выберите другую площадку/;

async function onState({page, role, theme, width, route}) {
  if (!wired.has(page)) {
    page.setDefaultTimeout(8000);
    wired.add(page);
    for (const pattern of selectors) await page.route(pattern, async r => {
      if (r.request().method() !== 'POST') return r.fallback();
      const response = await r.fetch({maxRedirects:0, headers:{...r.request().headers(), origin:base}});
      await r.fulfill({response});
    });
  }
  const key = [role,theme,width,route].join('|');
  if (exercised.has(key)) return;
  exercised.add(key);
  const evidence = `${role}-${theme}-${width}`;
  try {
    if (route === pulse) {
      const panel = page.locator('.ms1-pulse');
      await panel.getByRole('heading', {name:funnel, exact:true}).waitFor();
      await column(panel, funnel, 'Переходы', width).waitFor();
      const initial = await page.request.get(base + '/api/v3/products/sku/pulse');
      assert.ok(initial.ok());
      const data = await initial.json();
      assert.equal(data.finance_visible, role === 'head');
      const provider = panel.getByRole('combobox', {name:'Площадка'});
      assert.equal((await provider.innerText()).trim(), 'WB');
      assert.equal(await panel.locator('.ms1-pulse-kpis .kpi').count(), role === 'head' ? 7 : 5);
      assert.equal(await column(panel, 'По дням', 'Сумма заказов', width).count(), role === 'head' ? 1 : 0);
      const charts = panel.locator('.ms1-pulse-charts');
      const chartCards = charts.locator(':scope > .card');
      assert.equal(await chartCards.count(), role === 'head' ? 4 : 2);
      await panel.getByRole('img', {name:/^Заказы и продажи, шт\./}).waitFor();
      const tops = await chartCards.evaluateAll(cards => cards.slice(0, 2).map(card => Math.round(card.getBoundingClientRect().top)));
      assert.equal(tops[0] === tops[1], width === 1440);
      const filters = panel.locator('.ms1-pulse-filters');
      if (width === 390) await filters.evaluate(node => node.scrollIntoView({block:'start'}));
      await shot(page, `${evidence}-pulse`, filters);
      if (role === 'head' && theme === 'light') {
        await charts.evaluate(node => node.scrollIntoView({block:'start'}));
        await shot(page, `${evidence}-pulse-charts`);
        if (width === 1440) await shot(page, `${evidence}-pulse-funnel`, panel.getByRole('heading', {name:funnel, exact:true}));
      }
      await provider.click();
      await page.getByRole('option', {name:'Ozon', exact:true}).click();
      await panel.getByText(emptyProvider).waitFor();
      assert.equal(await chartCards.count(), 0);
      await provider.click();
      await page.getByRole('option', {name:'WB', exact:true}).click();
      const changing = watch(page, url => url.pathname.endsWith('/pulse') && url.searchParams.get('days') === '14');
      await panel.getByRole('button', {name:'14 дней', exact:true}).click();
      const changed = await changing;
      assert.equal(changed.daily.filter(row => row.provider === 'wb').length, 14);
      assert.equal(changed.kpis.wb.orders.previous, '16');
      await panel.locator('.kpi .delta').first().waitFor();
      if (role === 'head' && theme === 'light' && width === 1440) {
        const [download] = await Promise.all([page.waitForEvent('download'), panel.getByRole('button', {name:/XLSX/i}).click()]);
        assert.match(download.suggestedFilename(), /\.xlsx$/i);
        await download.delete();
        const quarter = watch(page, url => url.pathname.endsWith('/pulse') && url.searchParams.get('days') === '90');
        await panel.getByRole('button', {name:'90 дней', exact:true}).click();
        assert.equal((await quarter).kpis.wb.orders.trend.length, 90);
      }
    } else if (route === '/products/empty?tab=pulse' || route === '/products/one-week?tab=pulse') {
      const oneWeek = route.includes('one-week');
      const target = oneWeek ? page.getByRole('heading', {name:funnel, exact:true}) : page.getByText(emptyProvider);
      await target.waitFor();
      const data = await page.request.get(base + '/api/v3' + route.replace('?tab=pulse', '/pulse'));
      assert.ok(data.ok());
      assert.equal((await data.json()).weeks.length, oneWeek ? 1 : 0);
      if (theme === 'light' && width === 1440) await shot(page, oneWeek ? 'head-pulse-one-week' : 'head-pulse-empty', target);
    } else if (route === '/products') {
      const column = role === 'head' ? /Упущенная выручка/i : /Упущено, шт/i;
      const heading = width === 1440 ? page.getByRole('columnheader', {name:column})
        : page.locator('.data-cards dt').filter({hasText:column}).first();
      await heading.waitFor({timeout:7000});
      if (role === 'head' && theme === 'light' && width === 1440) {
        await heading.getByRole('button', {name:'Упущенная выручка'}).click();
        const filter = page.getByRole('button', {name:/Ещё фильтры/i}).first();
        await filter.click();
        await page.getByRole('button', {name:'Фильтры', exact:true}).click();
        await page.getByRole('combobox', {name:'Упущенная выручка'}).click();
        await page.getByRole('option', {name:'Есть упущенные продажи'}).click();
        const dialogs = page.getByRole('dialog', {name:'Фильтры', exact:true});
        await dialogs.filter({has: page.locator('.p4-filter-popover')}).getByRole('button', {name:'Готово', exact:true}).click();
        await dialogs.getByRole('button', {name:'Готово', exact:true}).click();
        const link = page.getByRole('button', {name:'Почему так · Упущенная выручка'}).first();
        await explain(page, link, 'head-products-explain');
      }
      if (role === 'head' && theme === 'dark') await shot(page, `${evidence}-registry`, heading);
    } else if (route === product) {
      const label = page.locator('.kpi-label').filter({hasText:role === 'head' ? /^Упущенная выручка$/ : /^Упущено, шт\.$/});
      await label.waitFor({timeout:7000});
      const header = page.locator('.product-page-heading');
      const title = header.locator('h1 [title]');
      const fullTitle = await title.getAttribute('title');
      assert.ok(fullTitle.length > 60);
      assert.equal(await header.getByText('sku', {exact:true}).count(), 1);
      if (width === 390) {
        assert.equal(await title.evaluate(node => getComputedStyle(node).webkitLineClamp), '3');
        await title.click();
        const full = page.getByRole('dialog', {name:fullTitle});
        await full.waitFor();
        await page.keyboard.press('Escape');
        await full.waitFor({state:'hidden'});
        await title.evaluate(node => node.blur());
      }
      if (role === 'head' && theme === 'light') await shot(page, `${evidence}-overview`, title);
    } else if (route === '/') {
      const label = page.getByRole('button', {name:'Почему так · Упущено за 28 дней'}).first();
      if (role === 'head') {
        await label.waitFor({timeout:12000});
        if (theme === 'light') await shot(page, `${evidence}-home`, label);
      } else {
        await page.getByRole('heading', {name:'Мой день', exact:true, level:1}).waitFor({timeout:12000});
        assert.equal(await label.count(), 0);
      }
    } else if (route === replenishment) {
      const label = page.locator('.kpi-label').filter({hasText:role === 'head' ? /Упущено за 28\s+дней/ : /Упущено, шт/}).first();
      await label.waitFor({timeout:12000});
      if (width === 1440) {
        await page.getByPlaceholder('Название или код').waitFor();
        const rowTops = await page.locator('.kpi-grid[data-count="4"] > .kpi')
          .evaluateAll(cards => cards.map(card => Math.round(card.getBoundingClientRect().top)));
        assert.equal(rowTops.length, 4);
        assert.equal(new Set(rowTops).size, 1);
        assert.equal(await page.getByText('Выберите не больше 50 позиций', {exact:true}).count(), 1);
      }
      if (theme === 'dark') await shot(page, `${evidence}-replenishment`, label);
    } else if (route === calculator || route === idea) {
      const card = page.locator('.ms1-calculator');
      await card.getByRole('button', {name:'Рассчитать', exact:true}).click({timeout:12000});
      const form = card.locator('form');
      if (route === calculator) {
        await form.getByLabel('Похожая категория').fill('Еда');
        await form.getByRole('button', {name:'Подставить из фактов'}).click();
      }
      await form.getByText(/Финансовые факты/).first().waitFor();
      await form.getByText(/нормы ФФ/).waitFor();
      await form.getByLabel('Цена до скидки, ₽').fill('700,01');
      await form.getByLabel('Себестоимость, ₽').fill('220,50');
      if (route === calculator) await form.getByLabel('Целевая маржа, %').fill('20');
      const [calc] = await Promise.all([
        watch(page, (url, method, request) => url.pathname.endsWith('/unit-calculator') && method === 'POST'
          && request.postDataJSON().discount === '15'),
        form.getByLabel('Скидка или СПП, %').fill('15'),
      ]);
      assert.ok(Number(calc.profit) > 0);
      const summary = card.getByText('Скидка до целевой маржи', {exact:true});
      await summary.waitFor();
      await card.getByText(route === calculator ? /^Цель 20,00\s*%$/ : /^Цель 15,00\s*%$/).waitFor();
      const waterfall = card.locator('[data-chart-id="new-products.unit-calculator"] .chart');
      const profit = Number(calc.profit).toLocaleString('ru-RU', {
        minimumFractionDigits:2, maximumFractionDigits:2,
      });
      await waterfall.locator('svg text').filter({hasText:profit}).first().waitFor();
      assert.equal(await form.getByRole('button', {name:'Рассчитать', exact:true}).count(), 0);
      const leftEdges = await form.locator('fieldset').evaluateAll(groups =>
        groups.map(group => Math.round(group.getBoundingClientRect().left)));
      if (width === 390 || route === calculator) assert.equal(new Set(leftEdges).size, width === 390 ? 1 : 3);
      if (route === idea && width === 390) {
        const tileEdges = await card.locator('.ms1-calculator-kpis > .kpi')
          .evaluateAll(tiles => tiles.map(tile => Math.round(tile.getBoundingClientRect().left)));
        assert.equal(new Set(tileEdges).size, 1);
      }
      if (route === idea && width === 1440 && theme === 'light') {
        await Promise.all([
          watch(page, (url, method) => url.pathname.endsWith('/unit-calculations') && method === 'POST'),
          card.getByRole('button', {name:'Сохранить в идею'}).click(),
        ]);
        await card.getByRole('button', {name:'Загрузить расчёт'}).first().waitFor();
      }
      if (route === calculator || theme === 'light') {
        const history = card.getByRole('button', {name:'Загрузить расчёт'}).first();
        if (route === calculator && width === 1440)
          await card.evaluate(node => node.scrollIntoView({block:'start'}));
        await shot(page, `${evidence}-${route === idea ? 'idea-history' : 'calculator'}`,
          route === idea && await history.count() ? history : card.locator('.ms1-calculator-kpis .kpi').first());
        if (route === calculator && theme === 'light' && width === 390) {
          await form.evaluate(node => node.scrollIntoView({block:'start'}));
          await shot(page, `${evidence}-calculator-form`);
        }
        if (route === calculator && theme === 'light') await shot(page, `${evidence}-calculator-waterfall`, waterfall);
      }
    } else if (route === settings) {
      const label = page.getByText('Упущенная выручка за окно, ₽', {exact:true});
      await label.waitFor({timeout:7000});
      if (theme === 'dark') await shot(page, `${evidence}-thresholds`, label);
    }
  } catch (error) {
    failures.push({role,theme,width,route,error:String(error)});
    console.error(role, theme, width, route, String(error).split('\n')[0]);
    await shot(page, `failure--${evidence}-${route.replace(/[^a-z0-9]/gi,'-')}`).catch(() => {});
  }
}

require('./sweep.cjs').main({onState, routesForRole: role => cases[role]}).then(() => {
  const expected = Object.values(cases).reduce((count, routes) => count + routes.length * 4, 0);
  const passed = exercised.size - failures.length;
  const defects = JSON.parse(fs.readFileSync(path.join(work, 'sweep', 'defects.json'), 'utf8'));
  fs.writeFileSync(path.join(work, 'ms1-browser-flows.json'), JSON.stringify({exercised:exercised.size, expected, passed, failures}, null, 2));
  console.log(`Passed ${passed}/${expected} scenarios, ${defects.length} visual or console defects`);
  if (passed !== expected || defects.length) {
    console.error(JSON.stringify(failures, null, 2));
    process.exitCode = 1;
  }
}).catch(error => {console.error(error); process.exitCode = 1;});
