// AK12 visual sweep and Playwright smoke paths share one browser instance.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const base = 'http://127.0.0.1:13240';
const directory = process.env.AK12_STAND;
const evidence = process.env.AK12_SHOTS;
const routes = JSON.parse(fs.readFileSync(path.join(directory, 'routes.json')));
const committee = '/new-products?tab=committee';
const meeting = committee + '&meeting=' + routes.meeting;
const item = meeting + '&item=' + routes.item;
const protocol = committee + '&meeting=' + routes.closed + '&protocol=latest';
const admission = committee + '&case=' + routes.case;
const settings = '/settings?tab=assortment-committee';
const common = [committee, meeting, item, protocol, settings];

Object.assign(process.env, {
  BASE: base, ROLES: 'head,manager', WIDTHS: '1440,390', THEMES: 'dark',
  ROUTES: common.join(','), MATRIX: '1', REDUCED_MOTION: 'reduce',
  EVIDENCE: 'none', OUT: path.join(directory, 'sweep'),
  HEAD_LOGIN: 'ak12-chair', HEAD_PASSWORD: 'AK12-local-fixture',
  MANAGER_LOGIN: 'ak12-manager', MANAGER_PASSWORD: 'AK12-local-fixture',
  CHECKS: 'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,v20',
});

const {main} = require('./sweep.cjs');
const names = new Map([[committee, 'list'], [meeting, 'meeting'], [item, 'item'],
  [protocol, 'protocol'], [admission, 'admission'], [settings, 'settings']]);

async function authenticate(page, role) {
  const login = await page.request.post(base + '/api/auth/local/login', {
    headers: {origin: base},
    data: {login: process.env[role + '_LOGIN'], password: process.env[role + '_PASSWORD']},
  });
  assert.equal(login.status(), 200, await login.text());
}

async function onState({page, role, width, route, tab}) {
  if (tab) return;
  if (route === settings && role === 'manager') {
    assert.equal(await page.getByRole('tab', {name: 'Ассортиментный комитет', exact: true}).count(), 0);
  }
  await page.screenshot({path: path.join(evidence, `${names.get(route)}-${role}-${width}.png`), fullPage: true});
}

async function afterSweep(browser) {
  const page = await browser.newPage({
    viewport: {width: 390, height: 844}, colorScheme: 'dark',
    timezoneId: 'Europe/Moscow', locale: 'ru-RU', serviceWorkers: 'block',
  });
  try {
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin === base || ['data:', 'blob:'].includes(url.protocol)) return route.continue();
      if (route.request().resourceType() === 'image') return route.fulfill({
        contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg"/>',
      });
      return route.abort();
    });
    await page.route('**/api/v3/me', async route => {
      const response = await route.fetch();
      const body = await response.json().catch(() => null);
      if (body?.prefs) {
        body.prefs.theme = 'dark';
        body.prefs.help_progress = Object.fromEntries(
          ['shell', 'home', 'new-products', 'settings'].flatMap(key => [1, 2, 3].map(version => [`${key}-v${version}`, 'skipped'])),
        );
        body.prefs.onboarding = {...body.prefs.onboarding, dismissed: true};
        body.prefs.open_tabs = [];
      }
      return route.fulfill({response, json: body});
    });
    await authenticate(page, 'MANAGER');
    await page.goto(base + committee);
    const upcoming = page.locator('section.card').filter({has: page.getByRole('heading', {name: 'Ближайшие заседания', exact: true})});
    await upcoming.getByRole('button', {name: 'Открыть', exact: true}).click();
    await page.getByRole('heading', {name: 'Заседание комитета', exact: true}).waitFor();
    const agenda = page.locator('section.card').filter({has: page.getByRole('heading', {name: 'Повестка', exact: true})});
    await agenda.getByRole('button', {name: 'Открыть', exact: true}).click();
    await page.getByRole('heading', {name: 'Гранола с ягодами, 250 г', exact: true}).waitFor();
    await page.getByRole('radio', {name: 'За', exact: true}).check();
    await page.getByRole('textbox', {name: 'Комментарий', exact: true}).fill('Сценарий понятен, поддерживаю запуск');
    await page.getByRole('button', {name: 'Подтвердить голос', exact: true}).click();
    await page.getByText('Ваш голос · За').waitFor();
    assert.equal(await page.getByRole('button', {name: 'Завершить голосование'}).count(), 0);

    await page.goto(base + protocol);
    await page.getByRole('heading', {name: 'Протокол заседания', exact: true}).waitFor();
    const screen = page.locator('main .ak12-protocol');
    await screen.getByRole('button', {name: 'Печать', exact: true}).waitFor();
    await page.emulateMedia({media: 'print'});
    await page.locator('body > .ak12-preprint').waitFor({state: 'visible'});
    assert.equal(await page.locator('#root').isVisible(), false);
    assert.match(await page.locator('body > .ak12-preprint').innerText(), /Вводим/);
    await page.emulateMedia({media: 'screen'});

    await authenticate(page, 'HEAD');
    await page.goto(base + settings);
    const quorum = page.getByRole('spinbutton', {name: 'Минимум голосующих', exact: true});
    await quorum.fill('2');
    await page.getByText('Решение принимается, если голосуют минимум 2 из 4, среди них руководитель и финансы.').waitFor();
    await Promise.all([
      page.waitForResponse(response =>
        response.url().endsWith('/api/v3/settings/assortment-committee') && response.request().method() === 'PUT' && response.ok()),
      page.getByRole('button', {name: 'Сохранить', exact: true}).last().click(),
    ]);
    assert.equal(await quorum.inputValue(), '2');
    await page.goto(base + meeting);
    await page.getByText('Решение принимается, если голосуют минимум 3 из 4, среди них руководитель и финансы.').waitFor();
    await page.goto(base + admission);
    await page.getByRole('heading', {name: 'Порционная овсянка без сахара', exact: true}).waitFor();
    await page.getByText('Нет успешного отчёта IR23 по текущей версии идеи').waitFor();
    console.log('AK12 Playwright: settings, frozen quorum, admission, list, meeting, mobile vote, private protocol and print passed');
  } finally {
    await page.context().close();
  }
}

fs.mkdirSync(evidence, {recursive: true});
main({onState, afterSweep, routesForRole: role => role === 'head' ? [...common, admission] : common}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
