// U22 screenshots (copy of h18-shots with AUTH_ORIGIN and blocked writes): viewport slices of a route, plus table geometry.
// env: BASE, LOGIN, PASSWORD, ROUTES (comma), WIDTHS, THEMES, OUT, SLICES (max slices, default 3),
//      SCROLL_TO (css selector to start the first slice at), PREFIX
// Prints per state: page height, every table's scrollWidth/clientWidth and clamped cells.
const { fixturePassword } = require('./fixture-password.cjs');
const {chromium} = require(process.env.PW);
const fs = require('fs');
const path = require('path');
const BASE = process.env.BASE || 'http://127.0.0.1:13206';
const OUT = process.env.OUT || '/tmp/claude-h18-stand/shots';
const ROUTES = (process.env.ROUTES || '/sales?tab=signals').split(',');
const WIDTHS = (process.env.WIDTHS || '1440,390').split(',').map(Number);
const THEMES = (process.env.THEMES || 'light').split(',');
const SLICES = Number(process.env.SLICES || 3);
const slug = s => s.replace(/^\//, '').replace(/[^\wа-яё-]+/gi, '-').replace(/-+$/, '') || 'home';
(async () => {
  fs.mkdirSync(OUT, {recursive: true});
  const browser = await chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage']});
  for (const theme of THEMES) for (const width of WIDTHS) {
    const height = width < 600 ? 1500 : 1100;
    const page = await browser.newPage({viewport: {width, height}, locale: 'ru-RU', timezoneId: 'Europe/Moscow', serviceWorkers: 'block', colorScheme: theme, reducedMotion: 'reduce'});
    await page.route('**/api/**', r => ['PATCH', 'PUT', 'DELETE'].includes(r.request().method()) || (r.request().method() === 'POST' && !/auth\/local\/login|reports\/query/.test(r.request().url())) ? r.fulfill({json: {}}) : r.fallback());
    page.on('pageerror', e => console.log('pageerror', String(e.message).slice(0, 200)));

    await page.route('**/api/v3/me', async r => {
      if (r.request().method() !== 'GET') return r.fallback();
      const res = await r.fetch(); let body = await res.json().catch(() => null);
      if (body && body.prefs) body = {...body, prefs: {...body.prefs, theme, reduced_motion: true, open_tabs: [], help_progress: Object.fromEntries(['shell','home','products','tasks','sales','reports','tables','supply','finance','team','factory','editor','settings','feedback','autopilot','new-products','insights'].flatMap(s => [[s+'-v1','skipped'],[s+'-v2','skipped'],[s+'-v3','skipped']])), onboarding: {...(body.prefs.onboarding || {}), dismissed: true}}};
      await r.fulfill({response: res, json: body});
    });
    const login = await page.request.post(BASE + '/api/auth/local/login', {headers: {origin: process.env.AUTH_ORIGIN || BASE}, data: {login: process.env.LOGIN || 'l12-head', password: process.env.PASSWORD || fixturePassword()}});
    if (!login.ok()) throw new Error('login ' + login.status());
    for (const route of ROUTES) {
      await page.goto(BASE + route, {waitUntil: 'domcontentloaded'});
      await page.locator('main').waitFor({state: 'visible', timeout: 15000});
      for (let i = 0; i < 20; i++) {
        const busy = await page.evaluate(() => [...document.querySelectorAll('[aria-busy="true"],.skeleton')].some(e => e.checkVisibility())).catch(() => false);
        if (!busy) break; await page.waitForTimeout(500);
      }
      await page.waitForTimeout(Number(process.env.WAIT || 1500));
      const info = await page.evaluate(() => ({
        height: document.documentElement.scrollHeight,
        tables: [...document.querySelectorAll('main .table-scroll')].filter(e => e.checkVisibility()).map(e => ({id: e.closest('[data-table-id]')?.dataset.tableId, sw: e.scrollWidth, cw: e.clientWidth,
          cols: [...e.querySelectorAll('thead tr:last-child th')].map(th => `${th.textContent.trim().slice(0, 18)}:${Math.round(th.getBoundingClientRect().width)}`).join(' | ')})),
      }));
      console.log(`${theme} ${width} ${route}: height ${info.height}`);
      for (const t of info.tables) console.log(`   ${t.id} ${t.sw}/${t.cw}${t.sw > t.cw + 1 ? ' OVERFLOW' : ''} :: ${t.cols}`);
      let y0 = 0;
      if (process.env.SCROLL_TO) y0 = await page.evaluate(sel => { const e = document.querySelector(sel); return e ? Math.max(0, e.getBoundingClientRect().top + scrollY - 16) : 0; }, process.env.SCROLL_TO);
      for (let i = 0; i < SLICES; i++) {
        const y = y0 + i * height;
        if (y >= info.height) break;
        await page.evaluate(y => scrollTo(0, y), y); await page.waitForTimeout(300);
        await page.screenshot({path: path.join(OUT, `${process.env.PREFIX || ''}${slug(route)}-${width}-${theme}-${i}.png`)});
      }
    }
    await page.close();
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
