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
    await page.route('**/api/v3/settings/attention', async route => {
      if (route.request().method() !== 'PUT') return route.fallback();
      return route.fulfill({response: await route.fetch({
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
  const rows = (table) => page.locator(`[data-table-id="${table}"]`).locator(width === 390 ? '.data-card' : 'tbody tr');
  try {
    let panel;
    if (view === 'settings') {
      const heading = page.getByRole('heading', {name: 'Пороги внимания', exact: true}).filter({visible: true});
      await heading.first().waitFor();
      const option = page.getByRole('spinbutton', {name: /Падение выручки/}).filter({visible:true}).first();
      await option.waitFor();
      assert.equal(await option.isEditable(), role === 'head');
      if (role === 'head') {
        const original = await option.inputValue();
        const save = page.getByRole('button', {name: 'Сохранить пороги', exact: true});
        for (const value of ['-21', original]) {
          await option.fill(value);
          const input = await option.elementHandle();
          const written = page.waitForResponse(r => r.request().method() === 'PUT' && new URL(r.url()).pathname === '/api/v3/settings/attention');
          await save.click();
          const receipt = await written;
          assert.ok(receipt.ok(), `${receipt.status()} ${await receipt.text()}`);
          assert.equal((await receipt.json()).rules.sales_drop.serious, value);
          await page.waitForFunction(field => !field.isConnected, input);
          await input.dispose();
        }
      }
    } else if (view === 'pnl') {
      const trigger = rows('finance.pnl.1').getByRole('button', {name: 'Почему так · Команда, офис и сервисы — общая сумма', exact: true}).first();
      panel = await open(page, trigger, state, width !== 390);
      await button(panel, 'Аренда');
      await panel.getByRole('heading', {name: 'Исходные записи'}).waitFor();
      await panel.getByRole('link', {name: 'Арендодатель'}).waitFor();
    } else if (view === 'unit') {
      const filter = page.getByRole('checkbox', {name: 'Только требующие внимания'}).first();
      await filter.check();
      await rows('finance.readouts.3').first().waitFor();
      for (const row of await rows('finance.readouts.3').all())
        assert.ok(await row.locator('[data-attention=critical], [data-attention=serious]').count());
      const trigger = page.locator('[data-attention="critical"] .explain-value').filter({visible:true}).first();
      panel = await open(page, trigger, state);
      await panel.getByRole('heading', {name: 'Почему подсвечено'}).waitFor();
    } else if (view === 'sales') {
      await page.getByText('Данные устарели', {exact: true}).waitFor();
      const trigger = page.locator('.kpi .explain-value').filter({visible:true}).and(page.getByRole('button', {name: /Почему так · Продано/})).first();
      panel = await open(page, trigger, state);
      await button(panel, 'Wildberries');
      await button(panel, 'Еда');
      await button(panel, 'Товар sku');
      await panel.getByRole('heading', {name: 'День'}).waitFor();
    } else if (view === 'pivot') {
      const trigger = page.getByTestId('report-result').locator(width === 390 ? '.data-card .explain-value' : 'tbody .explain-value').first();
      panel = await open(page, trigger, state);
    } else {
      const metric = role === 'manager' ? 'Почему так · Очередь карточек' : 'Почему так · Выручка за 30 дней';
      const selected = page.locator('.kpi .explain-value').and(page.getByRole('button', {name: metric, exact: true})).filter({visible:true}).first();
      panel = await open(page, selected, state);
    }
    await page.mouse.move(1, 1);
    await page.screenshot({path: path.join(shots, state + '.png'), animations: 'disabled'});
    if (panel) {
      // Keyboard opening and Escape use the shared SidePanel focus lifecycle.
      const dimensions = await panel.boundingBox();
      assert.ok(dimensions && dimensions.x >= 0 && dimensions.width <= width + 1);
      if (process.env.AXE) {
        if (!await page.evaluate(() => !!window.axe)) await page.evaluate(fs.readFileSync(process.env.AXE, 'utf8'));
        const violations = await panel.evaluate(async element => (await axe.run(element, {
          runOnly: {type:'tag', values:['wcag2a', 'wcag2aa', 'wcag21aa']},
        })).violations.map(entry => ({id: entry.id, targets: entry.nodes.map(node => node.target)})));
        assert.deepEqual(violations, []);
      }
      await page.keyboard.press('Escape');
      await panel.waitFor({state: 'hidden'});
    }
    await page.evaluate(() => window.scrollTo(0, 0));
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
