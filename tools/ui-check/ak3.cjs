// AK3 feature assertions and visual detectors use one Chromium instance.
const { fixturePassword } = require('./fixture-password.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const base = 'http://127.0.0.1:13240';
const directory = process.env.AK3_STAND;
const shots = process.env.AK3_SHOTS;
const fixture = JSON.parse(fs.readFileSync(path.join(directory, 'routes.json')));
const committee = '/new-products?tab=committee';
const item = committee + '&item=' + fixture.item;
const launch = item + '&itemTab=launch';
const calendar = '/tasks?view=all&tab=calendar';
const routes = new Map([[committee, 'committee'], [item, 'decision'], [launch, 'launch'], [calendar, 'calendar']]);
Object.assign(process.env, {
  BASE: base, ROLES: 'head,manager', WIDTHS: '1440,390', THEMES: 'dark',
  ROUTES: [...routes.keys()].join(','), MATRIX: '1', REDUCED_MOTION: 'reduce',
  MAX_TABS: '0', EVIDENCE: 'none', OUT: path.join(directory, 'sweep'),
  HEAD_LOGIN: 'ak3-chair', HEAD_PASSWORD: fixturePassword(),
  MANAGER_LOGIN: 'ak3-manager', MANAGER_PASSWORD: fixturePassword(),
  CHECKS: 'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,v20',
});
const { main } = require('./sweep.cjs');

async function onState({page, role, width, route}) {
  if (route === launch) {
    await page.getByRole('heading', {name: 'Вехи запуска', exact: true}).waitFor();
    assert.equal(await page.locator(width === 390 ? '.ak3-wide' : '.ak3-narrow').isVisible(), false);
    assert.equal(await page.locator(width === 390 ? '.ak3-narrow' : '.ak3-wide').isVisible(), true);
    assert.equal(await page.getByRole('heading', {name: 'Смета запуска', exact: true}).isVisible(), role === 'head');
    await page.getByText('Нет данных за 8 дн.').first().waitFor();
  } else if (route === item) {
    await page.getByRole('heading', {name: 'Овсяные батончики с яблоком', exact: true}).waitFor();
    await page.getByRole('tab', {name: 'Запуск', exact: true}).waitFor();
    await page.getByText('Вводим', {exact: true}).first().waitFor();
    await page.getByText('Фабрика «Овсяная линия»', {exact: true}).waitFor();
  } else if (route === calendar) {
    await page.locator(`a.t1-calendar-meeting[href$="${fixture.meeting}"]`).waitFor();
    assert.match(await page.locator(`a.t1-calendar-meeting[href$="${fixture.meeting}"]`).innerText(), /Назначено/);
  } else {
    await page.getByRole('heading', {name: 'Ближайшие заседания', exact: true}).waitFor();
  }
  await page.mouse.move(2, 2);
  await page.evaluate(() => {
    document.activeElement?.blur();
    window.scrollTo(0, 0);
  });
  await page.screenshot({path: path.join(shots, `${routes.get(route)}-${role}-${width}.png`), fullPage: true});
}

async function afterSweep(browser) {
  const page = await browser.newPage({viewport: {width: 390, height: 900}, locale: 'ru-RU',
    colorScheme: 'dark', timezoneId: 'Europe/Moscow', serviceWorkers: 'block'});
  try {
    await page.route('**/*', async route => {
      if (new URL(route.request().url()).origin !== base) {
        return route.request().resourceType() === 'image'
          ? route.fulfill({contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg"/>'})
          : route.abort();
      }
      if (route.request().url().endsWith('/api/v3/events')) return route.fulfill({contentType:'text/event-stream', body:': fixture\n\n'});
      return route.continue();
    });
    await page.route('**/api/v3/me', async route => {
      const response = await route.fetch();
      const data = await response.json();
      if (data.prefs) {
        data.prefs.theme = 'dark';
        data.prefs.onboarding = {...data.prefs.onboarding, dismissed: true};
        data.prefs.help_progress = Object.fromEntries(['shell','home','new-products','tasks'].flatMap(key =>
          [1, 2, 3].map(version => [key+'-v'+version, 'skipped'])));
      }
      return route.fulfill({response, json: data});
    });
    const login = await page.request.post(base + '/api/auth/local/login', {
      headers: {origin: base}, data: {login: 'ak3-manager', password: fixturePassword()},
    });
    assert.equal(login.status(), 200);
    await page.goto(base + item);
    await page.getByRole('tab', {name: 'Запуск', exact: true}).click();
    await page.getByRole('heading', {name: 'Вехи запуска', exact: true}).waitFor();
    await page.getByRole('button', {name: 'Изменить · Карточка', exact: true}).click();
    const deadline = page.getByLabel('Срок', {exact: true});
    const nextDay = new Date(await deadline.inputValue());
    nextDay.setUTCDate(nextDay.getUTCDate() + 1);
    await deadline.fill(nextDay.toISOString().slice(0, 10));
    const reason = 'Согласовать фото с дизайнером';
    await page.getByRole('textbox', {name: 'Причина изменения'}).fill(reason);
    await page.getByRole('button', {name: 'Сохранить', exact: true}).click();
    const updated = page.locator('.ak3-narrow li').filter({hasText: reason});
    await updated.waitFor();
    assert.ok((await updated.innerText()).includes(nextDay.toLocaleDateString('ru-RU', {timeZone: 'UTC'})));
    await page.goto(base + calendar);
    await page.locator(`a.t1-calendar-meeting[href$="${fixture.meeting}"]`).click();
    await page.getByRole('heading', {name: 'Заседание комитета', exact: true}).waitFor();
    await page.goto(base + '/home');
    await page.getByRole('heading', {name: 'События комитета', exact: true}).waitFor();
    await page.locator(`a[href="${committee}&launch=${fixture.plan}&milestone=card"]`).waitFor();
    console.log('AK3 Playwright: решение, вкладка запуска, перенос срока, покрытие сверки, календарь и «Мой день»');
  } finally {
    await page.context().close();
  }
}

fs.mkdirSync(shots, {recursive: true});
main({onState, afterSweep}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
