/** One Chromium sweep for MS5 on the loopback-only synthetic stand. */
const { fixturePassword } = require('./fixture-password.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const work = process.env.MS5_WORK;
if (!work) throw new Error('Set MS5_WORK');
const [day, identity, phrase] = fs.readFileSync(path.join(work, 'fixture.txt'), 'utf8').trim().split('\n');
const start = new Date(Date.parse(day) - 6 * 86400000).toISOString().slice(0, 10);
const shots = path.join(work, 'shots');
fs.mkdirSync(shots);
const base = 'http://127.0.0.1:13254';
const rules = '/autopilot?tab=rules';
const queue = `/autopilot?tab=queue&action=${identity}`;
const ads = `/sales?tab=ads&marketing=campaigns&provider=wb&period=${start}%3A${day}&compare=none`;
const password = fixturePassword();
const widths = process.env.MS5_WIDTHS ?? '1440,390';
const routes = (process.env.MS5_SCENARIOS ?? 'rules,ads,queue').split(',').map(name => ({rules, ads, queue})[name]);
assert.ok(routes.every(Boolean), 'MS5_SCENARIOS accepts rules,ads,queue');
Object.assign(process.env, {
  BASE: base, HEAD_LOGIN: 'ms5-head', MANAGER_LOGIN: 'ms5-manager',
  HEAD_PASSWORD: password, MANAGER_PASSWORD: password,
  ROLES: 'head,manager', WIDTHS: widths, THEMES: 'light,dark', ROUTES: '/',
  MATRIX: '1', REDUCED_MOTION: 'reduce', MAX_TABS: '0', HOVER_LIMIT: '12', FOCUS_LIMIT: '24',
  CHECKS: 'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,v20',
  OUT: path.join(work, 'sweep'), EVIDENCE: 'none',
});

const wired = new WeakSet();
const scenarios = [];
const visibleButton = (scope, name) => scope.getByRole('button', {name, exact: true}).filter({visible: true}).first();

async function onState({page, role, theme, width, route}) {
  if (!wired.has(page)) {
    wired.add(page);
    for (const match of ['**/api/v3/explain', '**/api/v3/autopilot/rules/*/trial']) {
      await page.route(match, async request => request.fulfill({response: await request.fetch({
        maxRedirects: 0, headers: {...request.request().headers(), origin: base},
      })}));
    }
  }
  page.setDefaultTimeout(7500);
  const head = role === 'head';
  const state = route === rules ? 'trial' : route === ads ? 'clusters' : 'action';
  const shot = async name => {
    await page.mouse.move(0, 0);
    await page.evaluate(() => document.activeElement?.blur());
    await page.screenshot({path: path.join(shots, `${role}-${name}-${width}-${theme}.png`), animations: 'disabled'});
  };
  const dialog = page.getByRole('dialog').last();
  try {
    if (route === rules) {
      if (await dialog.isVisible()) {
        await page.keyboard.press('Escape');
        await dialog.waitFor({state: 'hidden'});
      }
      const row = page.locator('.autopilot-rules :is(tbody > tr, .autopilot-rule-card):visible')
        .filter({hasText: /Ставки кластеров WB/}).first();
      if (head) {
        await visibleButton(page, 'Создать правило').click();
        await dialog.getByRole('combobox', {name: 'Направление'}).click();
        await page.getByRole('option', {name: 'Ставки кластеров WB', exact: true}).click();
        const strategy = dialog.getByRole('combobox', {name: 'Стратегия биддера'});
        await strategy.click();
        await page.getByRole('option', {name: 'Целевой ДРР (оценка)', exact: true}).click();
        await dialog.getByText(/Выручка кластера \(оценка\)/).waitFor();
        await strategy.click();
        await page.getByRole('option', {name: 'Удержание позиции', exact: true}).click();
        await dialog.getByText(/средняя рекламная позиция показа/).waitFor();
        await dialog.getByText(/Контроль по вчерашнему дню/).scrollIntoViewIfNeeded();
        await dialog.evaluate(element => { element.scrollTop = 0; });
        await shot('editor');
        await page.keyboard.press('Escape');
        await dialog.waitFor({state: 'hidden'});
      } else {
        assert.equal(await visibleButton(page, 'Создать правило').count(), 0);
      }
      await visibleButton(row, 'Пробный прогон').click();
      const candidate = dialog.locator('.autopilot-candidate').filter({hasText: phrase});
      await candidate.getByRole('row', {name: /Ставка.*100,00.*80,00/}).waitFor();
      assert.equal(await visibleButton(dialog, 'Создать черновики').count(), head ? 1 : 0);
      assert.equal(await candidate.getByText(/CPO =/).count(), head ? 1 : 0);
      await candidate.scrollIntoViewIfNeeded();
      await shot(state);
    } else if (route === ads) {
      const table = page.locator('[data-table-id="ads-search.clusters"]');
      if (!await table.isVisible()) {
        await visibleButton(page, 'Кампания 81').click();
        await visibleButton(page.locator('[data-table-id="ads-search.wb.products"]'), 'Мармелад для рекламы').click();
      }
      const row = table.locator('[data-interaction-row]').filter({hasText: phrase}).first();
      const draft = row.getByRole('link', {name: /Открыть черновик ставки/});
      await draft.waitFor();
      assert.equal(await draft.getAttribute('href'), queue);
      assert.match(await row.textContent(), /100,00/);
      assert.match(await draft.textContent(), /80,00/);
      const more = table.locator('.data-cards-more');
      if (await more.isVisible()) await more.click();
      await table.getByText('без статистики', {exact: true}).waitFor();
      await table.getByText('исключённый кластер', {exact: true}).waitFor();
      const why = row.locator('summary').filter({hasText: 'Почему так'});
      await why.click();
      const details = why.locator('..');
      await details.getByText(/показы:/).waitFor();
      assert.equal(await details.getByText(/CPO =/).count(), head ? 1 : 0);
      await details.scrollIntoViewIfNeeded();
      assert.ok(await details.locator('p').evaluate(element => {
        const bounds = element.getBoundingClientRect();
        return bounds.left >= 0 && bounds.right <= innerWidth;
      }), 'The formula must fit within the viewport');
      await shot('formula');
      await why.click();
      await row.scrollIntoViewIfNeeded();
      await shot(state);
      if (width === 1440) {
        const scroll = table.locator('.table-scroll').first();
        if (await scroll.count()) assert.ok(await scroll.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
      }
    } else {
      if (!await dialog.isVisible()) await page.reload({waitUntil: 'domcontentloaded'});
      await dialog.getByText(phrase, {exact: false}).first().waitFor();
      await dialog.getByRole('row', {name: /Ставка.*100,00.*80,00/}).waitFor();
      await dialog.getByText('Почему так', {exact: true}).waitFor();
      if (head) assert.ok(await visibleButton(dialog, 'Подтвердить').isEnabled());
      else assert.equal(await visibleButton(dialog, 'Подтвердить').count(), 0);
      await shot(state);
    }
    scenarios.push({role, width, theme, state, passed: true});
  } catch (error) {
    const failure = {role, width, theme, state, error: String(error).slice(0, 950)};
    scenarios.push(failure);
    console.error(failure);
    await shot(state + '-failed').catch(() => {});
  }
}

require('./sweep.cjs').main({onState, routesForRole: () => routes}).then(() => {
  const defects = JSON.parse(fs.readFileSync(path.join(work, 'sweep/defects.json'), 'utf8'));
  const failed = scenarios.filter(row => !row.passed);
  console.log(`MS5 scenarios passed: ${scenarios.length - failed.length}/${scenarios.length}`);
  console.log(`MS5 console-error states: ${defects.filter(row => row.type === 'console-error').length}`);
  for (const {role, theme, width, route, type, text, path: selector} of defects) {
    console.error({role, theme, width, route, type, text, selector});
  }
  if (failed.length || scenarios.length !== 4 * routes.length * widths.split(',').length || defects.length) process.exitCode = 1;
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
