// Full visual sweep of the platform: every section and tab × roles × widths × themes.
// Detectors: clipped text, overlapping text, chart (SVG) label collisions, numeric cells not
// right-aligned, horizontal page overflow, near-empty main area, console errors.
//
// Env:
//   BASE            platform origin (default http://127.0.0.1:13110)
//   ROLES           comma list of role keys; for each KEY env KEY_LOGIN and KEY_PASSWORD
//                   (e.g. ROLES=head  HEAD_LOGIN=stand-head HEAD_PASSWORD=...)
//   WIDTHS          default 1440,1920,390
//   THEMES          default light,dark (forced by rewriting /api/v3/me prefs in the browser only)
//   ROUTES          optional comma list; default = discovered from the navigation
//   OUT             output dir (default artifacts/ui-sweep/<timestamp>)
//   MAX_TABS        max tabs per route (default 20)
//   HOVER_LIMIT     max hover candidates per state (default 24)
//   FOCUS_LIMIT     max real Tab presses per state (default 40)
//   REDUCED_MOTION  reduce or no-preference (default no-preference)
//   CHECKS          legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen (all enabled by default)
//   AXE             local axe.min.js to enable WCAG checks in every state
// Output: OUT/defects.json, OUT/summary.txt, OUT/crops/*.png, OUT/pages/*.png
const {chromium} = require(process.env.PW);
const fs = require('fs');
const path = require('path');
const {shadowView} = require('./view-shadow.cjs');
const {layoutRhythm, compareHeading} = require('./layout-rhythm.cjs');
const {blockRules} = require('./block-rules.cjs');
const {tableTextCut} = require('./table-text-cut.cjs');
const {menuOffscreen} = require('./menu-offscreen.cjs');
const headingBaselines = new Map();
const {interactionGeometry, hoverDefects, focusDefects} = require('./interactions.cjs');

const BASE = process.env.BASE || 'http://127.0.0.1:13110';
const ROLES = (process.env.ROLES || 'head').split(',').filter(Boolean);
const WIDTHS = (process.env.WIDTHS || '1440,1920,390').split(',').map(Number);
const THEMES = (process.env.THEMES || 'light,dark').split(',');
const OUT = process.env.OUT || path.join('artifacts', 'ui-sweep', new Date().toISOString().replace(/[:.]/g, '-'));
const MAX_TABS = Number(process.env.MAX_TABS || 20);
const HOVER_LIMIT = Number(process.env.HOVER_LIMIT || 24);
const FOCUS_LIMIT = Number(process.env.FOCUS_LIMIT || 40);
const CHECKS = new Set((process.env.CHECKS || 'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen').split(','));
const coverage = [];
const sessions = new Map();

const slug = s => s.replace(/^\//, '').replace(/[^\wа-яё-]+/gi, '_').slice(0, 60) || 'home';
const defects = [];
const seenKeys = new Map();
let cropN = 0;

async function settle(page) {
  // SSE reconnects make networkidle unreliable; wait on the actual UI instead.
  await page.locator('main').waitFor({state:'visible',timeout:15000});
  await page.waitForTimeout(200);
  // Wait until skeletons disappear (max 8s).
  for (let i = 0; i < 16; i++) {
    const busy = await page.evaluate(() => [...document.querySelectorAll('[aria-busy="true"],.skeleton,.p-skeleton')].some(e => e.checkVisibility({visibilityProperty:true}))).catch(() => false);
    if (!busy) break;
    await page.waitForTimeout(500);
  }
}

// Runs inside the page: returns a list of {type, text, rect, detail, path}.
function detect() {
  const out = [];
  const vw = window.innerWidth;
  // A fixed, opaque footer is the bottom edge of the visible document, just
  // like a scrollport. Text underneath it is outside the current view and can
  // be scrolled into view. Transparent footers and overlaps inside the footer
  // still participate in the overlap check.
  const footers = [...document.querySelectorAll('nav,footer,[role="navigation"],[role="contentinfo"]')].flatMap(el => {
    const cs = getComputedStyle(el), r = el.getBoundingClientRect();
    const alpha = cs.backgroundColor.match(/^rgba\(.+,\s*([\d.]+)\)$/);
    return cs.position === 'fixed' && cs.display !== 'none' && cs.visibility !== 'hidden'
      && cs.opacity === '1' && cs.backgroundColor !== 'transparent' && (!alpha || Number(alpha[1]) === 1)
      && r.width >= innerWidth - 1 && r.bottom >= innerHeight - 1 && r.height > 0 && r.height < innerHeight / 3
      ? [{el, top:r.top, z:Number(cs.zIndex) || 0}] : [];
  });
  const visible = el => {
    if (el.closest('[hidden],[inert]')) return false;
    if (el.checkVisibility && !el.checkVisibility({opacityProperty: true, visibilityProperty: true})) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  };
  // Visible box of an element after clipping by overflow-hidden ancestors (line clamp, scrollers, cards).
  const clipBox = el => {
    let box = {left: -1e9, top: -1e9, right: 1e9, bottom: 1e9};
    for (let e = el; e && e !== document.body; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.overflowX !== 'visible' || cs.overflowY !== 'visible' || cs.webkitLineClamp !== 'none') {
        const a = e.getBoundingClientRect();
        box = {left: Math.max(box.left, a.left), top: Math.max(box.top, a.top), right: Math.min(box.right, a.right), bottom: Math.min(box.bottom, a.bottom)};
      }
    }
    for (const footer of footers) {
      if (footer.el.contains(el)) continue;
      let above = false;
      for (let e = el; e && e !== document.body; e = e.parentElement) {
        const cs = getComputedStyle(e);
        if (cs.position !== 'static' && Number(cs.zIndex) > footer.z) { above = true; break; }
      }
      if (!above) box.bottom = Math.min(box.bottom, footer.top);
    }
    return box;
  };
  const cssPath = el => {
    const parts = [];
    for (let e = el; e && e.nodeType === 1 && parts.length < 5; e = e.parentElement) {
      let p = e.tagName.toLowerCase();
      if (e.id) { p += '#' + e.id; parts.unshift(p); break; }
      const cls = [...e.classList].filter(c => !/^\w{6,}$/.test(c) || c.includes('-')).slice(0, 2);
      if (cls.length) p += '.' + cls.join('.');
      parts.unshift(p);
    }
    return parts.join('>');
  };
  const rectOf = el => { const r = el.getBoundingClientRect(); return {x: Math.round(r.x + scrollX), y: Math.round(r.y + scrollY), w: Math.round(r.width), h: Math.round(r.height)}; };
  const ownText = el => [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('').trim();
  const skip = el => el.closest('[data-qa-ignore],input,textarea,select,option,[contenteditable],svg,canvas,.sr-only,[aria-hidden="true"],[role="tooltip"],.toast,[data-sonner-toast]');

  // 1. Horizontal page overflow.
  const sw = document.documentElement.scrollWidth;
  if (sw > vw + 1) out.push({type: 'page-overflow', text: '', rect: {x: 0, y: 0, w: sw, h: 1}, detail: `scrollWidth ${sw} > ${vw}`, path: 'html'});

  // 2. Clipped text: element whose own text is cut (overflow hidden/ellipsis) with no tooltip.
  const textEls = [...document.querySelectorAll('body *')].filter(el => !skip(el) && ownText(el).length >= 2 && visible(el));
  for (const el of textEls) {
    const cs = getComputedStyle(el);
    const clipsX = el.scrollWidth > el.clientWidth + 1 && (cs.overflowX !== 'visible' || cs.textOverflow === 'ellipsis');
    const clipsY = el.scrollHeight > el.clientHeight + 2 && (cs.overflowY === 'hidden' || cs.overflowY === 'clip');
    if ((clipsX || clipsY) && !el.title && !el.closest('[title]') && !el.getAttribute('aria-label') && el.clientWidth > 0) {
      out.push({type: 'clipped-text', text: ownText(el).slice(0, 80), rect: rectOf(el), detail: `${el.scrollWidth}x${el.scrollHeight} in ${el.clientWidth}x${el.clientHeight}`, path: cssPath(el)});
    }
    // Text wider than its button/tab/chip (squeezed controls).
    if ((/^(BUTTON|A)$/.test(el.tagName) || el.getAttribute('role') === 'tab') && cs.textOverflow !== 'ellipsis') {
      if (el.scrollWidth > el.clientWidth + 2) out.push({type: 'squeezed-control', text: ownText(el).slice(0, 60), rect: rectOf(el), detail: `${el.scrollWidth} > ${el.clientWidth}`, path: cssPath(el)});
    }
  }

  // 3. Overlapping text boxes (not ancestor/descendant, not inside the same inline run).
  // Fixed chrome (tab bar, toasts) overlays scrolled content by design: skip text inside it.
  const inFixed = el => { for (let e = el; e && e !== document.body; e = e.parentElement) if (getComputedStyle(e).position === 'fixed') return true; return false; };
  const stickyOf = el => { for (let e = el; e && e !== document.body; e = e.parentElement) if (getComputedStyle(e).position === 'sticky') return e; return null; };
  const boxes = textEls.filter(el => !el.closest('[role="dialog"],[data-radix-popper-content-wrapper]') && !inFixed(el))
    .map(el => {
      const range = document.createRange(); range.selectNodeContents(el);
      const c = clipBox(el);
      const rects = [...range.getClientRects()].map(r => ({left: Math.max(r.left, c.left), top: Math.max(r.top, c.top), right: Math.min(r.right, c.right), bottom: Math.min(r.bottom, c.bottom)}))
        .map(r => ({...r, width: r.right - r.left, height: r.bottom - r.top})).filter(r => r.width > 2 && r.height > 2);
      return {el, rects};
    }).filter(b => b.rects.length);
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i], b = boxes[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      // A sticky column or header covers content scrolled underneath it by design;
      // overlaps between two elements of the same sticky area are still checked.
      if (stickyOf(a.el) !== stickyOf(b.el)) continue;
      let hit = null;
      for (const r1 of a.rects) for (const r2 of b.rects) {
        const ix = Math.min(r1.right, r2.right) - Math.max(r1.left, r2.left);
        const iy = Math.min(r1.bottom, r2.bottom) - Math.max(r1.top, r2.top);
        if (ix > 3 && iy > 3 && ix * iy > 0.2 * Math.min(r1.width * r1.height, r2.width * r2.height)) { hit = {r1, r2}; break; }
      }
      if (hit) out.push({type: 'text-overlap', text: `${ownText(a.el).slice(0, 40)} ⟂ ${ownText(b.el).slice(0, 40)}`, rect: rectOf(a.el), detail: '', path: cssPath(a.el) + ' | ' + cssPath(b.el)});
      if (out.length > 400) break;
    }
  }

  // 4. Chart label collisions (ECharts SVG renderer: <text> nodes inside each chart svg).
  for (const svg of document.querySelectorAll('svg')) {
    if (!visible(svg) || svg.getBoundingClientRect().width < 120) continue;
    const texts = [...svg.querySelectorAll('text')].filter(t => t.textContent.trim() && t.getAttribute('opacity') !== '0' && t.getBBox().width > 0)
      .map(t => ({t, r: t.getBoundingClientRect()})).filter(x => x.r.width > 1);
    const svgRect = svg.getBoundingClientRect();
    for (let i = 0; i < texts.length; i++) {
      const a = texts[i].r;
      if (a.left < svgRect.left - 2 || a.right > svgRect.right + 2) out.push({type: 'chart-label-clipped', text: texts[i].t.textContent.trim().slice(0, 40), rect: rectOf(texts[i].t), detail: 'label outside chart', path: cssPath(svg)});
      for (let j = i + 1; j < texts.length; j++) {
        const b = texts[j].r;
        const ix = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const iy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (ix > 2 && iy > 2) out.push({type: 'chart-label-overlap', text: `${texts[i].t.textContent.trim().slice(0, 30)} ⟂ ${texts[j].t.textContent.trim().slice(0, 30)}`, rect: rectOf(texts[i].t), detail: '', path: cssPath(svg)});
      }
    }
  }

  // 5. Numeric cells not right-aligned (tables and grids).
  const num = /^[−\-+]?\s?\d[\d\s  ]*([,.]\d+)?\s?(₽|%|шт\.?|тыс\.?|млн)?$/;
  const cells = [...document.querySelectorAll('td,[role="gridcell"],[role="cell"]')].filter(visible).slice(0, 3000);
  // Codes (articles, SKU, 1C ids) are identifiers, not quantities: a bare digit run of 6+ without
  // grouping, or a cell under an Артикул/Код/SKU/ID header, is left-aligned text by design.
  const header = c => { const t = c.closest('table'); const i = c.cellIndex; const h = t && i >= 0 ? t.querySelectorAll('thead th')[i] : null; return h ? h.textContent : ''; };
  const code = c => /^\d{6,}$/.test(c.textContent.trim()) || /артикул|код|sku|id\b|штрихкод|barcode/i.test(header(c));
  const leftNum = cells.filter(c => num.test(c.textContent.trim()) && c.textContent.trim().length > 1 && !code(c) && !['right', 'end'].includes(getComputedStyle(c).textAlign) && getComputedStyle(c).justifyContent !== 'flex-end');
  if (leftNum.length >= 3) out.push({type: 'numeric-not-right', text: leftNum.slice(0, 3).map(c => c.textContent.trim()).join(' | '), rect: rectOf(leftNum[0]), detail: `${leftNum.length} cells`, path: cssPath(leftNum[0])});

  // 6. Near-empty main area (no data, no empty state explanation).
  const main = document.querySelector('main') || document.body;
  const words = (main.innerText || '').split(/\s+/).filter(Boolean).length;
  // A short screen is fine when it explains itself and offers a way forward (an explained empty state).
  const explained = [...main.querySelectorAll('[role="status"],.empty,[class*="empty"],[data-empty]')].some(visible)
    && [...main.querySelectorAll('button,a[href]')].some(visible);
  const populated = [...main.querySelectorAll('[role="listitem"],ul>li,ol>li,tbody>tr:not([aria-hidden])')]
    .some(el => visible(el) && el.textContent.trim().length >= 3 && el.querySelector('button,a[href]'));
  if (words < 8 || (words < 25 && !explained && !populated)) out.push({type: 'near-empty', text: (main.innerText || '').slice(0, 120), rect: rectOf(main), detail: `${words} words${explained ? ', explained' : ''}`, path: 'main'});
  return out;
}

async function crop(page, rect, name) {
  if (await page.locator('input[type="password"]:visible').count()) return null;
  const pad = 70;
  const w = Math.min(Math.max(rect.w + 2 * pad, 420), 1600), h = Math.min(Math.max(rect.h + 2 * pad, 180), 900);
  const clip = {x: Math.max(0, rect.x + rect.w / 2 - w / 2), y: Math.max(0, rect.y + rect.h / 2 - h / 2), width: w, height: h};
  const file = path.join('crops', `${String(++cropN).padStart(4, '0')}-${name}.png`);
  try { await page.screenshot({path: path.join(OUT, file), clip, fullPage: true}); return file; } catch { return null; }
}

const launch = () => chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage', ...(process.env.JS_HEAP_MB ? [`--js-flags=--max-old-space-size=${Number(process.env.JS_HEAP_MB)}`] : [])]});
let browser = null;
if (require.main === module) for (const signal of ['SIGINT', 'SIGTERM']) process.once(signal, async () => {
  await browser?.close().catch(() => {});
  process.exit(signal === 'SIGINT' ? 130 : 143);
});

async function sweepRole(role, onState, routesForRole) {
  for (const theme of THEMES) {
    for (const width of WIDTHS) {
      for (let attempt = 1; ; attempt++) {
        try {
          if (!browser || !browser.isConnected()) browser = await launch();
          await sweepCombo(role, theme, width, onState, routesForRole);
          break;
        } catch (e) {
          process.stdout.write(`! ${role} ${theme} ${width} attempt ${attempt}: ${String(e.message || e).split('\n')[0]}\n`);
          try { await browser?.close(); } catch {}
          browser = null;
          if (attempt >= 3) { defects.push({type: 'sweep-error', text: String(e.message || e).slice(0, 200), role, theme, width, route: '', tab: ''}); break; }
        }
      }
      writeResults();
    }
  }
}

async function sweepCombo(role, theme, width, onState, routesForRole) {
  const login = process.env[role.toUpperCase() + '_LOGIN'], password = process.env[role.toUpperCase() + '_PASSWORD'];
  {
    {
      const page = await browser.newPage({viewport: {width, height: 900}, locale: 'ru-RU', timezoneId: 'Europe/Moscow', serviceWorkers:'block', colorScheme: theme === 'dark' ? 'dark' : 'light', reducedMotion: process.env.REDUCED_MOTION || 'no-preference'});
      const errors = [];
      let unauthorized = false;
      page.on('pageerror', e => errors.push(String(e.message).slice(0, 200)));
      page.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0, 200)); });
      page.on('response', response => {
        if (response.status() === 401 && new URL(response.url()).pathname === '/api/v3/me') unauthorized = true;
        if (response.status() >= 400 && new URL(response.url()).pathname.startsWith('/api/'))
          errors.push(`${response.request().method()} ${new URL(response.url()).pathname}: ${response.status()}`);
      });
      // The sweep only reads the stand. Keep external images/telemetry and saved
      // preferences, collection queues and AI tasks out of a visual inspection.
      await page.route('**/*', async r => {
        const req = r.request(), url = new URL(req.url());
        if (!['127.0.0.1', '127.0.0.2', 'localhost', new URL(BASE).hostname].includes(url.hostname) && !['data:', 'blob:'].includes(url.protocol)) {
          // A transparent local image keeps the inspection offline without
          // generating ERR_FAILED console noise for every marketplace photo.
          if (req.resourceType() === 'image') return r.fulfill({contentType:'image/svg+xml', body:'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'});
          return r.abort();
        }
        if (url.pathname === '/api/v3/events') return r.fulfill({contentType:'text/event-stream', body:': visual sweep\n\n'});
        if (['PATCH','POST'].includes(req.method()) && /\/tables\/[^/]+\/views/.test(url.pathname)) {
          const shadow = shadowView(req.method(), url.pathname, req.postDataJSON());
          if (shadow) return r.fulfill({json:shadow});
        }
        if (['PATCH', 'PUT', 'DELETE'].includes(req.method()) || (req.method() === 'POST' && !['/api/auth/local/login', '/api/v3/reports/query', '/api/v3/reports/chart-guidance'].includes(url.pathname))) return r.fulfill({json:{}});
        if (req.method() === 'POST') return r.fulfill({response: await r.fetch({headers:{...req.headers(), origin:process.env.AUTH_ORIGIN || BASE}})});
        return r.continue();
      });
      // Force the theme without touching saved preferences on the server.
      await page.route('**/api/v3/me', async r => {
        if (r.request().method() !== 'GET') return r.fallback();
        let res;
        try { res = await r.fetch(); } catch { return r.fulfill({status:502, json:{detail:'Stand API unavailable'}}); }
        let body = await res.json().catch(() => null);
        if (body && body.prefs) body = {...body, prefs: {...body.prefs, theme, ...(process.env.DENSITY ? {density: process.env.DENSITY} : {}), reduced_motion: process.env.REDUCED_MOTION === 'reduce', open_tabs: [], help_progress: Object.fromEntries(['shell','home','products','tasks','sales','reports','tables','supply','finance','team','factory','editor','settings','feedback','autopilot','new-products','insights'].map(s => [s+'-v1','skipped'])), onboarding: {...(body.prefs.onboarding || {}), dismissed: true}}};
        await r.fulfill({response: res, json: body});
      });
      async function signIn() {
        const resp = await page.request.post(BASE + '/api/auth/local/login', {headers: {origin: process.env.AUTH_ORIGIN || BASE}, data: {login, password}});
        if (!resp.ok()) throw new Error(`login ${role}: ${resp.status()}`);
        sessions.set(role, await page.context().cookies());
        unauthorized = false;
      }
      if (sessions.has(role)) await page.context().addCookies(sessions.get(role));
      else await signIn();
      async function authenticated() {
        const response = await page.request.get(BASE + '/api/v3/me');
        return response.status() !== 401;
      }
      async function restoreSession(route) {
        if (await authenticated() && !unauthorized) return;
        process.stdout.write(`! refreshing expired/revoked stand session: ${role}\n`);
        await signIn();
        await page.goto(BASE + route, {waitUntil:'domcontentloaded'});
        await settle(page);
        if (!await authenticated() || unauthorized) throw new Error(`stand session ${role} is not available after reauthentication`);
        errors.length = 0;
      }
      await page.goto(BASE + '/', {waitUntil:'domcontentloaded'}); await settle(page);
      await restoreSession('/');
      let routes = (process.env.ROUTES || '').split(',').filter(Boolean);
      if (!routes.length) {
        routes = await page.evaluate(() => [...new Set([...document.querySelectorAll('nav a[href^="/"],.sidebar a[href^="/"]')].map(a => a.getAttribute('href')).filter(h => !/[?#]/.test(h)))]);
        if (!routes.length) routes = ['/'];
        // Help is opened by a footer button rather than a navigation anchor.
        if (!routes.includes('/help')) routes.push('/help');
        // SectionTabs hides secondary groups behind menus on desktop. Enumerate
        // their canonical addresses too, so role/width cannot reduce coverage.
        const source = fs.readFileSync(path.join(__dirname, '../../apps/platform/src/experience/section-routing.ts'), 'utf8').split('} as const;')[0];
        const sections = Object.fromEntries([...source.matchAll(/(?:\b([\w-]+)|"([\w-]+)"):\s*\[([\s\S]*?)\]/g)].map(m => ['/'+(m[1] || m[2]), [...m[3].matchAll(/"([\w-]+)"/g)].map(t => t[1])]));
        routes = routes.flatMap(route => sections[route]?.length ? sections[route].map(tab => `${route}?tab=${tab}`) : [route]);
        // Inspect a product, its data form and an open table as well as registries.
        if (routes.some(route => route.split('?')[0] === '/products')) {
          const response = await page.request.get(BASE + '/api/v3/products?limit=1');
          if (response.ok()) {
            const item = (await response.json()).items?.[0];
            if (item) routes.push(`/products/${encodeURIComponent(item.id)}?tab=overview`, `/products/${encodeURIComponent(item.id)}?tab=data`);
          }
        }
        if (routes.some(route => route.split('?')[0] === '/tables')) {
          const response = await page.request.get(BASE + '/api/v3/tables');
          if (response.ok()) {
            const item = (await response.json()).items?.[0];
            if (item) routes.push(`/tables/${encodeURIComponent(item.id)}`);
          }
        }
      }
      for (const route of routesForRole?.(role, routes) ?? routes) {
        try { await page.goto(BASE + route, {timeout: 45000, waitUntil:'domcontentloaded'}); } catch (e) { if (!browser.isConnected() || page.isClosed()) throw e; defects.push({type: 'navigation-error', text: String(e.message).split('\n')[0].slice(0, 160), role, theme, width, route, tab: ''}); continue; }
        try {
          await settle(page);
          await restoreSession(route);
        } catch (error) {
          if (!browser.isConnected() || page.isClosed()) throw error;
          const detail = [String(error.message || error).split('\n')[0], ...errors.splice(0)].join(' | ').slice(0,500);
          defects.push({type:'render-error',text:detail,role,theme,width,route,tab:''});
          coverage.push({role,theme,width,route,tab:'',checks:[...CHECKS],defects:1,failed:true});
          process.stdout.write(`! ${role} ${theme} ${width} ${route}: render-error\n`);
          writeResults();
          continue;
        }
        const tabSelector = route.includes('?tab=') ? 'main .p6-tabs button,main [role="tabpanel"] [role="tab"]' : 'main [role="tab"],main .p6-tabs button';
        const tabs = await page.locator(tabSelector).evaluateAll(els => els.map((t, i) => ({i, name: t.textContent.trim().slice(0, 40), visible:t.checkVisibility({visibilityProperty:true})})).filter(t => t.name && t.visible));
        const states = [{i: -1, name: ''}, ...tabs.slice(0, MAX_TABS)];
        for (const tab of states) {
          const started = Date.now();
          if (tab.i >= 0) {
            const t = page.locator(tabSelector).nth(tab.i);
            if (await t.getAttribute('aria-selected') === 'true' && tab.i !== 0) { /* already active */ }
            await t.click({timeout: 3000}).catch(() => {});
            try { await settle(page); } catch (error) {
              if (!browser.isConnected() || page.isClosed()) throw error;
              const detail = [String(error.message || error).split('\n')[0], ...errors.splice(0)].join(' | ').slice(0,500);
              defects.push({type:'render-error',text:detail,role,theme,width,route,tab:tab.name});
              coverage.push({role,theme,width,route,tab:tab.name,checks:[...CHECKS],defects:1,failed:true});
              writeResults();
              break;
            }
          }
          await page.evaluate(async () => { const height = document.documentElement.scrollHeight; for (let y = 0; y < height; y += 900) { scrollTo(0, y); await new Promise(r => setTimeout(r, 16)); } scrollTo(0, 0); });
          await onState?.({page, role, theme, width, route, tab: tab.name});
          const found = CHECKS.has('legacy') ? await page.evaluate(detect).catch(e => [{type: 'detector-error', text: String(e).slice(0, 120), rect: {x: 0, y: 0, w: 10, h: 10}, detail: '', path: ''}]) : [];
          const actualTheme = await page.evaluate(() => document.documentElement.dataset.theme);
          if (actualTheme !== theme) found.push({type:'theme-mismatch',text:`Expected ${theme}, got ${actualTheme}`,rect:{x:0,y:0,w:10,h:10},detail:'',path:'html'});
          if (CHECKS.has('layout-rhythm')) {
            const rhythm = await page.evaluate(layoutRhythm);
            found.push(...rhythm.defects);
            // Compare section headings, excluding object pages and open dialogs.
            if (rhythm.heading && new URL(route, BASE).pathname.split('/').filter(Boolean).length <= 1) {
              const key = `${role}:${theme}:${width}`;
              const baseline = headingBaselines.get(key);
              found.push(...compareHeading(rhythm.heading, baseline));
              if (!baseline) headingBaselines.set(key, rhythm.heading);
            }
          }
          // H17 block rules (docs/platform/design/block-rules.md §9).
          if (CHECKS.has('block-rules')) found.push(...await page.evaluate(blockRules));
          // H18 readable tables and popover menus inside the viewport.
          if (CHECKS.has('table-text-cut')) found.push(...await page.evaluate(tableTextCut));
          if (CHECKS.has('menu-offscreen')) found.push(...await menuOffscreen(page));
          if (CHECKS.has('content')) found.push(...await page.evaluate(interactionGeometry));
          const onDefect = d => crop(page, d.rect, slug(`${route}-${d.type}`));
          if (CHECKS.has('hover')) found.push(...await hoverDefects(page, {limit:HOVER_LIMIT, onDefect}));
          if (CHECKS.has('focus')) found.push(...await focusDefects(page, {limit:FOCUS_LIMIT, onDefect}));
          if (process.env.AXE && CHECKS.has('axe')) {
            // evaluate (CDP), not addScriptTag: the stand CSP forbids inline scripts.
            if (!await page.evaluate(() => !!window.axe)) await page.evaluate(fs.readFileSync(process.env.AXE, 'utf8'));
            const violations = await page.evaluate(async () => (await axe.run(document, {runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v => ({type:'axe', text:v.id, detail:JSON.stringify(v.nodes.map(n => n.target)), path:v.nodes[0]?.target.join(' '), rect:{x:0,y:0,w:10,h:10}})));
            found.push(...violations);
          }
          // Never capture or count a sign-in form as a screen under inspection.
          if (unauthorized || await page.locator('.auth-page input[type="password"]:visible').count()) throw new Error(`stand session ${role} expired during ${route}; retrying combo`);
          const consoleErrors = errors.splice(0).join(' || ').slice(0, 300);
          const defectCount = found.length + (consoleErrors ? 1 : 0);
          coverage.push({role,theme,width,route,tab:tab.name,checks:[...CHECKS],defects:defectCount});
          const where = `${role} ${theme} ${width} ${route}${tab.name ? ' › ' + tab.name : ''}`;
          const pageFile = path.join('pages', `${slug(role + '-' + theme + '-' + width + route + (tab.name ? '-' + tab.name : ''))}.png`);
          if (found.length && !await page.locator('input[type="password"]:visible').count()) await page.screenshot({path: path.join(OUT, pageFile)}).catch(() => {});
          for (const d of found.slice(0, 60)) {
            const key = [role, theme, width, route, tab.name, d.type, d.path, d.text].join('|');
            if (seenKeys.has(key)) { seenKeys.set(key, seenKeys.get(key) + 1); continue; }
            seenKeys.set(key, 1);
            const file = d.crop || await crop(page, d.rect, slug(`${route}-${d.type}`));
            defects.push({...d, role, theme, width, route, tab: tab.name, crop: file, page: pageFile});
          }
          if (consoleErrors) { defects.push({type: 'console-error', text: consoleErrors, role, theme, width, route, tab: tab.name}); }
          process.stdout.write(`${where}: ${defectCount} (${Date.now()-started}ms)\n`);
          writeResults();
        }
      }
      await page.close();
    }
  }
}

function writeResults() {
  fs.writeFileSync(path.join(OUT, 'defects.json'), JSON.stringify(defects, null, 1));
  fs.writeFileSync(path.join(OUT, 'coverage.json'), JSON.stringify(coverage, null, 1));
}

async function main({onState, afterSweep, routesForRole} = {}) {
  fs.mkdirSync(path.join(OUT, 'crops'), {recursive: true});
  fs.mkdirSync(path.join(OUT, 'pages'), {recursive: true});
  try {
    for (const role of ROLES) await sweepRole(role, onState, routesForRole);
    await afterSweep?.(browser);
  } finally {
    if (browser) await browser.close().catch(() => {});
  }
  writeResults();
  const byType = {}, byRoute = {};
  for (const d of defects) { byType[d.type] = (byType[d.type] || 0) + 1; const k = d.route + (d.tab ? ' › ' + d.tab : ''); byRoute[k] = (byRoute[k] || 0) + 1; }
  const summary = [`defects: ${defects.length}`, 'by type:', ...Object.entries(byType).sort((a, b) => b[1] - a[1]).map(([k, v]) => `  ${k}: ${v}`),
    'by screen:', ...Object.entries(byRoute).sort((a, b) => b[1] - a[1]).map(([k, v]) => `  ${k}: ${v}`)].join('\n');
  fs.writeFileSync(path.join(OUT, 'summary.txt'), summary);
  console.log(summary);
}
if (require.main === module) main().catch(e => { console.error(e); process.exit(1); });
module.exports = {detect, main};
