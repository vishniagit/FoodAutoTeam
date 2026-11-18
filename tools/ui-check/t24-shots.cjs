// T24 screenshots of the onboarding flow.
// MODE=real  — on the shared stand (real data, real Codex) through this branch's UI proxied to it:
//              TABLES=<id,id> each: opened → «Проба на 5 строках» (estimate, confirm, wait for answers) → «Принять показанные».
//              COLUMNS=<title,title> — the AI column to try per table; SAMPLES=<1,0> — 0 skips the run (answers already there).
// MODE=empty — the first-visit state (explainer by example + gallery) at WIDTH/THEME.
// MODE=view  — read-only captures of /tables and TABLES at WIDTH/THEME.
// MODE=mock  — the private T24 stand: empty state + gallery, creating «Отзывы» from the gallery, coach marks,
//              source bar, sample, review panel (desktop list and phone card).
// env: BASE, AUTH_ORIGIN, LOGIN, PASSWORD, OUT, PW, CH, WIDTH (1440), THEME (light)
const {chromium} = require(process.env.PW);
const fs = require('fs');
const path = require('path');
const BASE = process.env.BASE || 'http://127.0.0.1:13220';
const OUT = process.env.OUT || 'docs/platform/design/t24-after';
const MODE = process.env.MODE || 'mock';
const WIDTH = Number(process.env.WIDTH || 1440);
const THEME = process.env.THEME || 'light';
const shot = async (page, name, full = true) => {
  const file = path.join(OUT, name + '.png');
  await page.screenshot({path: file, fullPage: full});
  console.log('shot', file);
};
(async () => {
  fs.mkdirSync(OUT, {recursive: true});
  const browser = await chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage']});
  const page = await browser.newPage({viewport: {width: WIDTH, height: WIDTH < 600 ? 844 : 900}, locale: 'ru-RU', timezoneId: 'Europe/Moscow',
    serviceWorkers: 'block', colorScheme: THEME, reducedMotion: 'reduce'});
  // The stand accepts writes only from its own origin; the local proxy forwards them with that origin.
  if (process.env.AUTH_ORIGIN) await page.route('**/api/**', r => r.fallback({headers: {...r.request().headers(), origin: process.env.AUTH_ORIGIN}}));
  // Only the tours of other sections are skipped; the T24 coach marks are what we look at.
  await page.route('**/api/v3/me', async r => {
    if (r.request().method() !== 'GET') return r.fallback();
    const res = await r.fetch(); let body = await res.json().catch(() => null);
    if (body && body.prefs) body = {...body, prefs: {...body.prefs, theme: THEME, help_progress: Object.fromEntries(['shell', 'home', 'tables'].flatMap(s => [[s + '-v1', 'skipped'], [s + '-v2', 'skipped'], [s + '-v3', 'skipped']])), onboarding: {...(body.prefs.onboarding || {}), dismissed: true}}};
    await r.fulfill({response: res, json: body});
  });
  const login = await page.request.post(BASE + '/api/auth/local/login', {headers: {origin: process.env.AUTH_ORIGIN || BASE}, data: {login: process.env.LOGIN, password: process.env.PASSWORD}});
  if (!login.ok()) throw new Error('login ' + login.status());
  const settle = async () => { await page.waitForLoadState('networkidle').catch(() => {}); await page.waitForTimeout(1200); };
  const waitAnswers = async (minutes) => {
    const until = Date.now() + minutes * 60000;
    while (Date.now() < until) {
      const proposals = await page.locator('[data-testid="ai-proposal"]').count();
      const busy = await page.getByText(/ИИ работает|В очереди ИИ|ИИ заполняет/).count();
      if (proposals && !busy) return proposals;
      await page.waitForTimeout(5000);
      await page.reload({waitUntil: 'domcontentloaded'}); await settle();
    }
    throw new Error('no AI answers in time');
  };
  const sample = async (prefix) => {
    await page.getByRole('button', {name: 'Проба на 5 строках'}).first().click();
    await page.getByRole('dialog').waitFor({timeout: 30000});
    await settle();
    await shot(page, prefix + '-2-estimate', false);
    await page.getByRole('dialog').getByRole('button', {name: /Проба на 5 строках|Заполнить/}).first().click();
    await page.waitForTimeout(3000);
    await shot(page, prefix + '-3-running', false);
  };
  const accept = async (prefix) => {
    const review = page.getByTestId('ai-review');
    await review.scrollIntoViewIfNeeded();
    await shot(page, prefix + '-4-review');
    await review.getByRole('button', {name: /Принять показанные/}).click();
    await page.waitForTimeout(2500); await settle();
    await page.getByTestId('table-viewport').scrollIntoViewIfNeeded();
    await shot(page, prefix + '-5-accepted');
  };
  if (MODE === 'empty') {
    // The first-visit state for a user without own or shared tables: the list answer keeps only system sources.
    await page.route('**/api/v3/tables', async r => {
      if (r.request().method() !== 'GET') return r.fallback();
      const res = await r.fetch(); const body = await res.json();
      await r.fulfill({response: res, json: {...body, items: body.items.filter(t => t.source_kind === 'system')}});
    });
    await page.goto(BASE + '/tables', {waitUntil: 'domcontentloaded'}); await settle();
    await shot(page, `empty-${WIDTH}-${THEME}`);
  } else if (MODE === 'view') {
    // Read-only captures: /tables and each table at WIDTH/THEME (phone review card, dark theme).
    for (const route of ['/tables', ...(process.env.TABLES || '').split(',').filter(Boolean).map(id => '/tables/' + id)]) {
      await page.goto(BASE + route, {waitUntil: 'domcontentloaded'}); await settle(); await page.waitForTimeout(1500);
      const review = page.getByTestId('ai-review');
      if (await review.count()) await review.scrollIntoViewIfNeeded();
      await shot(page, `view-${route === '/tables' ? 'list' : 'table'}-${WIDTH}-${THEME}`, route === '/tables');
    }
  } else if (MODE === 'real') {
    for (const [index, id] of (process.env.TABLES || '').split(',').filter(Boolean).entries()) {
      const prefix = `real-${index + 1}`;
      await page.goto(BASE + '/tables/' + encodeURIComponent(id), {waitUntil: 'domcontentloaded'}); await settle();
      await page.getByTestId('table-viewport').waitFor({timeout: 30000});
      const column = (process.env.COLUMNS || '').split(',')[index];
      if (column) {
        await page.getByRole('combobox', {name: 'Колонка'}).first().click();
        await page.getByRole('option', {name: column, exact: true}).click();
        await page.waitForTimeout(500);
      }
      await shot(page, prefix + '-1-opened', false);
      if ((process.env.SAMPLES || '').split(',')[index] !== '0') await sample(prefix);
      await waitAnswers(12);
      await accept(prefix);
    }
  } else {
    await page.goto(BASE + '/tables', {waitUntil: 'domcontentloaded'}); await settle();
    await shot(page, 'mock-1-empty-gallery');
    await page.getByRole('button', {name: 'Создать: Отзывы: темы и тональность'}).click();
    await page.getByTestId('coach-marks').waitFor({timeout: 30000}); await settle();
    await shot(page, 'mock-2-coach-step1', false);
    await page.getByTestId('coach-marks').getByRole('button', {name: 'Дальше'}).click(); await page.waitForTimeout(600);
    await shot(page, 'mock-3-coach-step2', false);
    await page.getByTestId('coach-marks').getByRole('button', {name: 'Дальше'}).click(); await page.waitForTimeout(600);
    await shot(page, 'mock-4-coach-step3', false);
    await page.getByTestId('coach-marks').getByRole('button', {name: 'Понятно'}).click(); await page.waitForTimeout(600);
    await sample('mock');
    await waitAnswers(3);
    await accept('mock');
    await page.goto(BASE + '/tables', {waitUntil: 'domcontentloaded'}); await settle();
    await shot(page, 'mock-6-list-with-gallery');
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
