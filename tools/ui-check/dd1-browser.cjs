/** Exercise explanations in the same browser instance as the UI sweep. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const work = process.env.DD1_WORK;
const shots = process.env.DD1_SHOTS;
const routes = {
  pnl: '/finance?tab=pnl&months=2026-10',
  unit: '/finance?tab=unit&months=2026-10',
  sales: '/sales?tab=overview&period=2026-10',
  pivot: '/reports/dd1-pivot',
  day: '/',
  settings: '/settings?tab=attention',
};
Object.assign(process.env, {
  BASE: 'http://127.0.0.1:13242', HEAD_LOGIN: 'dd1-head', MANAGER_LOGIN: 'dd1-manager',
  HEAD_PASSWORD: 'DD1-local-fixture', MANAGER_PASSWORD: 'DD1-local-fixture',
  ROLES: 'head,manager', WIDTHS: '1440,390', THEMES: 'light,dark',
  ROUTES: routes.day, MATRIX: '0', REDUCED_MOTION: 'reduce', MAX_TABS: '0',
  CHECKS: 'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,v20',
  OUT: path.join(work, 'sweep'), EVIDENCE: 'none',
});
fs.mkdirSync(shots, {recursive: true});
const failures = [];
const timings = [];
const visited = new Set();
const wired = new WeakSet();

async function button(root, name) {
  const item = root.getByRole('button', {name, exact: true}).filter({visible: true}).first();
  await item.click();
}

async function open(page, trigger, key, keyboard = false) {
  await trigger.waitFor({state: 'visible', timeout: 9000});
  const response = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v3/explain');
  const started = Date.now();
  if (keyboard) {
    await trigger.focus();
    await trigger.press('Enter');
  } else {
    await trigger.click();
  }
  const receipt = await response;
  assert.ok(receipt.ok(), `${receipt.status()} ${await receipt.text()}`);
  timings.push({key, ms: Date.now() - started});
  const panel = page.getByRole('dialog', {name: 'Почему так'});
  await panel.getByRole('heading', {name: 'Как посчитано'}).waitFor();
  return panel;
}

async function onState({page, role, theme, width, route}) {
  if (!wired.has(page)) {
    wired.add(page);
    await page.route('**/api/v3/explain', async route => {
      await route.fulfill({response: await route.fetch({
        maxRedirects: 0, headers: {...route.request().headers(), origin: process.env.BASE},
      })});
    });
  }
  const view = Object.keys(routes).find(key => routes[key] === route);
  if (!view) return;
  const state = `${role}-${view}-${width}-${theme}`;
  if (visited.has(state)) return;
  visited.add(state);
  page.setDefaultTimeout(9000);
  try {
    let panel;
    if (view === 'settings') {
      const heading = page.getByRole('heading', {name: 'Пороги внимания', exact: true}).filter({visible: true});
      await heading.first().waitFor();
      const option = page.getByRole('spinbutton', {name: /Падение выручки/}).filter({visible:true}).first();
      await option.waitFor();
      assert.equal(await option.isEditable(), role === 'head');
    } else if (view === 'pnl') {
      const trigger = page.getByRole('button', {name: 'Почему так · Команда, офис и сервисы — общая сумма', exact: true}).filter({visible:true}).first();
      panel = await open(page, trigger, state, true);
      await button(panel, 'Аренда');
      await panel.getByRole('heading', {name: 'Исходные записи'}).waitFor();
      await panel.getByRole('link', {name: 'Арендодатель'}).waitFor();
    } else if (view === 'unit') {
      const trigger = page.locator('[data-attention="critical"] .explain-value').filter({visible:true}).first();
      panel = await open(page, trigger, state);
      await panel.getByRole('heading', {name: 'Почему подсвечено'}).waitFor();
    } else if (view === 'sales') {
      const trigger = page.locator('.kpi .explain-value').filter({visible:true}).and(page.getByRole('button', {name: /Почему так · Продано/})).first();
      panel = await open(page, trigger, state);
      await button(panel, 'Wildberries');
      await button(panel, 'Еда');
      await button(panel, 'Товар sku');
      await panel.getByRole('heading', {name: 'День'}).waitFor();
    } else if (view === 'pivot') {
      const trigger = page.locator('[data-testid="report-result"] .explain-value').filter({visible:true}).first();
      panel = await open(page, trigger, state);
    } else {
      panel = await open(page, page.locator('.kpi .explain-value').filter({visible:true}).first(), state);
    }
    await page.mouse.move(1, 1);
    await page.screenshot({path: path.join(shots, state + '.png'), animations: 'disabled'});
    if (panel) {
      // Keyboard opening and Escape use the shared SidePanel focus lifecycle.
      const dimensions = await panel.boundingBox();
      assert.ok(dimensions && dimensions.x >= 0 && dimensions.width <= width + 1);
      await page.keyboard.press('Escape');
      await panel.waitFor({state: 'hidden'});
    }
    console.log('DD1 passed ' + state);
  } catch (error) {
    failures.push({state, error: String(error)});
    await page.screenshot({path: path.join(shots, state + '-failed.png'), animations: 'disabled'}).catch(() => {});
    await page.keyboard.press('Escape').catch(() => {});
    console.log('DD1 failed ' + state + ' ' + String(error));
  } finally {
    fs.writeFileSync(path.join(work, 'browser-flows.json'), JSON.stringify({visited: [...visited], timings, failures}, null, 2));
  }
}

require('./sweep.cjs').main({
  onState, routesForRole: role => Object.entries(routes).filter(([view]) => role === 'head' || !['pnl', 'unit'].includes(view)).map(([, route]) => route),
}).then(() => {
  const defects = JSON.parse(fs.readFileSync(path.join(work, 'sweep', 'defects.json'), 'utf8'));
  if (failures.length || defects.length || visited.size !== 40) process.exitCode = 1;
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
