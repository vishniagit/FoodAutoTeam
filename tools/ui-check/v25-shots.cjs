// V25 screenshots on the isolated stand (v25-stand.py, mock AI with U22_AI_DELAY): «Мой день» blocks,
// the background queue with a running AI job and its finished link, the bell after leaving the page,
// «Резкие скачки и падения», /sales «Воронка». env: BASE, LOGIN, PASSWORD, OUT, THEME, WIDTH, ROLE, QUEUE=0 (crops only)
const {chromium} = require(process.env.PW);
const fs = require('fs');
const path = require('path');
const BASE = process.env.BASE || 'http://127.0.0.1:13224';
const OUT = process.env.OUT || 'docs/platform/design/v25-after';
(async () => {
  fs.mkdirSync(OUT, {recursive: true});
  const browser = await chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage']});
  const width = Number(process.env.WIDTH || 1440), theme = process.env.THEME || 'dark', role = process.env.ROLE || 'head';
  const tag = `${role}-${width}-${theme}`;
  const page = await browser.newPage({viewport: {width, height: 900}, locale: 'ru-RU', timezoneId: 'Europe/Moscow', serviceWorkers: 'block', colorScheme: theme});
  await page.route('**/api/v3/me', async r => {
    if (r.request().method() !== 'GET') return r.fallback();
    const res = await r.fetch(); let body = await res.json().catch(() => null);
    if (body && body.prefs) body = {...body, prefs: {...body.prefs, theme, open_tabs: [], help_progress: Object.fromEntries(['shell','home','sales','insights','supply'].flatMap(s => [1,2,3].map(v => [s+'-v'+v,'skipped']))), onboarding: {...(body.prefs.onboarding || {}), dismissed: true}}};
    await r.fulfill({response: res, json: body});
  });
  // No live events: the preview proxy cuts SSE and the «Нет связи» toast would cover the screen.
  await page.route('**/api/v3/events**', r => r.abort());
  const login = await page.request.post(BASE + '/api/auth/local/login', {headers: {origin: BASE}, data: {login: process.env.LOGIN, password: process.env.PASSWORD}});
  if (!login.ok()) throw new Error('login ' + login.status());
  // Element crops hide toasts (the «Нет связи» toast comes from the cut SSE, not from the screen under test).
  const shot = async (locator, name) => {
    await locator.scrollIntoViewIfNeeded().catch(() => {});
    await page.evaluate(() => document.querySelectorAll('[data-sonner-toaster],.connection-banner').forEach(t => { t.style.visibility = 'hidden'; }));
    await locator.screenshot({path: path.join(OUT, `${name}-${tag}.png`)});
    await page.evaluate(() => document.querySelectorAll('[data-sonner-toaster],.connection-banner').forEach(t => { t.style.visibility = ''; }));
  };
  const block = title => page.locator('section.card').filter({has: page.locator('h2', {hasText: title})}).first();
  await page.goto(BASE + '/home', {waitUntil: 'domcontentloaded'});
  await page.locator('main .kpi').first().waitFor({timeout: 60000});
  await page.waitForTimeout(2500);
  await page.screenshot({path: path.join(OUT, `home-${tag}.png`), fullPage: true});
  await shot(page.locator('.p3-kpis').first(), 'home-kpis');
  for (const [title, name] of [['Реклама на этой неделе', 'home-ads-week'], ['Резкие скачки и падения', 'home-sharp-changes'], ['Требует внимания', 'home-attention'], ['Срочное пополнение', 'home-urgent']])
    if (await block(title).count()) await shot(block(title), name);
  await shot(page.locator('.p3-sync').first(), 'home-sync');
  const queueButton = page.getByRole('button', {name: /^Фоновая очередь/});
  const log = [`badge before: ${await queueButton.innerText()}`];
  if (role === 'head' && process.env.QUEUE !== '0') {
    // A running AI job in the queue, then its finished link.
    const summary = page.locator('section, .card').filter({hasText: 'Сводка дня'}).filter({has: page.getByRole('button', {name: 'Обновить'})}).last();
    const running = () => page.getByRole('dialog').locator('.job-row:is([data-status="running"],[data-status="queued"])').filter({hasText: 'сводку'});
    const ready = summary.getByRole('button', {name: 'Обновить'});
    for (let i = 0; i < 60 && await ready.isDisabled().catch(() => false); i++) await page.waitForTimeout(1000);
    await ready.click();
    await page.waitForTimeout(3000);
    await queueButton.click();
    const dialog = page.getByRole('dialog');
    await dialog.waitFor();
    for (let i = 0; i < 20 && !(await running().count()); i++) await page.waitForTimeout(500);
    await page.waitForTimeout(1500);
    log.push('running: ' + (await dialog.innerText()).replace(/\s+/g, ' ').slice(0, 400));
    await dialog.screenshot({path: path.join(OUT, `queue-running-${tag}.png`)});
    for (let i = 0; i < 60 && await running().count(); i++) await page.waitForTimeout(1000);
    await page.waitForTimeout(1000);
    log.push('finished: ' + (await dialog.innerText()).replace(/\s+/g, ' ').slice(0, 400));
    await dialog.screenshot({path: path.join(OUT, `queue-finished-${tag}.png`)});
    await page.keyboard.press('Escape');
    // Leave the page while the AI works: a toast with «Открыть результат» and a bell notice.
    await summary.getByRole('button', {name: 'Обновить'}).click();
    await page.waitForTimeout(1500);
    await page.goto(BASE + '/sales?tab=funnel', {waitUntil: 'domcontentloaded'});
    await page.locator('main table').first().waitFor({timeout: 60000}).catch(() => {});
    for (let i = 0; i < 60; i++) {
      if (await page.locator('[data-sonner-toast]').filter({hasText: 'Сводка дня'}).count()) break;
      await page.waitForTimeout(1000);
    }
    await page.waitForTimeout(500);
    await page.screenshot({path: path.join(OUT, `queue-toast-elsewhere-${tag}.png`)});
    await page.getByRole('button', {name: /^Уведомления/}).first().click().catch(() => {});
    await page.waitForTimeout(2000);
    const panel = page.getByRole('dialog').last();
    log.push('bell: ' + (await panel.innerText().catch(() => '—')).replace(/\s+/g, ' ').slice(0, 300));
    await panel.screenshot({path: path.join(OUT, `bell-after-leaving-${tag}.png`)}).catch(() => {});
    await page.keyboard.press('Escape');
  }
  await page.goto(BASE + '/sales?tab=funnel', {waitUntil: 'domcontentloaded'});
  await page.locator('main table').first().waitFor({timeout: 60000}).catch(() => {});
  await page.waitForTimeout(2000);
  log.push('funnel cells: ' + JSON.stringify(await page.locator('main section.card').filter({has: page.locator('h2', {hasText: 'Воронка продаж'})})
    .locator('td').evaluateAll(cells => cells.slice(0, 12).map(c => [c.textContent.trim(), getComputedStyle(c).textAlign]))));
  const funnelCard = page.locator('section.card').filter({has: page.locator('h2', {hasText: 'Воронка продаж · Ozon'})}).first();
  await shot(funnelCard, 'sales-funnel').catch(e => log.push('funnel shot: ' + e.message.split('\n')[0]));
  await page.goto(BASE + '/insights?tab=anomalies', {waitUntil: 'domcontentloaded'});
  await page.waitForTimeout(4000);
  await page.screenshot({path: path.join(OUT, `insights-sharp-changes-${tag}.png`)});
  console.log(log.join('\n'));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
