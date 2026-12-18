// IR23 screenshots: the «Исследование» tab and the market research report of ideas in the inspector.
// env: BASE, LOGIN, PASSWORD, IDEAS (comma ids), WIDTHS, THEMES, OUT, SLICES, PREFIX, ROUTES (extra routes)
const { fixturePassword } = require('./fixture-password.cjs');
const {chromium} = require(process.env.PW);
const fs = require('fs');
const path = require('path');
const BASE = process.env.BASE || 'http://127.0.0.1:13218';
const OUT = process.env.OUT || '/tmp/claude-ir23/shots';
const IDEAS = (process.env.IDEAS || '').split(',').filter(Boolean);
const ROUTES = (process.env.ROUTES || '/new-products?tab=research').split(',').filter(Boolean);
const WIDTHS = (process.env.WIDTHS || '1440,390').split(',').map(Number);
const THEMES = (process.env.THEMES || 'light').split(',');
const SLICES = Number(process.env.SLICES || 4);
const slug = s => s.replace(/^\//, '').replace(/[^\wа-яё-]+/gi, '-').replace(/-+$/, '').slice(0, 60) || 'home';
async function quiet(page) {
  await page.locator('main').waitFor({state: 'visible', timeout: 15000});
  for (let i = 0; i < 20; i++) {
    const busy = await page.evaluate(() => [...document.querySelectorAll('.skeleton')].some(e => e.checkVisibility())).catch(() => false);
    if (!busy) break; await page.waitForTimeout(500);
  }
  await page.waitForTimeout(Number(process.env.WAIT || 1200));
}
(async () => {
  fs.mkdirSync(OUT, {recursive: true});
  const browser = await chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage']});
  for (const theme of THEMES) for (const width of WIDTHS) {
    const height = width < 600 ? 1400 : 1000;
    const page = await browser.newPage({viewport: {width, height}, locale: 'ru-RU', timezoneId: 'Europe/Moscow', serviceWorkers: 'block', colorScheme: theme, reducedMotion: 'reduce'});
    page.on('pageerror', e => console.log('pageerror', String(e.message).slice(0, 200)));
    await page.route('**/api/v3/me', async r => {
      if (r.request().method() !== 'GET') return r.fallback();
      const res = await r.fetch(); let body = await res.json().catch(() => null);
      if (body && body.prefs) body = {...body, prefs: {...body.prefs, theme, reduced_motion: true, open_tabs: [], help_progress: Object.fromEntries(['shell','home','new-products'].flatMap(s => [[s+'-v1','skipped'],[s+'-v2','skipped'],[s+'-v3','skipped']])), onboarding: {...(body.prefs.onboarding || {}), dismissed: true}}};
      await r.fulfill({response: res, json: body});
    });
    const login = await page.request.post(BASE + '/api/auth/local/login', {headers: {origin: BASE}, data: {login: process.env.LOGIN || 'l12-head', password: process.env.PASSWORD || fixturePassword()}});
    if (!login.ok()) throw new Error('login ' + login.status());
    for (const route of ROUTES) {
      await page.goto(BASE + route, {waitUntil: 'domcontentloaded'});
      await quiet(page);
      const total = await page.evaluate(() => document.documentElement.scrollHeight);
      for (let i = 0; i < SLICES && i * height < total; i++) {
        await page.evaluate(y => scrollTo(0, y), i * height); await page.waitForTimeout(250);
        await page.screenshot({path: path.join(OUT, `${process.env.PREFIX || ''}${slug(route)}-${width}-${theme}-${i}.png`)});
      }
    }
    for (const id of IDEAS) {
      await page.goto(BASE + `/new-products?kind=idea&selected=${encodeURIComponent(id)}`, {waitUntil: 'domcontentloaded'});
      await quiet(page);
      await page.locator('[data-ir23-idea]').waitFor({timeout: 15000});
      await page.waitForTimeout(800);
      // The inspector scrolls inside its own panel: slice that scroll container.
      const box = await page.evaluate(() => {
        let el = document.querySelector('[data-ir23-idea]');
        while (el && !(el.scrollHeight > el.clientHeight + 4 && /(auto|scroll)/.test(getComputedStyle(el).overflowY))) el = el.parentElement;
        if (!el) return null;
        el.setAttribute('data-ir23-scroll', '');
        const card = document.querySelector('[data-ir23-idea]').closest('.card, section, article') || document.querySelector('[data-ir23-idea]');
        return {start: Math.max(0, card.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - 16), total: el.scrollHeight, view: el.clientHeight};
      });
      const dialog = page.locator('[role="dialog"]').first();
      const n = box ? Math.min(SLICES * 2, Math.ceil((box.total - box.start) / box.view)) : 1;
      for (let i = 0; i < n; i++) {
        if (box) await page.evaluate(([y]) => { document.querySelector('[data-ir23-scroll]').scrollTop = y; }, [box.start + i * box.view]);
        await page.waitForTimeout(250);
        await (await dialog.count() ? dialog : page).screenshot({path: path.join(OUT, `${process.env.PREFIX || ''}idea-${id.slice(0, 8)}-${width}-${theme}-${i}.png`)});
      }
    }
    await page.close();
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
