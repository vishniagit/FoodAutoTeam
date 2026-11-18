// U22: AI progress mid-run on real AI (shared stand through the Vite proxy). Only AI job POSTs are allowed.
// env: BASE, AUTH_ORIGIN, LOGIN, PASSWORD, OUT, THEME (dark), WIDTH (1440)
const {chromium} = require(process.env.PW);
const fs = require('fs');
const path = require('path');
const BASE = process.env.BASE || 'http://127.0.0.1:13214';
const OUT = process.env.OUT || '/tmp/claude-u22-after/ai';
(async () => {
  fs.mkdirSync(OUT, {recursive: true});
  const browser = await chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage']});
  const width = Number(process.env.WIDTH || 1440), theme = process.env.THEME || 'dark';
  const page = await browser.newPage({viewport: {width, height: 900}, locale: 'ru-RU', timezoneId: 'Europe/Moscow', serviceWorkers: 'block', colorScheme: theme});
  const allowed = /auth\/local\/login|\/v3\/ai\/jobs$|\/v3\/reports\/ask$|\/v3\/ai\/block-context$|\/v3\/reports\/query$/;
  await page.route('**/api/**', r => ['PATCH', 'PUT', 'DELETE'].includes(r.request().method()) || (r.request().method() === 'POST' && !allowed.test(new URL(r.request().url()).pathname)) ? r.fulfill({json: {}})
    : r.request().method() === 'POST' ? page.request.fetch(r.request(), {headers: {...Object.fromEntries(Object.entries(r.request().headers()).filter(([k]) => k !== 'origin')), origin: process.env.AUTH_ORIGIN || BASE}}).then(response => r.fulfill({response})) : r.fallback());
  await page.route('**/api/v3/me', async r => {
    if (r.request().method() !== 'GET') return r.fallback();
    const res = await r.fetch(); let body = await res.json().catch(() => null);
    if (body && body.prefs) body = {...body, prefs: {...body.prefs, theme, open_tabs: [], help_progress: Object.fromEntries(['shell','home','tables','insights'].flatMap(s => [[s+'-v1','skipped'],[s+'-v2','skipped']])), onboarding: {...(body.prefs.onboarding || {}), dismissed: true}}};
    await r.fulfill({response: res, json: body});
  });
  const login = await page.request.post(BASE + '/api/auth/local/login', {headers: {origin: process.env.AUTH_ORIGIN || BASE}, data: {login: process.env.LOGIN, password: process.env.PASSWORD}});
  if (!login.ok()) throw new Error('login ' + login.status());
  await page.goto(BASE + '/', {waitUntil: 'domcontentloaded'});
  await page.locator('main').waitFor();
  await page.waitForTimeout(3000);
  // «Сводка дня» → Обновить
  const summary = page.locator('[data-pinned-block], section, article, .card').filter({hasText: 'Сводка дня'}).filter({has: page.getByRole('button', {name: 'Обновить'})}).last();
  await summary.getByRole('button', {name: 'Обновить'}).click();
  const timeline = [];
  const t0 = Date.now();
  for (const at of [1500, 7000, 14000]) {
    await page.waitForTimeout(Math.max(0, at - (Date.now() - t0)));
    const text = await summary.locator('.ai-progress').first().innerText().catch(() => '—');
    timeline.push(`${(at / 1000).toFixed(1)} s: ${text.replace(/\s+/g, ' ')}`);
    await summary.screenshot({path: path.join(OUT, `ai-day-summary-${at}ms-${width}-${theme}.png`)});
  }
  for (let i = 0; i < 60; i++) {
    const phase = await summary.locator('.ai-progress').first().getAttribute('data-phase').catch(() => null);
    if (!phase || ['done', 'error'].includes(phase)) { timeline.push(`${((Date.now() - t0) / 1000).toFixed(1)} s: ${phase || 'no progress'}`); break; }
    await page.waitForTimeout(1000);
  }
  await summary.screenshot({path: path.join(OUT, `ai-day-summary-done-${width}-${theme}.png`)});
  // «Спросить данные»
  const ask = page.locator('form').filter({has: page.getByRole('button', {name: 'Спросить данные'})}).first().locator('xpath=ancestor::*[contains(@class,"a9-ask")]');
  await ask.locator('input').first().fill('Выручка по площадкам за прошлый месяц');
  await ask.getByRole('button', {name: 'Спросить данные'}).click();
  await page.waitForTimeout(4000);
  timeline.push('ask 4 s: ' + (await ask.locator('.ai-progress').first().innerText().catch(() => '—')).replace(/\s+/g, ' '));
  await ask.screenshot({path: path.join(OUT, `ai-ask-4s-${width}-${theme}.png`)});
  console.log(timeline.join('\n'));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
