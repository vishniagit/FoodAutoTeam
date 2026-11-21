// Additional read-only states for the release 34–36 screens. Run with the same
// stand credentials and browser environment as sweep.sh, outside the full sweep.
const fs = require('node:fs');
const path = require('node:path');
const {visualReadability} = require('./v20.cjs');

const output = process.env.OUT;
if (!output || !process.env.BASE || !process.env.AUTH_ORIGIN) throw new Error('Set OUT, BASE and AUTH_ORIGIN');
fs.mkdirSync(path.join(output, 'states'), {recursive:true});
process.env.ROUTE_PATTERN ??= '^/home$|^/feedback\\?tab=insights$|^/finance\\?tab=pnl$|^/products\\?tab=matching$|^/supply\\?tab=(stock|shipments)$|tab=(pulse|research|seo|rules)(?:&|$)|priceTab=(floors|promos)|marketing=campaigns&provider=wb|tab=queue&action=';
process.env.MAX_TABS = '0';
process.env.OPEN_LIMIT = '0';
const {main} = require('./sweep.cjs');

const rows = [];
const visible = (page, selector) => page.locator(`${selector}:visible`).first();
const button = (scope, name) => scope.getByRole('button', {name, exact:true}).filter({visible:true}).first();
const waitVisible = async (locator, timeout = 2500) => locator.waitFor({timeout, state:'visible'}).then(() => true, () => false);
const timeout = 4500;

async function onState({page, role, theme, width, route}) {
  const params = new URL(route, process.env.BASE).searchParams;
  const tab = params.get('tab');
  const prefix = [role, theme, width].join('-');
  const report = (state, outcome, extra) => rows.push({role, theme, width, route, state, outcome, ...extra});
  const shot = async (state, target, overlay = false) => {
    await target.scrollIntoViewIfNeeded({timeout});
    if (overlay) await target.evaluate(el => el.setAttribute('data-v20-open', ''));
    try {
      const defects = await page.evaluate(visualReadability, {overlayOnly:overlay});
      const scrollable = overlay && await target.evaluate(el => [el, ...el.querySelectorAll('*')].some(node => {
        if (!['auto', 'scroll'].includes(getComputedStyle(node).overflowY) || node.scrollHeight <= node.clientHeight) return false;
        const top = node.scrollTop;
        node.scrollTop = top ? 0 : node.scrollHeight;
        const moved = node.scrollTop !== top;
        node.scrollTop = top;
        return moved;
      }));
      const file = `states/${prefix}-${state}.png`;
      await page.screenshot({path:path.join(output, file), mask:[page.locator('[data-sensitive]')], timeout});
      report(state, 'rendered', {file, defects, scrollable});
    } finally {
      if (overlay) await target.evaluate(el => el.removeAttribute('data-v20-open')).catch(() => {});
    }
  };
  const dialog = name => page.getByRole('dialog', {name}).filter({visible:true}).last();
  const closeDialog = async target => {
    await page.keyboard.press('Escape');
    await target.waitFor({state:'hidden', timeout});
  };
  const why = async (state, scope) => {
    const opener = visible(scope, 'button.explain-value');
    if (!await waitVisible(opener)) return report(state, 'no metric to explain');
    await opener.click({timeout});
    const panel = dialog('Почему так');
    await panel.locator('.skeleton').first().waitFor({state:'hidden', timeout}).catch(() => {});
    await shot(state, panel, true);
    await closeDialog(panel);
  };
  try {
    if (route === '/home') {
      const tasks = visible(page, '.p3-day .card.p3-tasks .p31-task');
      if (await tasks.count()) await shot('home-tasks', tasks);
      await why('home-explain', page);
    } else if (route === '/tasks?tab=kanban') {
      const heading = visible(page, '.p31-board-heading');
      if (!await waitVisible(heading)) return report('board', 'no columns');
      await shot('board', heading);
    } else if (route.startsWith('/tasks?') && params.has('task')) {
      const panel = visible(page, '.task-inspector[role="dialog"]');
      if (!await waitVisible(panel)) return report('task-inspector', 'no inspector');
      await shot('task-inspector', panel, true);
      const details = panel.getByRole('tab', {selected:true});
      const detailsName = await details.innerText({timeout});
      await panel.getByRole('tab', {name:'Обсуждение', exact:true}).click({timeout});
      await panel.getByRole('heading', {name:'Комментарии', exact:true}).waitFor({state:'visible', timeout});
      await shot('task-inspector-discussion', panel, true);
      await panel.getByRole('tab', {name:detailsName.trim(), exact:true}).click({timeout});
    } else if (route.startsWith('/tasks/') && width === 390) {
      const approval = visible(page, '.p3-task-detail .t1-approval');
      if (await waitVisible(approval)) await shot('task-approval', approval);
      const comment = visible(page, '.p3-task-detail textarea.input');
      if (await waitVisible(comment)) {
        await comment.focus({timeout});
        await shot('task-comment', comment);
      }
    } else if (route === '/team?tab=workload') {
      const assignee = visible(page, '.p13b-task .select-field');
      if (!await waitVisible(assignee)) return report('team-assignee', 'no assignment field');
      await shot('team-assignee', assignee);
    } else if (route === '/finance?tab=pnl') {
      const table = visible(page, '[data-table-id="finance.pnl.1"]');
      if (!await waitVisible(table)) return report('pnl-table', 'no table');
      await shot('pnl-table', table);
    } else if (route === '/products?tab=matching' && width === 390) {
      const products = page.locator('button.p4-match-name:visible');
      if (!await waitVisible(products.first())) return report('object-menu', 'no product');
      const longest = await products.evaluateAll(items => items.reduce((index, item, i) =>
        item.textContent.length > items[index].textContent.length ? i : index, 0));
      const product = products.nth(longest);
      const address = page.url();
      await product.click({timeout});
      await page.waitForURL(/\/products\/[^/?]+/, {timeout});
      const more = page.locator('.object-tabs button').filter({hasText:/^Ещё \d+$/}).first();
      if (await waitVisible(more)) {
        await more.click({timeout});
        await shot('object-menu', visible(page, '.object-tab-menu'), true);
        await page.keyboard.press('Escape');
      } else {
        report('object-menu', 'no hidden object tab');
      }
      await page.evaluate(value => history.pushState(null, '', value), address);
      await waitVisible(product);
    } else if (route === '/feedback?tab=insights') {
      const series = visible(page, '[data-chart-id="feedback.ratings"] .chart-legend button');
      if (!await waitVisible(series)) return report('chart-legend', 'no chart series');
      await series.click({timeout});
      if (await series.getAttribute('aria-pressed') !== 'false') throw new Error('Chart series is still shown');
      await shot('chart-legend', series);
      await series.click({timeout});
    } else if (route === '/supply?tab=stock') {
      const navigation = page.getByRole('button', {name:/^Ещё: Закупки$/}).filter({visible:true}).first();
      if (width >= 1280 && await navigation.count()) {
        await navigation.click({timeout});
        const menu = page.getByRole('menu').filter({visible:true}).first();
        if (await waitVisible(menu.getByRole('menuitem').first())) {
          await shot('supply-menu', menu, true);
          await page.evaluate(() => scrollTo({top:600, behavior:'instant'}));
          await menu.waitFor({state:'hidden', timeout});
        } else {
          if (await menu.count()) await shot('supply-menu-empty', menu, true);
          await page.keyboard.press('Escape');
        }
      } else if (width >= 1280) {
        const tabs = visible(page, '.section-tabs');
        if (await tabs.count()) await shot('supply-menu-scope', tabs);
      }
      const chart = visible(page, '.chart[tabindex="0"]');
      if (!await waitVisible(chart)) return report('stock-tooltip', 'no chart');
      await chart.scrollIntoViewIfNeeded({timeout});
      await chart.press('ArrowRight', {timeout});
      await shot('stock-tooltip', visible(page, '.chart-tooltip'), true);
      await page.keyboard.press('Escape');
    } else if (route === '/supply?tab=shipments') {
      const create = button(page, 'Новый план поставки');
      if (!await waitVisible(create)) return report('shipment-form', 'no permission to create');
      await create.click({timeout});
      const panel = dialog('Планы поставок');
      await shot('shipment-form', panel, true);
      await closeDialog(panel);
    } else if (route === '/sales?tab=prices') {
      const chartMenu = visible(page, 'main .chart-menu > summary');
      if (!await waitVisible(chartMenu)) return report('price-chart-menu', 'no chart');
      await chartMenu.click({timeout});
      const menu = visible(page, 'main .chart-menu[open] > div');
      await shot('price-chart-menu', menu, true);
      await closeDialog(menu);
    } else if (tab === 'data' && route.startsWith('/products/')) {
      const attributes = visible(page, '[data-table-id="catalog.product-attributes"] .data-card');
      if (width === 390 && await waitVisible(attributes)) await shot('product-attributes', attributes);
    } else if (tab === 'quality' && route.startsWith('/products/')) {
      const header = visible(page, '.product-page-heading .page-header');
      if (await waitVisible(header)) await shot('product-documents', header);
    } else if (route === '/tables/system%3Aproducts') {
      if (width !== 390) {
        const gallery = page.getByRole('tab', {name:'Галерея', exact:true}).filter({visible:true}).first();
        if (await waitVisible(gallery) && await gallery.getAttribute('aria-selected') !== 'true') await gallery.click({timeout});
      } else {
        const total = visible(page, '.p26-mobile-summary .explain-value');
        if (!await waitVisible(total)) return report('table-total', 'no total');
        await total.focus({timeout});
        await shot('table-total', total);
      }
    } else if (tab === 'pulse') {
      const pulse = visible(page, '.ms1-pulse');
      if (!await waitVisible(pulse)) return report('pulse', 'not available');
      await shot('pulse', pulse);
      for (const days of [14, 90]) {
        await button(pulse, `${days} дней`).click({timeout});
        await pulse.locator('.skeleton').first().waitFor({state:'hidden', timeout}).catch(() => {});
        await shot(`pulse-${days}`, pulse);
      }
      await button(pulse, '28 дней').click({timeout});
    } else if (tab === 'research') {
      const calculator = visible(page, '.ms1-calculator');
      if (!await waitVisible(calculator)) return report('calculator', 'not available');
      await button(calculator, 'Рассчитать').click({timeout});
      await calculator.getByLabel('Цена до скидки, ₽').fill('700,01', {timeout});
      await calculator.getByLabel('Себестоимость, ₽').fill('220,50', {timeout});
      await shot('calculator', calculator.locator('.ms1-calculator-kpis'), false);
      await button(calculator, 'Свернуть калькулятор').click({timeout});
    } else if (params.get('priceTab') === 'floors') {
      const floor = visible(page, '[data-table-id="sales.marketplace-price-floors"] button[aria-label^="Изменить"]');
      if (!await waitVisible(floor)) return report('floor-edit', 'no editable floor');
      await floor.click({timeout});
      const panel = page.getByRole('dialog').filter({visible:true}).last();
      await shot('floor-edit', panel, true);
      await closeDialog(panel);
    } else if (params.get('priceTab') === 'promos') {
      await why('promo-explain', visible(page, '.promo-items'));
    } else if (params.get('marketing') === 'campaigns') {
      const campaigns = page.locator('[data-table-id="ads-search.wb.campaigns"] .ms3-text-button:visible');
      if (!await waitVisible(campaigns.first())) return report('campaign', 'no campaign');
      const detail = visible(page, '.ms3-detail');
      const sku = visible(page, '[data-table-id="ads-search.wb.products"] .ms3-text-button');
      const sample = Math.min(await campaigns.count(), 4);
      for (let index = 0; index < sample; index++) {
        await campaigns.nth(index).click({timeout});
        if (await waitVisible(sku)) break;
      }
      await shot('campaign', detail.locator('h3'));
      if (!await sku.count()) return report('clusters', 'no SKU in sampled campaigns');
      await sku.click({timeout});
      const clusters = visible(page, '[data-table-id="ads-search.clusters"]');
      if (!await waitVisible(clusters)) return report('clusters', 'no clusters');
      await shot('clusters', clusters);
      await why('clusters-explain', clusters);
    } else if (tab === 'seo') {
      const clusters = visible(page, '[data-table-id="seo.clusters"]');
      if (!await waitVisible(clusters)) return report('seo', 'no clusters');
      await visible(clusters, 'button.ms3-phrase').click({timeout});
      await shot('seo', visible(page, '[data-block-id="seo-dynamics"]'));
      await why('seo-explain', clusters);
    } else if (tab === 'rules') {
      const rules = page.getByRole('button', {name:'Пробный прогон', exact:true, disabled:false}).filter({visible:true});
      if (!await rules.count()) return report('trial', 'no rule');
      await rules.first().click({timeout});
      const panel = dialog('Пробный прогон');
      await panel.locator('.skeleton').first().waitFor({state:'hidden', timeout}).catch(() => {});
      await shot('trial', panel, true);
      await closeDialog(panel);
    } else if (tab === 'task-rules') {
      const table = visible(page, '[data-table-id="autopilot.task-rules"]');
      if (!await waitVisible(table)) return report('task-rules', 'no table');
      await shot('task-rules', visible(table, '.table-scroll, .data-cards'));
    } else if (params.has('action')) {
      const panel = page.getByRole('dialog').filter({visible:true}).last();
      await shot('draft', panel, true);
    }
  } catch (error) {
    report(tab, 'error', {detail:String(error.message || error).split('\n')[0]});
    await page.keyboard.press('Escape').catch(() => {});
  } finally {
    fs.writeFileSync(path.join(output, 'states.json'), JSON.stringify(rows, null, 2));
  }
}

main({onState}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
