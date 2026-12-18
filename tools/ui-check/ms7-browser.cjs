/** One Playwright Chromium instance for the MS7 role, width, and theme matrix. */
const { fixturePassword } = require('./fixture-password.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.PW);

const work = process.env.MS7_WORK;
const shots = path.join(work, 'shots');
const base = `http://127.0.0.1:${process.env.MS7_PREVIEW_PORT || '13260'}`;
const axe = fs.readFileSync(process.env.AXE, 'utf8');
const ratesPath = '/sales?tab=prices&priceTab=economics&period=2026-10&provider=wb';
const productPath = '/products/sku?tab=economics';
const promosPath = '/sales?tab=prices&priceTab=promos&period=2026-10&provider=ozon';
const cases = [];
fs.mkdirSync(shots);

async function pageFor(browser, role, width, theme, logs) {
  const page = await browser.newPage({
    viewport: {width, height: width === 390 ? 844 : 960}, colorScheme: theme,
    serviceWorkers: 'block', locale: 'ru-RU', timezoneId: 'Europe/Moscow', reducedMotion: 'reduce',
  });
  page.setDefaultTimeout(12000);
  page.on('pageerror', error => logs.push(error.message));
  page.on('console', message => { if (message.type() === 'error') logs.push(message.text()); });
  await page.route('**/*', request => {
    const url = new URL(request.request().url());
    if (url.origin === base || ['data:', 'blob:'].includes(url.protocol)) return request.continue();
    logs.push(`Unexpected outbound resource ${url.origin}`);
    return request.abort();
  });
  const login = await page.request.post(base + '/api/auth/local/login', {
    headers: {origin: base}, data: {login: `ms7-${role}-${theme}`, password: fixturePassword()},
  });
  assert.equal(login.status(), 200);
  return page;
}

async function screenshot(page, file, anchor) {
  if (anchor) await anchor.evaluate(element => element.scrollIntoView({block: 'start'}));
  await page.mouse.move(0, 0);
  await page.screenshot({path: path.join(shots, file + '.png'), animations: 'disabled'});
}

async function audit(page, anchor, theme) {
  await page.waitForFunction(expected => document.documentElement.dataset.theme === expected, theme);
  assert.ok(await page.evaluate(() =>
    document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1));
  if (!await page.evaluate(() => Boolean(window.axe))) await page.evaluate(axe);
  const violations = await anchor.evaluate(async element => (await window.axe.run(element, {
    runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa']},
  })).violations.map(({id, nodes}) => [id, nodes.map(node => node.target)]));
  assert.deepEqual(violations, []);
}

async function checkScreens(browser, role, width, theme) {
  const logs = [];
  const page = await pageFor(browser, role, width, theme, logs);
  const suffix = `${width}-${theme}`;
  const shot = (name, anchor) => screenshot(page, `${role}-${name}-${suffix}`, anchor);
  const head = role === 'head';
  let check = 'product';
  try {
    await page.goto(base + productPath);
    const product = page.locator('.economics-rates');
    await product.getByText(/Факты SKU/).first().waitFor();
    await product.getByText(/43,21\s*₽/).first().waitFor();
    assert.equal(await product.getByRole('button', {name: 'Зафиксировать как политику'}).count() > 0, head);
    await audit(page, product, theme);
    await shot('product', product);

    check = 'list';
    await page.goto(base + ratesPath);
    const rates = page.locator('.economics-rates');
    await rates.getByText(/Среднее категории «Еда»/).first().waitFor();
    await rates.getByText('Нет себестоимости', {exact: true}).first().waitFor();
    assert.equal(await rates.getByRole('button', {name: /Зафиксировать выбранные/}).count(), head ? 1 : 0);
    await audit(page, rates, theme);
    await shot('rates', rates);
    check = 'filter';
    await rates.getByRole('checkbox', {name: 'Только «нет данных»'}).click();
    await rates.getByText('Нет себестоимости', {exact: true}).first().waitFor();
    assert.equal(await rates.getByText('Мармелад с фактами', {exact: true}).count(), 0);
    await shot('missing', rates);

    check = 'promo';
    await page.goto(base + promosPath);
    const promos = page.locator('[data-table-id="sales.promo-economics"]');
    await promos.getByText('2001', {exact: false}).or(promos.getByText('401', {exact: true})).first().waitFor();
    if (head) {
      await promos.getByText('По максимальной цене акции', {exact: true}).waitFor();
      await shot('ozon', promos);
      const candidate = promos.getByText('По максимальной цене акции', {exact: true}).locator('xpath=ancestor::tr | ancestor::*[@role="row"]').first();
      const explain = candidate.getByRole('button', {name: 'Почему так · Маржа'});
      await (await explain.count() ? explain : promos.getByRole('button', {name: 'Почему так · Маржа'}).first()).click();
      const dialog = page.getByRole('dialog');
      await dialog.getByText('Расчёт по максимальной цене акции', {exact: true}).waitFor();
      await dialog.getByText(/Факты SKU/).first().waitFor();
      await shot('explain');
      await page.keyboard.press('Escape');
    } else {
      await page.getByText('Цены, прибыль и маржа доступны с правом на финансы.').waitFor();
      assert.equal(await promos.getByRole('button', {name: /Почему так/}).count(), 0);
      await shot('ozon', promos);
    }

    check = 'trial';
    await page.goto(base + '/autopilot?tab=rules');
    const rule = page.locator('.autopilot-rules :is(tbody > tr, .autopilot-rule-card):visible').filter({hasText: /Маржа акций/}).first();
    await rule.getByRole('button', {name: 'Пробный прогон'}).click();
    const trial = page.getByRole('dialog');
    await trial.getByText(/Факты SKU/).first().waitFor();
    if (head) await trial.getByText('По максимальной цене акции', {exact: true}).waitFor();
    assert.equal(await trial.getByRole('button', {name: 'Создать черновики'}).count(), head ? 1 : 0);
    await shot('trial');
    assert.deepEqual(logs, []);
    cases.push({role, width, theme, passed: true});
  } catch (error) {
    const failure = {role, width, theme, check, passed: false, error: error.message, logs};
    cases.push(failure);
    console.error(failure);
    await shot('failure').catch(() => {});
  } finally {
    await page.close();
  }
}

async function freeze(browser) {
  const logs = [];
  const page = await pageFor(browser, 'head', 1440, 'light', logs);
  try {
    await page.goto(base + productPath);
    const card = page.locator('.economics-rates');
    await card.getByRole('button', {name: 'Зафиксировать как политику'}).first().click();
    const dialog = page.getByRole('dialog');
    await dialog.getByRole('button', {name: 'Зафиксировать', exact: true}).click();
    await card.getByText(/Политика · с/).first().waitFor();
    await screenshot(page, 'head-policy-1440-light', card);
    await page.goto(base + ratesPath);
    const names = ['Мармелад по категории', 'Чай по площадке'];
    for (const name of names) {
      await page.getByRole('checkbox', {name: new RegExp(`Выбрать · ${name} ·`)}).click();
      await page.getByRole('checkbox', {name: new RegExp(`Выбрать · ${name} ·`), checked: true}).waitFor();
    }
    await page.getByRole('button', {name: /Зафиксировать выбранные/}).click();
    await dialog.getByRole('button', {name: 'Зафиксировать', exact: true}).click();
    await dialog.waitFor({state: 'hidden'});
    for (const name of names) {
      await page.getByRole('checkbox', {name: new RegExp(`Выбрать · ${name} ·`)}).waitFor({state: 'detached'});
    }
    await screenshot(page, 'head-bulk-policy-1440-light', page.locator('.economics-rates'));
    await page.goto(base + '/autopilot?tab=rules');
    const rule = page.locator('.autopilot-rules tbody > tr').filter({hasText: /Маржа акций/});
    await rule.getByRole('button', {name: 'Пробный прогон'}).click();
    await dialog.getByRole('button', {name: 'Создать черновики'}).click();
    const queue = page.locator('.autopilot-decision-list');
    const draft = queue.getByRole('row').filter({hasText: /Мармелад с фактами.*Участие в акции/});
    await draft.getByRole('checkbox').click();
    await queue.getByText(/Такие черновики подтверждаются для сухого прогона/).waitFor();
    await draft.getByRole('button', {name: 'Предпросмотр'}).click();
    const preview = page.locator('.f3-decision');
    await preview.getByText(/Ставки рассчитаны по фактам/).waitFor();
    await preview.getByText(/Источник ставок.*Факты SKU/).waitFor();
    await screenshot(page, 'head-draft-1440-light');

    assert.deepEqual(logs, []);
    cases.push({flow: 'freeze', passed: true});
  } catch (error) {
    const failure = {flow: 'freeze', passed: false, error: error.message, logs};
    cases.push(failure);
    console.error(failure);
    await screenshot(page, 'head-freeze-failure', undefined).catch(() => {});
  } finally {
    await page.close();
  }
}

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-background-networking']});
  try {
    for (const role of ['head', 'manager']) {
      for (const width of [1440, 390]) {
        for (const theme of ['light', 'dark']) await checkScreens(browser, role, width, theme);
      }
    }
    await freeze(browser);
  } finally {
    await browser.close();
    console.log(JSON.stringify(cases, null, 2));
  }
  if (cases.some(result => !result.passed)) process.exitCode = 1;
})().catch(error => { console.error(error); process.exitCode = 1; });
