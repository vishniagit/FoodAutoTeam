/** One offline Chromium sweep for the MS4 fixture. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const work = process.env.MS4_WORK;
if (!work) throw new Error('Set MS4_WORK');
const shots = path.join(work, 'shots');
fs.mkdirSync(shots);
const base = 'http://127.0.0.1:13252';
const promos = '/sales?tab=prices&priceTab=promos&period=2026-10';
const rules = '/autopilot?tab=rules';
const syncs = '/settings?tab=synchronizations';
Object.assign(process.env, {
  BASE: base, HEAD_LOGIN: 'ms4-head', MANAGER_LOGIN: 'ms4-manager',
  HEAD_PASSWORD: 'MS4-local-fixture', MANAGER_PASSWORD: 'MS4-local-fixture',
  ROLES: 'head,manager', WIDTHS: '1440,390', THEMES: 'light,dark', ROUTES: '/',
  MATRIX: '1', REDUCED_MOTION: 'reduce', MAX_TABS: '0', HOVER_LIMIT: '12', FOCUS_LIMIT: '24',
  CHECKS: 'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,v20',
  OUT: path.join(work, 'sweep'), EVIDENCE: 'none',
});

const configured = new WeakSet();
const scenarios = [];
const {tableTextCut} = require('./table-text-cut.cjs');

async function onState({page, role, theme, width, route}) {
  if (!configured.has(page)) {
    configured.add(page);
    for (const match of ['**/api/v3/explain', '**/api/v3/autopilot/rules/*/trial']) {
      await page.route(match, async request => request.fulfill({response: await request.fetch({
        maxRedirects: 0, headers: {...request.request().headers(), origin: base},
      })}));
    }
  }
  const head = role === 'head';
  const shot = async name => {
    await page.mouse.move(0, 0);
    await page.evaluate(() => document.activeElement?.blur());
    await page.screenshot({path: path.join(shots, `${role}-${name}-${width}-${theme}.png`), animations: 'disabled'});
  };
  const dialog = page.getByRole('dialog');
  page.setDefaultTimeout(10000);
  try {
    if (route === promos) {
      const picker = page.getByRole('combobox', {name: 'Акция из календаря'});
      const table = page.locator('[data-table-id="sales.promo-economics"]');
      const choose = async name => {
        await picker.click();
        await page.getByRole('option', {name}).click();
      };
      await picker.waitFor();
      if (!(await picker.textContent()).includes('Скидки к празднику')) await choose(/Скидки к празднику/);
      await table.getByText(/20,0\s*%/).waitFor();
      await page.getByText(/Данные акции на \d\d\.\d\d \d\d:\d\d/).waitFor();
      assert.ok((await picker.textContent()).length > 80);
      assert.ok(await picker.evaluate(element => {
        const bounds = element.getBoundingClientRect();
        const text = element.firstElementChild.getBoundingClientRect();
        return text.top >= bounds.top && text.bottom <= bounds.bottom;
      }), 'Long promotion name must fit inside its selector');
      if (width === 1440) {
        const scroll = table.locator('.table-scroll').first();
        if (await scroll.count()) assert.ok(await scroll.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
      }
      await shot('wb');
      if (head) {
        await table.getByText(/100,07\s*₽/).waitFor();
        await table.locator('[data-attention="serious"]').first().waitFor();
        await table.getByRole('button', {name: 'Почему так · Маржа'}).first().click();
        await dialog.getByText('Себестоимость', {exact: true}).waitFor();
        await dialog.getByText('Реклама', {exact: true}).waitFor();
        assert.match(await dialog.locator('.explain-amount').textContent(), /^\d+,\d\s*%$/);
        await shot('formula');
        await page.keyboard.press('Escape');
        await dialog.waitFor({state: 'hidden'});
      } else {
        await page.getByText('Цены, прибыль и маржа доступны с правом на финансы.').waitFor();
        assert.equal(await table.getByText(/100,07\s*₽/).count(), 0);
        assert.equal(await table.getByRole('button', {name: /Почему так/}).count(), 0);
      }
      await choose(/Промокод Ozon/);
      await table.getByText('2010', {exact: true}).waitFor();
      if (head) await table.getByText(/85,20\s*₽/).waitFor();
      assert.deepEqual(await page.evaluate(tableTextCut), []);
      await shot('ozon');
      for (const [name, reason] of [
        ['Автоакция WB', /не передаёт состав автоакций/],
        ['Акция с ответом 422', /завершилась или недоступна/],
        ['Акция без снимка', /нет цен акции по SKU/],
      ]) {
        await choose(new RegExp(name));
        await page.getByText(reason).waitFor();
      }
      await shot('empty');
      await choose(/Скидки к празднику/);
      await table.getByText(/20,0\s*%/).waitFor();
    } else if (route === rules) {
      const row = page.locator('.autopilot-rules :is(tbody > tr, .autopilot-rule-card):visible').filter({hasText: /Маржа акций/}).first();
      await row.getByRole('button', {name: 'Пробный прогон'}).click();
      await dialog.getByRole('table').first().waitFor();
      assert.equal(await dialog.getByRole('button', {name: 'Создать черновики'}).count() > 0, head);
      if (head) await dialog.getByText(/100,07|100,19/).first().waitFor();
      else assert.equal(await dialog.getByText(/100[,.](07|19)/).count(), 0);
      await shot('trial');
      await page.keyboard.press('Escape');
      await dialog.waitFor({state: 'hidden'});
    } else {
      const streams = page.locator('.p18-stream-accounts').getByRole('rowheader', {name: 'Состав акций по SKU', exact: true});
      await streams.first().waitFor();
      assert.equal(await streams.count(), 2);
      assert.match(await streams.nth(0).locator('..').textContent(), /\d{2}\.\d{2}\.\d{4}/);
      assert.match(await streams.nth(1).locator('..').textContent(), /\d{2}\.\d{2}\.\d{4}/);
      await streams.first().scrollIntoViewIfNeeded();
      await shot('streams');
    }
    scenarios.push({role, theme, width, route, passed: true});
  } catch (error) {
    const failure = {role, theme, width, route, passed: false, error: String(error).slice(0, 750)};
    scenarios.push(failure);
    console.error(failure);
    await shot('scenario-failure').catch(() => {});
    await page.keyboard.press('Escape').catch(() => {});
  }
}

require('./sweep.cjs').main({onState, routesForRole: role => role === 'head' ? [promos, rules, syncs] : [promos, rules]}).then(() => {
  fs.writeFileSync(path.join(work, 'scenarios.json'), JSON.stringify(scenarios, null, 2));
  const defects = JSON.parse(fs.readFileSync(path.join(work, 'sweep/defects.json'), 'utf8'));
  const failed = scenarios.filter(row => !row.passed);
  console.log(`MS4 scenarios passed: ${scenarios.length - failed.length}/${scenarios.length}`);
  console.log(`MS4 console-error states: ${defects.filter(row => row.type === 'console-error').length}`);
  for (const {role, theme, width, route, type, text, path: selector} of defects) {
    console.error({role, theme, width, route, type, text, selector});
  }
  if (failed.length || scenarios.length !== 20 || defects.length) process.exitCode = 1;
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
