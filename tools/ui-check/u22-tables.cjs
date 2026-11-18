// U22: every system source and user tables must show their rows (not a header-only grid).
// env: BASE, AUTH_ORIGIN, LOGIN, PASSWORD, WIDTHS (1440,390), THEMES (light), OUT, TABLES (ids, default: all from /v3/tables)
// Asserts at grid layouts: visible rows >= min(rows, 5); at phone card layouts: cards in view >= min(rows, 2).
const {chromium} = require(process.env.PW);
const fs = require('fs');
const path = require('path');
const BASE = process.env.BASE || 'http://127.0.0.1:13214';
const OUT = process.env.OUT || '/tmp/claude-u22-tables';
const WIDTHS = (process.env.WIDTHS || '1440,390').split(',').map(Number);
const THEMES = (process.env.THEMES || 'light').split(',');
(async () => {
  fs.mkdirSync(OUT, {recursive: true});
  const browser = await chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage']});
  const failures = [];
  for (const theme of THEMES) for (const width of WIDTHS) {
    const height = width < 600 ? 844 : 900;
    const page = await browser.newPage({viewport: {width, height}, locale: 'ru-RU', timezoneId: 'Europe/Moscow', serviceWorkers: 'block', colorScheme: theme, reducedMotion: 'reduce'});
    await page.route('**/api/**', r => ['PATCH', 'PUT', 'DELETE'].includes(r.request().method()) || (r.request().method() === 'POST' && !r.request().url().includes('/auth/local/login')) ? r.fulfill({json: {}}) : r.fallback());
    await page.route('**/api/v3/me', async r => {
      if (r.request().method() !== 'GET') return r.fallback();
      const res = await r.fetch(); let body = await res.json().catch(() => null);
      if (body && body.prefs) body = {...body, prefs: {...body.prefs, theme, help_progress: Object.fromEntries(['shell','home','tables'].flatMap(s => [[s+'-v1','skipped'],[s+'-v2','skipped'],[s+'-v3','skipped']])), onboarding: {...(body.prefs.onboarding || {}), dismissed: true}}};
      await r.fulfill({response: res, json: body});
    });
    const login = await page.request.post(BASE + '/api/auth/local/login', {headers: {origin: process.env.AUTH_ORIGIN || BASE}, data: {login: process.env.LOGIN, password: process.env.PASSWORD}});
    if (!login.ok()) throw new Error('login ' + login.status());
    const list = await (await page.request.get(BASE + '/api/v3/tables')).json();
    const ids = process.env.TABLES ? process.env.TABLES.split(',') : list.items.filter(t => t.source_kind === 'system' || /Снимок|снимок/.test(t.name)).map(t => t.id);
    for (const id of ids) {
      const name = (list.items.find(t => t.id === id) || {}).name || id;
      await page.goto(BASE + '/tables/' + encodeURIComponent(id), {waitUntil: 'domcontentloaded'});
      await page.locator('[data-testid="table-viewport"]').waitFor({state: 'visible', timeout: 20000}).catch(() => {});
      await page.waitForTimeout(2500);
      const info = await page.evaluate(() => {
        const region = document.querySelector('.p26-viewport .canvas-grid');
        const viewport = document.querySelector('.p26-viewport');
        if (region) {
          const canvas = region.querySelector('canvas');
          const rows = Number(region.dataset.rows || 0), rh = Number(region.dataset.rowHeight || 48), hh = Number(region.dataset.headerHeight || 48);
          const h = canvas ? canvas.getBoundingClientRect().height : 0;
          return {kind: 'grid', rows, canvas: Math.round(h), visible: Math.max(0, Math.floor((h - hh) / rh)), label: region.getAttribute('aria-label')};
        }
        const cards = viewport ? [...viewport.querySelectorAll('article')] : [];
        const box = viewport ? viewport.getBoundingClientRect() : {top: 0, bottom: 0};
        return {kind: 'cards', rows: cards.length, canvas: Math.round(box.bottom - box.top), visible: cards.filter(c => { const r = c.getBoundingClientRect(); return r.top < box.bottom && r.bottom > box.top; }).length};
      });
      const need = info.kind === 'grid' ? Math.min(info.rows, 5) : Math.min(info.rows, 2);
      const ok = info.visible >= need;
      console.log(`${ok ? 'ok  ' : 'FAIL'} ${theme} ${width} ${name}: ${info.kind} rows=${info.rows} visible=${info.visible} height=${info.canvas}${info.label ? ' label=«' + info.label + '»' : ''}`);
      if (!ok) failures.push(`${width} ${name}`);
      await page.screenshot({path: path.join(OUT, `table-${id.replace(/[^\w-]+/g, '_')}-${width}-${theme}.png`)});
    }
    await page.close();
  }
  await browser.close();
  if (failures.length) { console.log('FAILURES', failures.join('; ')); process.exitCode = 1; }
})().catch(e => { console.error(e); process.exit(1); });
