/** One Chromium sweep of MS2 against its offline fixture. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const work = process.env.MS2_WORK;
const shots = process.env.MS2_SHOTS;
if (!work || !shots) throw new Error('Set MS2_WORK and MS2_SHOTS');
fs.mkdirSync(shots, {recursive: true});

const routes = {
  floors: '/sales?tab=prices&priceTab=floors&period=2026-10',
  promos: '/sales?tab=prices&priceTab=promos&period=2026-10',
  product: '/products/sku?tab=economics',
  rules: '/autopilot?tab=rules',
  templates: '/feedback?tab=templates',
};
const base = 'http://127.0.0.1:13248';
Object.assign(process.env, {
  BASE: base, HEAD_LOGIN: 'ms2-head', MANAGER_LOGIN: 'ms2-manager',
  HEAD_PASSWORD: 'MS2-local-fixture', MANAGER_PASSWORD: 'MS2-local-fixture',
  ROLES: 'head,manager', WIDTHS: '1440,390', THEMES: 'light,dark', ROUTES: '/',
  MATRIX: '1', REDUCED_MOTION: 'reduce', MAX_TABS: '0', HOVER_LIMIT: '10', FOCUS_LIMIT: '20',
  CHECKS: 'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,v20',
  OUT: path.join(work, 'sweep'), EVIDENCE: 'none',
});

const scenarios = [];
const pages = new WeakSet();
const filename = (role, name, width, theme) => path.join(shots, `${role}-${name}-${width}-${theme}.png`);
async function screenshot(page, ...name) {
  await page.screenshot({path: filename(...name), animations: 'disabled'});
}

async function auditTrial(page, dialog) {
  const tables = dialog.getByRole('table');
  assert.ok(await tables.count() > 0);
  assert.deepEqual(await tables.first().getByRole('columnheader').allTextContents(), ['Поле', 'Было', 'Стало']);
  assert.ok(await dialog.locator('td[data-changed]').count() > 0);
  assert.ok(await dialog.locator('.autopilot-candidate > h4[title]').count() > 0);
  assert.ok(await dialog.evaluate(element => element.scrollWidth <= element.clientWidth + 1), 'Trial dialog overflows horizontally');
  if (!await page.evaluate(() => !!window.axe)) await page.evaluate(fs.readFileSync(process.env.AXE, 'utf8'));
  const violations = await dialog.evaluate(async element => (await window.axe.run(element, {
    runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa']},
  })).violations.map(({id}) => id));
  assert.deepEqual(violations, []);
}

async function onState({page, role, theme, width, route}) {
  if (!pages.has(page)) {
    pages.add(page);
    await page.route('**/api/v3/autopilot/rules/*/trial', async request => {
      const response = await request.fetch({
        maxRedirects: 0, headers: {...request.request().headers(), origin: base},
      });
      await request.fulfill({response});
    });
  }
  const name = Object.keys(routes).find(key => routes[key] === route);
  const dialog = page.getByRole('dialog');
  page.setDefaultTimeout(10000);
  const head = role === 'head';
  try {
    if (await dialog.count()) await page.keyboard.press('Escape');
    if (name === 'floors' || name === 'product') {
      const floors = page.locator('[data-table-id="sales.marketplace-price-floors"]');
      await floors.getByText('75,00', {exact: false}).first().waitFor({timeout: 10000});
      const card = page.locator('.ms2-price-rules').filter({has: floors});
      assert.equal(await card.getByText('Действует больший из общего минимума и минимума для площадки', {exact: true}).count(), 1);
      assert.equal(await card.locator(':scope > .toolbar').count(), head ? 1 : 0);
      for (const label of ['Общий минимум', 'Для площадки', 'Действует']) {
        assert.ok(await floors.getByText(label, {exact: true}).count() > 0);
      }
      if (name === 'floors') await floors.getByText('Чай без настроенного минимума').waitFor();
      assert.equal(await floors.getByRole('button', {name: /Изменить минимум/}).count() > 0, head);
      await screenshot(page, role, name, width, theme);
      if (head) {
        await floors.getByRole('button', {name: /Изменить минимум.*WB/}).first().click();
        const amount = dialog.getByRole('textbox', {name: 'Минимум, ₽'});
        assert.equal(await amount.inputValue(), '75,00');
        const save = dialog.getByRole('button', {name: 'Сохранить', exact: true});
        for (const value of ['75.00', '75,00']) {
          await amount.fill(value);
          assert.equal(await save.isEnabled(), true);
        }
        await screenshot(page, role, name + '-edit', width, theme);
        await page.keyboard.press('Escape');
        if (name === 'floors') {
          await floors.getByRole('checkbox', {name: /Мармелад.*WB/}).first().check();
          await page.getByRole('button', {name: /Заполнить из маржи/}).click();
          await dialog.getByRole('textbox', {name: 'Целевая маржа, %'}).fill('20,0');
          assert.equal(await dialog.getByRole('button', {name: 'Сохранить', exact: true}).isEnabled(), true);
          await screenshot(page, role, name + '-batch', width, theme);
          await page.keyboard.press('Escape');
        }
      }
    } else if (name === 'promos') {
      const picker = page.getByRole('combobox', {name: 'Акция из календаря'});
      await picker.waitFor({timeout: 10000});
      if (!(await picker.textContent()).includes('Скидки к празднику')) {
        await picker.click();
        await page.getByRole('option', {name: /Скидки к празднику/}).click();
      }
      const promos = page.locator('[data-table-id="sales.promo-economics"]');
      await promos.getByText(/35,0\s*%/).waitFor({timeout: 10000});
      await promos.getByText(/1,7\s*%/).waitFor();
      await screenshot(page, role, name, width, theme);
    } else if (name === 'rules') {
      await page.getByRole('button', {name: 'Пробный прогон'}).first().waitFor({timeout: 10000});
      assert.equal(await page.getByRole('button', {name: 'Создать правило'}).count() > 0, head);
      const visibleRules = page.locator('.autopilot-rules :is(tbody > tr, .autopilot-rule-card):visible');
      if (width === 390) {
        assert.equal(await page.getByRole('table', {name: 'Правила'}).count(), 0);
        assert.ok(await page.getByRole('list', {name: 'Правила'}).getByRole('listitem').count() > 0);
        const actionsFit = await visibleRules.first().locator('.autopilot-rule-actions').evaluate(element => {
          const row = element.getBoundingClientRect();
          return [...element.children].every(button => {
            const bounds = button.getBoundingClientRect();
            return bounds.right <= row.right + 1 && bounds.top <= row.top + 1;
          });
        });
        assert.ok(actionsFit, 'Rule buttons must fit on one line');
        assert.ok(await page.getByText('Правила готовят решения.', {exact: false}).evaluate(element =>
          Math.abs(element.getBoundingClientRect().width - element.parentElement.getBoundingClientRect().width) <= 1), 'Rules description must occupy the full toolbar width');
        if (head) {
          await visibleRules.first().getByRole('button', {name: 'Действия'}).click();
          await page.getByRole('menuitem', {name: 'Изменить', exact: true}).waitFor();
          await page.keyboard.press('Escape');
        }
      } else {
        assert.equal(await page.getByRole('table', {name: 'Правила'}).count(), 1);
      }
      await screenshot(page, role, name, width, theme);
      for (const [rule, suffix] of [
        [/Ответы на отзывы/, 'replies'],
        [/Маржа акций/, 'promo-trial'],
        [/^Цены(?:\s*·|$)/, 'discount'],
      ]) {
        const row = visibleRules.filter({has: page.locator('h3, th[scope="row"]').filter({hasText: rule})}).first();
        await row.getByRole('button', {name:'Пробный прогон'}).click();
        await dialog.getByRole('table').first().waitFor();
        assert.equal(await dialog.getByRole('button', {name: 'Создать черновики'}).count() > 0, head);
        if (suffix === 'replies') {
          const expand = dialog.getByRole('button', {name: 'Показать полностью'}).first();
          const text = dialog.locator(`[id="${await expand.getAttribute('aria-controls')}"]`);
          assert.ok(await text.evaluate(element => element.scrollHeight > element.clientHeight));
          assert.equal(await text.evaluate(element => getComputedStyle(element).webkitLineClamp), '6');
          await expand.click();
          assert.ok(await text.evaluate(element => element.scrollHeight === element.clientHeight));
          await dialog.getByRole('button', {name: 'Свернуть', exact: true}).click();
          const excluded = dialog.locator('details').filter({hasText: /Не попадут в черновики \(\d+\)/});
          assert.equal(await excluded.getAttribute('open'), null);
          await excluded.locator('summary').click();
          const reason = excluded.getByText(/Стоп-слово/);
          await reason.waitFor();
          assert.equal(await excluded.getByRole('table').count(), 0);
          if (head && theme === 'dark') {
            await reason.scrollIntoViewIfNeeded();
            await screenshot(page, role, 'replies-excluded', width, theme);
          }
          await excluded.locator('summary').click();
        } else if (suffix === 'promo-trial') {
          const manual = dialog.locator('.autopilot-candidate').filter({hasText: /Выход требует ручной обработки/});
          await manual.getByText('Нужна ручная обработка', {exact: true}).waitFor();
          assert.equal(await manual.getByText('Готово к созданию', {exact: true}).count(), 0);
        } else {
          await dialog.getByText(/вернётся к цели|возвращается к цели/i).first().waitFor();
        }
        await auditTrial(page, dialog);
        await dialog.evaluate(element => {element.scrollTop = 0;});
        await screenshot(page, role, suffix, width, theme);
        await page.keyboard.press('Escape');
        await dialog.waitFor({state: 'hidden'});
      }
    } else if (name === 'templates') {
      await page.getByRole('heading', {name: 'Благодарность за фото'}).first().waitFor({timeout:10000});
      await screenshot(page, role, name, width, theme);
    }
    scenarios.push({role, name, width, theme, passed:true});
  } catch (error) {
    const failure = {role, name, width, theme, passed:false, error:String(error).split('\n')[0]};
    scenarios.push(failure);
    console.error(failure);
    await page.keyboard.press('Escape').catch(() => {});
  }
}

const {main} = require('./sweep.cjs');
main({onState, routesForRole: () => Object.values(routes)}).then(() => {
  fs.writeFileSync(path.join(work, 'browser-scenarios.json'), JSON.stringify(scenarios, null, 2));
  const failures = scenarios.filter(row => !row.passed);
  const defects = JSON.parse(fs.readFileSync(path.join(work, 'sweep/defects.json'), 'utf8'));
  const errors = defects.filter(row => row.type === 'console-error');
  console.log(`MS2 scenarios passed: ${scenarios.length - failures.length}/${scenarios.length}`);
  console.log(`MS2 console-error states: ${errors.length}`);
  for (const {role, theme, width, route, type, text, path: selector} of defects) {
    console.error({role, theme, width, route, type, text, selector});
  }
  if (failures.length || scenarios.length !== 40 || defects.length) process.exitCode = 1;
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
