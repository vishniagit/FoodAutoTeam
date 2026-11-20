/** DD2b read-only sweep with an explanation opened in each workflow. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const work = process.env.DD2B_WORK;
const shots = process.env.DD2B_SHOTS;
const sales = '/sales?period=2026-09-01:2026-10-31&tab=';
const routes = {
  abc: { url: '/sales?period=2026-10&tab=abc', region: '[data-table-id="sales.abc"]', roles: ['head', 'manager'] },
  elasticity: { url: sales + 'elasticity', region: '[data-table-id="sales.elasticity"]', roles: ['head'] },
  buyouts: { url: sales + 'funnel', region: '[data-table-id="sales.buyouts"]', roles: ['head', 'manager'] },
  price: { url: sales + 'prices', region: '[data-table-id="sales.prices.2"]', roles: ['head'] },
  tasks: { url: '/tasks', region: '.p31-pagination', roles: ['head', 'manager', 'designer'] },
  team: { url: '/team?tab=people', region: '[data-block="summary"]', roles: ['head'] },
  factory: { url: '/factory?tab=queue', region: '.factory-queue-counts', roles: ['head', 'manager', 'designer'] },
  feedback: { url: '/feedback', region: '.p11-feed', roles: ['head', 'manager'] },
  autopilot: { url: '/autopilot?tab=journal', region: 'main', roles: ['head', 'manager'] },
  automation: { url: '/autopilot?tab=automations', region: 'main', roles: ['head'] },
  tables: { url: '/tables/dd2b-table', region: '.p26-mobile-summary', roles: ['head', 'manager', 'designer'] },
  sync: { url: '/settings?tab=synchronizations', region: '.p18-card', roles: ['head'] },
  roles: { url: '/settings?tab=roles', region: 'main', roles: ['head'] },
};
Object.assign(process.env, {
  BASE: `http://${process.env.DD2B_HOST || '127.0.0.1'}:13244`,
  HEAD_LOGIN: 'dd2b-head', MANAGER_LOGIN: 'dd2b-manager', DESIGNER_LOGIN: 'dd2b-designer',
  HEAD_PASSWORD: 'DD2b-local-fixture', MANAGER_PASSWORD: 'DD2b-local-fixture', DESIGNER_PASSWORD: 'DD2b-local-fixture',
  ROLES: 'head,manager,designer', WIDTHS: '1440,390', THEMES: 'light,dark',
  ROUTES: '/', MATRIX: '1', REDUCED_MOTION: 'reduce', MAX_TABS: '0',
  CHECKS: 'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,v20',
  HOVER_LIMIT: '10', FOCUS_LIMIT: '20',
  OUT: path.join(work, 'sweep'), EVIDENCE: 'none',
});
const failures = [];
const states = [];
const routing = new WeakSet();
fs.mkdirSync(shots, {recursive: true});

async function open(page, region, keyboard) {
  const trigger = page.locator(region).getByTitle('Почему так', {exact: true}).filter({visible: true}).first();
  await trigger.waitFor({state: 'visible', timeout: 7000});
  const pending = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v3/explain');
  if (keyboard) {
    await trigger.focus();
    await trigger.press('Enter');
  } else {
    await trigger.click();
  }
  const receipt = await pending;
  assert.equal(receipt.status(), 200, (await receipt.text()).slice(0, 240));
  const panel = page.getByRole('dialog', {name: 'Почему так'});
  await panel.getByRole('heading', {name: 'Как посчитано'}).waitFor({timeout: 6000});
  return panel;
}

async function onState({page, role, theme, width, route}) {
  const found = Object.entries(routes).find(([, value]) => value.url === route);
  if (!found) return;
  const [name, spec] = found;
  const key = [role, name, width, theme].join('-');
  if (states.includes(key)) return;
  states.push(key);
  if (!routing.has(page)) {
    routing.add(page);
    await page.route('**/api/v3/explain', async pending => {
      await pending.fulfill({response: await pending.fetch({
        maxRedirects: 0, headers: {...pending.request().headers(), origin: process.env.BASE},
      })});
    });
  }
  page.setDefaultTimeout(7500);
  try {
    if (name === 'sync' && !await page.locator(spec.region).count()) {
      await page.getByRole('tab', {name: 'Синхронизации', exact: true}).click();
    }
    const panel = await open(page, spec.region, name === 'tasks' && width === 390);
    await page.screenshot({path: path.join(shots, key + '.png'), animations: 'disabled'});
    if (['factory', 'tasks', 'tables', 'sync'].includes(name)) {
      const choice = panel.locator('button.explain-value').first();
      if (await choice.count()) {
        const pending = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v3/explain');
        await choice.click();
        assert.equal((await pending).status(), 200);
      }
    }
    await page.keyboard.press('Escape');
    if (name === 'tables') {
      for (const [view, title] of [['kanban', 'Канбан'], ['gallery', 'Галерея']]) {
        const tab = page.getByRole('tab', {name: title, exact: true}).filter({visible: true}).first();
        if (!await tab.count()) continue;
        await tab.click();
        await open(page, spec.region);
        await page.screenshot({path: path.join(shots, key + '-' + view + '.png'), animations: 'disabled'});
        await page.keyboard.press('Escape');
      }
    }
  } catch (error) {
    failures.push({key, error: String(error).split('\n')[0]});
    await page.screenshot({path: path.join(work, key + '.png'), animations: 'disabled'}).catch(() => {});
    await page.keyboard.press('Escape').catch(() => {});
  }
}
const {main} = require('./sweep.cjs');
main({
  onState,
  routesForRole: (role) => Object.values(routes).filter(spec => spec.roles.includes(role)).map(spec => spec.url),
}).then(() => {
  fs.writeFileSync(path.join(work, 'scenarios.json'), JSON.stringify({states, failures}, null, 2));
  console.log(`${states.length - failures.length}/${states.length} explanations opened`);
  if (failures.length || !states.length) process.exitCode = 1;
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
