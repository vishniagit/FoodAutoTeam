// Run the VR1 matrix or capture the VR2 acceptance cases using the read-only sweep.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { main } = require('./sweep.cjs');

const base = process.env.BASE;
if (!base || !['127.0.0.1', 'localhost', '[::1]'].includes(new URL(base).hostname))
  throw new Error('VR2 requires a loopback preview origin');
const output = process.env.VR2_SHOTS;
const selectedCases = process.env.VR2_CASES?.split(',').map(Number);
const completedRoutes = process.env.VR2_COMPLETED_ROUTES
  ? JSON.parse(fs.readFileSync(process.env.VR2_COMPLETED_ROUTES, 'utf8'))
  : {};
const productName = 'Мармелад фруктовый ассорти с натуральным соком — подарочный семейный набор без добавления красителей';
const taskTitle = 'Проверить согласованные характеристики, маркировку и оформление карточки товара для всех площадок перед публикацией';
const stockKey = '1201010228';
const results = [];
const attempted = new Set();
const cases = [
  [1, 'head', 1440, 'light', /^\/home$/],
  [2, 'head', 1440, 'light', /^\/home$/],
  [3, 'head', 390, 'light', /tab=replenishment$/],
  [4, 'head', 1024, 'light', /^\/factory\?tab=queue$/],
  [5, 'head', 1440, 'light', /^\/sales\?tab=marketplaces$/],
  [6, 'head', 1440, 'light', /priceTab=floors$/],
  [7, 'head', 1024, 'light', /^\/reports\?tab=builder$/],
  [8, 'head', 390, 'light', /expenseTab=import/],
  [9, 'head', 390, 'light', /marketing=campaigns&provider=wb/],
  [10, 'head', 1920, 'light', /^\/new-products\?tab=research$/],
  [11, 'head', 1440, 'light', /^\/team\?tab=people$/],
  [12, 'head', 1440, 'light', /priceTab=economics$/],
  [13, 'manager', 1440, 'light', /^\/home$/],
  [14, 'head', 1440, 'light', /^\/supply\?tab=stock$/],
  [15, 'head', 1024, 'light', /^\/products\/[^?]+\?tab=overview$/],
  [16, 'head', 390, 'light', /^\/tasks\/[^?]+$/],
  [17, 'head', 1024, 'light', /priceTab=economics$/],
  [18, 'designer', 1440, 'light', /^\/factory\?tab=queue&action=/],
  [19, 'head', 1440, 'light', /^\/sales\?tab=overview$/],
  [20, 'head', 1440, 'dark', /^\/sales\?tab=abc$/],
  [21, 'head', 390, 'light', /^\/factory\?tab=queue&action=/],
  [22, 'head', 1440, 'light', /^\/sales\?tab=overview$/],
  [23, 'head', 1024, 'light', /^\/help\?section=tables$/],
  [24, 'manager', 390, 'light', /^\/feedback\?tab=feed$/],
].filter(([id]) => !selectedCases || selectedCases.includes(id));

function patchResponse(page, pattern, transform) {
  return page.route(pattern, async route => {
    const request = route.request();
    if (new URL(request.url()).origin !== base || request.method() !== 'GET') return route.fallback();
    try {
      const response = await route.fetch({maxRedirects: 0});
      if (!response.ok()) return await route.fulfill({ response });
      await route.fulfill({ response, json: transform(await response.json()) });
    } catch {
      await route.abort().catch(() => {});
    }
  });
}

async function preparePage({ page, role }) {
  await patchResponse(page, /\/api\/v3\/products\/[^/?]+(?:\?|$)/, data =>
    data.product ? { ...data, product: { ...data.product, name: productName } } : data);
  await patchResponse(page, /\/api\/v3\/tasks(?:\/[^/?]+)?(?:\?|$)/, data => {
    const task = value => !value.title ? value : ({
      ...value, title: taskTitle,
      ...(value.product || output && value.id ? {
        product: { id: 'vr2-preview-product', code: stockKey, ...value.product, name: productName },
      } : {}),
    });
    return Array.isArray(data.items) ? { ...data, items: data.items.map(task) }
      : data.task ? { ...data, task: task(data.task) } : task(data);
  });
  if (output) await patchResponse(page, /\/api\/v3\/supply\/replenishment(?:\?|$)/, response => {
    if (!response.data || response.data.lost_revenue) return response;
    const missing = { value: null, complete: false, reason: 'Меньше 7 дней с подтверждёнными остатками и продажами. Данных для оценки упущенной выручки пока недостаточно.' };
    return { ...response, data: { ...response.data, lost_revenue: {
      period: { since: '2026-10-27', until: '2026-11-23' },
      total: { amount: missing, units: missing, excluded_offers: 0 },
    } } };
  });
  // The stand API stays on VR1. Supply the new read fields at the browser
  // boundary for visual checks. The actual API contract is covered by pytest.
  if (output) await patchResponse(page, /\/api\/v3\/actions\/[^/?]+(?:\?|$)/, data => ({
    ...data, can_cancel: data.can_cancel ?? (role === 'head' && data.status === 'draft'),
  }));
  await patchResponse(page, /\/api\/v3\/price-economics\/rates(?:\?|$)/, data => {
    const origin = data.items?.find(row => row.source?.since && row.source?.until)?.source;
    return data.fact_period || !origin ? data : { ...data, fact_period: [origin.since, origin.until] };
  });
  await page.route('**/api/v3/explain', async route => {
    const request = route.request();
    if (new URL(request.url()).origin !== base || request.method() !== 'POST') return route.fallback();
    const body = request.postDataJSON();
    if (body.source !== 'supply' || !body.filters ||
        !['row_provider', 'offers', 'snapshot_on', 'displayed'].some(key => key in body.filters)) return route.fallback();
    const { row_provider, offers, snapshot_on, displayed, ...filters } = body.filters;
    if (['wb', 'ozon', 'ym'].includes(row_provider)) filters.provider = row_provider;
    try {
      await route.fulfill({ response: await route.fetch({
        maxRedirects: 0, headers: { ...request.headers(), origin: process.env.AUTH_ORIGIN || base },
        postData: { ...body, filters },
      }) });
    } catch {
      await route.abort().catch(() => {});
    }
  });
}

const visible = (page, selector) => page.locator(selector).filter({visible: true}).first();
const text = (page, value) => page.getByText(value, {exact: true}).filter({visible: true}).first();
const button = (page, name) => page.getByRole('button', { name, exact: true }).filter({visible: true}).first();
const tab = (page, name) => page.getByRole('tab', { name, exact: true }).filter({visible: true}).first();
const timeout = 5500;

async function show(page, id) {
  const open = async target => { await target.click({timeout}); return target; };
  const wait = async target => { await target.waitFor({state: 'visible', timeout}); return target; };
  const dialog = name => page.getByRole('dialog', {name}).filter({visible:true}).last();
  switch (id) {
    case 1: return wait(visible(page, '.ai-anomalies [data-attention]'));
    case 2:
      await open(button(page, 'Настроить экран'));
      await open(visible(page, '.p23-width-control [role="combobox"]'));
      return wait(page.getByRole('listbox'));
    case 3: {
      const label = await wait(text(page, 'Упущено за 28 дней'));
      const reason = await wait(label.locator('xpath=..').locator('.kpi-service'));
      assert(await reason.evaluate(node => node.scrollHeight <= node.clientHeight + 1));
      return reason;
    }
    case 4: return wait(visible(page, '.factory-queue .filter-bar-fields'));
    case 5: {
      const reason = await wait(text(page, 'Кабинеты площадок не привязаны к вашей организации'));
      assert.equal(await button(page, 'Повторить').count(), 0);
      await page.goto(base + '/settings?tab=synchronizations');
      const streams = visible(page, '.p18-stream-accounts');
      await wait(text(streams, 'Кабинеты площадок не привязаны к вашей организации'));
      assert.equal(await streams.getByRole('button', {name: /^(Повторить|Обновить)$/}).count(), 0);
      await page.goBack();
      await wait(reason);
      return reason;
    }
    case 6: {
      const pattern = '**/api/v3/sales/prices?**';
      const prepare = route => route.fulfill({ status: 503, headers: {'Retry-After': '8'}, json: { detail: 'Данные готовятся' } });
      await page.route(pattern, prepare);
      try {
        await page.reload({waitUntil:'domcontentloaded'});
        const state = await wait(text(page, 'Готовим данные…'));
        await state.scrollIntoViewIfNeeded({timeout});
        await page.screenshot({path: path.join(output, 'VR1-006-after.png'), mask: [page.locator('[data-sensitive]')]});
        return null;
      } finally {
        await page.unroute(pattern, prepare);
      }
    }
    case 7: return wait(visible(page, '.r3-dimension-options'));
    case 8: {
      const active = await wait(visible(page, '.p6-finance [data-tab="imports"][aria-selected="true"], .p6-finance [data-tab="sources"][aria-selected="true"]'));
      assert(await active.evaluate(node => {
        const clip = node.parentElement.getBoundingClientRect(), box = node.getBoundingClientRect();
        return box.left >= clip.left - 1 && box.right <= clip.right + 1;
      }));
      return visible(page, '.p6-finance .content-tab-list').last();
    }
    case 9: {
      const campaign = await open(visible(page, '.ms3-screen .ms3-text-button'));
      const heading = await wait(visible(page, '.ms3-detail h3'));
      assert.equal(await campaign.getAttribute('aria-current'), 'true');
      assert(await heading.evaluate(node => node === document.activeElement));
      return heading;
    }
    case 10: return wait(visible(page, '.np-root .content-tab-list'));
    case 11: {
      const people = page.locator('.p13b-person-name:visible');
      await people.first().waitFor({timeout});
      for (const person of await people.all()) {
        await open(person);
        const task = visible(page, '.p13b-task');
        if (await task.waitFor({timeout:1400}).then(() => true, () => false)) return task;
        await page.keyboard.press('Escape');
      }
      throw new Error('Нет сотрудника с открытой задачей');
    }
    case 12: return wait(page.getByText(/^Ставки рассчитаны за/).first());
    case 13: {
      const link = await wait(button(page, 'Открыть остатки SKU'));
      await open(link);
      await page.waitForURL(/\/supply\?tab=stock&selected=/, {timeout});
      await page.goBack();
      return wait(button(page, 'Открыть остатки SKU'));
    }
    case 14: {
      const row = page.getByRole('row').filter({hasText: stockKey}).filter({hasText: 'Ozon'}).first();
      const cell = row.getByRole('button', {name: /Почему так/}).first();
      const before = await cell.innerText({timeout});
      await open(cell);
      const panel = await wait(dialog('Почему так'));
      const total = await wait(panel.locator('.explain-amount'));
      assert.equal(Number((await total.innerText()).split(/\s/)[0]), Number(before.trim()));
      return total;
    }
    case 15: {
      const heading = await wait(visible(page, '.product-page-heading .page-header'));
      assert((await heading.locator('h1').textContent()).includes(productName));
      const b = await heading.locator('button').first().boundingBox();
      const h = await heading.locator('h1').boundingBox();
      assert(h.y + h.height <= b.y || h.x + h.width <= b.x);
      return heading;
    }
    case 16: {
      await wait(page.getByRole('heading', {name: taskTitle, exact: true}).first());
      const related = await wait(page.getByRole('button', {name: new RegExp(productName, 'i')}).first());
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
      return related;
    }
    case 17: return wait(visible(page, '.economics-rate-values'));
    case 18: {
      const detail = await wait(dialog('Изменения карточки'));
      assert.equal(await button(page, 'Отменить черновик').count(), 0);
      return detail;
    }
    case 19: {
      await open(visible(page, '.p5-sales .kpi button.explain-value'));
      await wait(dialog('Почему так'));
      await open(tab(page, 'ABC/XYZ'));
      await page.waitForURL(/tab=abc/, {timeout});
      await dialog('Почему так').waitFor({state:'hidden', timeout});
      await page.reload();
      await wait(page.getByRole('tab', {name:'ABC/XYZ', selected:true}));
      await page.goBack();
      await page.waitForURL(/tab=overview/, {timeout});
      await page.goForward();
      await page.waitForURL(/tab=abc/, {timeout});
      assert.equal(await dialog('Почему так').count(), 0);
      return wait(page.getByRole('tab', {name:'ABC/XYZ', selected:true}));
    }
    case 20: return wait(visible(page, '.analysis-matrix'));
    case 21: return wait(visible(page, '.dialog-actions').filter({hasText:'Отменить черновик'}));
    case 22: {
      const trigger = await open(visible(page, '.chart-menu-trigger'));
      const menu = await wait(visible(page, '.chart-menu'));
      assert(await menu.evaluate(node => !node.closest('figure,.card')));
      await page.keyboard.press('Escape');
      await menu.waitFor({state:'hidden', timeout});
      assert(await trigger.evaluate(node => node === document.activeElement));
      await open(trigger);
      await wait(menu);
      const target = await trigger.evaluate(button => {
        const top = button.getBoundingClientRect().top + scrollY;
        return top > innerHeight ? 0 : document.documentElement.scrollHeight - innerHeight;
      });
      await page.evaluate(top => scrollTo({top, behavior: 'instant'}), target);
      await menu.waitFor({state:'hidden', timeout});
      assert(Math.abs(await page.evaluate(() => scrollY) - target) <= 2);
      await open(trigger);
      await wait(menu);
      await visible(page, 'main .page-header h1').click({timeout});
      await menu.waitFor({state:'hidden', timeout});
      await open(trigger);
      return wait(menu);
    }
    case 23: return wait(visible(page, '.p23-help-article[open]'));
    case 24: {
      const review = visible(page, '.p11-feedback .p11-product');
      await open(review);
      const excerpt = await wait(visible(page, '.text-excerpt'));
      const expand = button(page, 'Показать текст полностью');
      await open(expand);
      assert.equal(await excerpt.getAttribute('data-expanded'), 'true');
      return excerpt;
    }
  }
}

async function onState({page, role, theme, width, route, tab: currentTab}) {
  if (currentTab) return;
  for (const [id, who, px, color, pattern] of cases) {
    if (attempted.has(id) || role !== who || width !== px || theme !== color || !pattern.test(route)) continue;
    attempted.add(id);
    const file = `VR1-${String(id).padStart(3, '0')}-after.png`;
    try {
      await page.goto(base + route, {waitUntil:'domcontentloaded'});
      const target = await show(page, id);
      if (target) {
        await target.scrollIntoViewIfNeeded({timeout});
        await page.screenshot({path:path.join(output, file), mask:[page.locator('[data-sensitive]')]});
      }
      await page.keyboard.press('Escape').catch(() => {});
      results.push({id, role, width, theme, file, outcome:'verified'});
    } catch (error) {
      results.push({id, role, width, theme, outcome:'unverified', detail:String(error.message).split('\n')[0]});
    }
    fs.writeFileSync(path.join(process.env.OUT, 'acceptance.json'), JSON.stringify(results, null, 2));
  }
}

function routesForRole(role, routes, theme) {
  const extras = ['/help?section=tables'];
  return output ? [...routes, ...extras].filter(route => cases.some(([, who,,, pattern]) => role === who && pattern.test(route)))
    : [...new Set([...routes, ...extras])].filter(route => !completedRoutes[`${role}/${theme}`]?.includes(route));
}

if (output) fs.mkdirSync(output, { recursive: true });
main({ preparePage, routesForRole, ...(output ? { onState } : {}) }).catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
