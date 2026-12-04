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
//   MENU_LIMIT      max distinct menus to open per state (default 40)
//   PARALLEL_CONTEXTS run isolated role/theme contexts in the same Chromium (default 1)
//   REDUCED_MOTION  reduce or no-preference (default no-preference)
//   CHECKS          legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,empty-fields (default); add v20 for the V20 readability detectors
//   AXE             local axe.min.js to enable WCAG checks in every state
// Output: OUT/defects.json, OUT/summary.txt, OUT/crops/*.png, OUT/pages/*.png
const {chromium} = require(process.env.PW);
const fs = require('fs');
const path = require('path');
const {shadowView, explainUsingShadowView} = require('./view-shadow.cjs');
const {layoutRhythm, compareHeading} = require('./layout-rhythm.cjs');
const {blockRules} = require('./block-rules.cjs');
const {tableTextCut} = require('./table-text-cut.cjs');
const {menuOffscreen} = require('./menu-offscreen.cjs');
const {visualReadability} = require('./v20.cjs');
const {auditRoutes} = require('./v20-routes.cjs');
const {inspectOpenElements} = require('./v20-interactions.cjs');
const {emptyFields} = require('./empty-fields.cjs');
const {emptyTable} = require('./empty-table.cjs');
const headingBaselines = new Map();
const {interactionGeometry, hoverDefects, focusDefects} = require('./interactions.cjs');

const BASE = process.env.BASE || 'http://127.0.0.1:13110';
const BASE_ORIGIN = new URL(BASE).origin;
const ENTRY_ROUTE = process.env.SWEEP_ENTRY_ROUTE || '/';
// On a disposable local stand the native SSE keeps connection status realistic.
const REAL_LOCAL_EVENTS = process.env.SWEEP_LOCAL_EVENTS === '1' &&
  ['127.0.0.1', 'localhost', '[::1]'].includes(new URL(BASE).hostname);
const ROLES = (process.env.ROLES || 'head').split(',').filter(Boolean);
const WIDTHS = (process.env.WIDTHS || '1440,1920,390').split(',').map(Number);
const THEMES = (process.env.THEMES || 'light,dark').split(',');
const OUT = process.env.OUT || path.join('artifacts', 'ui-sweep', new Date().toISOString().replace(/[:.]/g, '-'));
const MAX_TABS = Number(process.env.MAX_TABS || 20);
const HOVER_LIMIT = Number(process.env.HOVER_LIMIT || 24);
const FOCUS_LIMIT = Number(process.env.FOCUS_LIMIT || 40);
const MENU_LIMIT = Number(process.env.MENU_LIMIT || 40);
const PARALLEL_CONTEXTS = Math.max(1, Number(process.env.PARALLEL_CONTEXTS) || 1);
const CHECKS = new Set((process.env.CHECKS || 'legacy,content,hover,focus,axe,layout-rhythm,block-rules,table-text-cut,menu-offscreen,empty-fields').split(','));
const V20 = CHECKS.has('v20');
const CONSOLE_ONLY = CHECKS.size === 1 && CHECKS.has('console');
const SAMPLE_EVIDENCE = process.env.EVIDENCE === 'sample';
const NO_EVIDENCE = process.env.EVIDENCE === 'none';
const ALL_PAGES = process.env.PAGES === 'all';
const NO_PAGES = process.env.PAGES === 'none';
const sampleKeys = new Set();
const OPEN_LIMIT = Number(process.env.OPEN_LIMIT || 0);
const OPEN_ROUTE_PATTERN = process.env.OPEN_ROUTE_PATTERN && new RegExp(process.env.OPEN_ROUTE_PATTERN);
const PROBE_ROUTE_PATTERN = process.env.PROBE_ROUTE_PATTERN && new RegExp(process.env.PROBE_ROUTE_PATTERN);
const SPA_NAVIGATION = process.env.SPA_NAVIGATION === '1';
const MATRIX = process.env.MATRIX === '1';
const BASIC_WIDTHS = (process.env.BASIC_WIDTHS || '').split(',').filter(Boolean).map(Number);
const PAGE_SHOT_WIDTHS = (process.env.PAGE_SHOT_WIDTHS || '').split(',').filter(Boolean).map(Number);
const interactions = [];
const openSampleKeys = new Set();
const coverage = [];
const completeRoutes = new Set();
const sessions = new Map();
const signingIn = new Map();
const {isReadOnlyPost} = require('./read-only.cjs');

const slug = s => s.replace(/^\//, '').replace(/[^\wа-яё-]+/gi, '_').slice(0, 60) || 'home';
const defects = [];
const seenKeys = new Map();
let cropN = 0;

async function settle(page) {
  // SSE reconnects make networkidle unreliable; wait on the actual UI instead.
  await page.locator('main').waitFor({state:'visible',timeout:15000});
  await page.waitForTimeout(SPA_NAVIGATION ? 110 : 200);
  if (SPA_NAVIGATION) {
    await page.waitForFunction(() => ![...document.querySelectorAll('[aria-busy="true"],.skeleton,.p-skeleton')]
      .some(el => el.checkVisibility({visibilityProperty:true})), { }, {polling:100,timeout:8000}).catch(() => {});
    return;
  }
  // Wait until skeletons disappear (max 8s).
  for (let i = 0; i < 16; i++) {
    const busy = await page.evaluate(() => [...document.querySelectorAll('[aria-busy="true"],.skeleton,.p-skeleton')].some(e => e.checkVisibility({visibilityProperty:true}))).catch(() => false);
    if (!busy) break;
    await page.waitForTimeout(500);
  }
}

async function navigate(page, route, useSpa) {
  if (!useSpa) return page.goto(BASE + route, {timeout:45000, waitUntil:'domcontentloaded'});
  await page.evaluate(address => {
    history.pushState(null, '', address);
    scrollTo(0, 0);
  }, route);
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
  // clipBox handles opaque fixed footers without discarding their own labels.
  const stickyOf = el => { for (let e = el; e && e !== document.body; e = e.parentElement) if (getComputedStyle(e).position === 'sticky') return e; return null; };
  const boxes = textEls.filter(el => !el.closest('[role="dialog"],[data-radix-popper-content-wrapper]'))
    .map(el => {
      const range = document.createRange(); range.selectNodeContents(el);
      const c = clipBox(el);
      const rects = [...range.getClientRects()].map(r => ({left: Math.max(r.left, c.left), top: Math.max(r.top, c.top), right: Math.min(r.right, c.right), bottom: Math.min(r.bottom, c.bottom)}))
        .map(r => ({...r, width: r.right - r.left, height: r.bottom - r.top})).filter(r => r.width > 2 && r.height > 2);
      return {el, rects, sticky: stickyOf(el), top: Math.min(...rects.map(r => r.top)), bottom: Math.max(...rects.map(r => r.bottom))};
    }).filter(b => b.rects.length).sort((a, b) => a.top - b.top);
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i], b = boxes[j];
      if (b.top >= a.bottom - 3) break;
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      // A sticky column or header covers content scrolled underneath it by design;
      // overlaps between two elements of the same sticky area are still checked.
      if (a.sticky !== b.sticky) continue;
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
  const header = cell => {
    const table = cell.closest('table');
    if (!table?.tHead) return '';
    const column = cell.dataset.column;
    const headers = Array.from(table.tHead.rows).at(-1)?.cells;
    if (!headers) return '';
    const named = column && Array.from(headers).find(item => item.dataset.column === column);
    return (named || headers[cell.cellIndex])?.textContent ?? '';
  };
  const code = c => /^\d{6,}$/.test(c.textContent.trim()) || /артикул|код|sku|id\b|штрихкод|barcode/i.test(header(c));
  const leftNum = cells.filter(c => num.test(c.textContent.trim()) && c.textContent.trim().length > 1 && !code(c) && !['right', 'end'].includes(getComputedStyle(c).textAlign) && getComputedStyle(c).justifyContent !== 'flex-end');
  if (leftNum.length >= 3) out.push({type: 'numeric-not-right', text: leftNum.slice(0, 3).map(c => c.textContent.trim()).join(' | '), rect: rectOf(leftNum[0]), detail: `${leftNum.length} cells`, path: cssPath(leftNum[0])});

  // 6. Near-empty main area (no data, no empty state explanation).
  const main = document.querySelector('main') || document.body;
  const words = (main.innerText || '').split(/\s+/).filter(Boolean).length;
  // A read-only empty state can explain what is missing without offering a write action.
  const reason = [...main.querySelectorAll('.empty > p,[data-empty]')].some(el =>
    visible(el) && el.textContent.trim() && !/^нет данных[.!]?$/iu.test(el.textContent.trim())) ||
    [...main.querySelectorAll('.card p')].some(el =>
      visible(el) && /^нет данных[.!]\s+\p{L}/iu.test(el.textContent.trim()));
  const explained = reason || [...main.querySelectorAll('[role="status"],.empty,[class*="empty"],[data-empty]')].some(visible)
    && [...main.querySelectorAll('button,a[href]')].some(visible);
  const populated = [...main.querySelectorAll('[role="listitem"],ul>li,ol>li,tbody>tr:not([aria-hidden])')]
    .some(el => visible(el) && el.textContent.trim().length >= 3 && el.querySelector('button,a[href]'));
  if (!explained && (words < 8 || (words < 25 && !populated))) out.push({type: 'near-empty', text: (main.innerText || '').slice(0, 120), rect: rectOf(main), detail: `${words} words`, path: 'main'});
  return out;
}

async function crop(page, rect, name) {
  if (await page.locator('input[type="password"]:visible').count()) return null;
  if (SAMPLE_EVIDENCE) {
    const prior = await page.evaluate(({x,y}) => {
      const prior = {x:scrollX,y:scrollY};
      if (y < scrollY || y > scrollY + innerHeight - 30)
        scrollTo({left:x,top:Math.max(0, y - innerHeight / 3),behavior:'instant'});
      return prior;
    }, rect);
    const file = path.join('crops', `${String(++cropN).padStart(4, '0')}-${name}.png`);
    try {
      await page.screenshot({path:path.join(OUT, file), mask:[page.locator('[data-sensitive]')]});
      return file;
    } catch { return null; }
    finally { await page.evaluate(({x,y}) => scrollTo({left:x,top:y,behavior:'instant'}), prior).catch(() => {}); }
  }
  const pad = 70;
  const w = Math.min(Math.max(rect.w + 2 * pad, 420), 1600), h = Math.min(Math.max(rect.h + 2 * pad, 180), 900);
  const clip = {x: Math.max(0, rect.x + rect.w / 2 - w / 2), y: Math.max(0, rect.y + rect.h / 2 - h / 2), width: w, height: h};
  const file = path.join('crops', `${String(++cropN).padStart(4, '0')}-${name}.png`);
  try { await page.screenshot({path: path.join(OUT, file), clip, fullPage: true}); return file; } catch { return null; }
}

async function evidence(page, defect, name, sample) {
  if (NO_EVIDENCE) return null;
  if (!SAMPLE_EVIDENCE) return crop(page, defect.rect, name);
  const key = [sample.theme, sample.width, defect.type, defect.path].join('|');
  if (sampleKeys.has(key) || sampleKeys.size >= 450) return null;
  const scroller = Object.hasOwn(defect, 'scrollEnd') ?
    page.locator(defect.scrollEnd || 'html').filter({visible:true}).first() : null;
  let scrollTop = null;
  try {
    if (scroller && await scroller.count()) {
      scrollTop = await scroller.evaluate(el => {
        const previous = el.scrollTop;
        el.scrollTo({top:el.scrollHeight,behavior:'instant'});
        return previous;
      });
    }
    const file = await crop(page, defect.rect, name);
    if (file) sampleKeys.add(key);
    return file;
  } finally {
    if (scrollTop !== null) await scroller.evaluate((el, top) => el.scrollTo({top,behavior:'instant'}), scrollTop).catch(() => {});
  }
}

async function openEvidence(page, record, where) {
  if (NO_PAGES) return null;
  const key = [where.route.replace(/([?&]task=).*$/, '$1:task'), where.theme, where.width, record.kind, record.shape].join('|');
  if (openSampleKeys.has(key) || openSampleKeys.size >= 380) return null;
  if (await page.locator('input[type="password"]:visible').count()) return null;
  const file = path.join('pages', `open-${String(openSampleKeys.size + 1).padStart(4, '0')}-${slug(where.route)}.png`);
  try {
    await page.screenshot({path:path.join(OUT, file), mask:[page.locator('[data-sensitive]')]});
    openSampleKeys.add(key);
    return file;
  } catch { return null; }
}

const launch = () => chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage', ...(process.env.JS_HEAP_MB ? [`--js-flags=--max-old-space-size=${Number(process.env.JS_HEAP_MB)}`] : [])]});
let browser = null;
if (require.main === module) for (const signal of ['SIGINT', 'SIGTERM']) process.once(signal, async () => {
  await browser?.close().catch(() => {});
  process.exit(signal === 'SIGINT' ? 130 : 143);
});

async function sweepRole(role, onState, routesForRole, preparePage, themes = THEMES) {
  for (const theme of themes) {
    for (const widths of MATRIX ? [WIDTHS] : WIDTHS.map(width => [width])) {
      for (let attempt = 1; ; attempt++) {
        try {
          if (PARALLEL_CONTEXTS === 1 && (!browser || !browser.isConnected())) browser = await launch();
          await sweepCombo(role, theme, widths, onState, routesForRole, preparePage);
          break;
        } catch (e) {
          process.stdout.write(`! ${role} ${theme} ${widths.join(',')} attempt ${attempt}: ${String(e.message || e).split('\n')[0]}\n`);
          if (PARALLEL_CONTEXTS === 1) {
            try { await browser?.close(); } catch {}
            browser = null;
          }
          if (attempt >= 3 || /login .*: (401|429)$/.test(String(e.message))) { defects.push({type: 'sweep-error', text: String(e.message || e).slice(0, 200), role, theme, width:widths[0], route: '', tab: ''}); break; }
        }
      }
      writeResults();
    }
  }
}

async function sweepCombo(role, theme, widths, onState, routesForRole, preparePage) {
  const login = process.env[role.toUpperCase() + '_LOGIN'], password = process.env[role.toUpperCase() + '_PASSWORD'];
  const [firstWidth] = widths;
  const checkedShell = new Map(widths.map(width => [width, new Set()]));
  {
    {
      const page = await browser.newPage({viewport: {width:firstWidth, height: 900}, locale: 'ru-RU', timezoneId: 'Europe/Moscow', serviceWorkers:'block', colorScheme: theme === 'dark' ? 'dark' : 'light', reducedMotion: process.env.REDUCED_MOTION || 'no-preference'});
      try {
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
        if (url.origin !== BASE_ORIGIN && !['data:', 'blob:'].includes(url.protocol)) {
          // A transparent local image keeps the inspection offline without
          // generating ERR_FAILED console noise for every marketplace photo.
          if (req.resourceType() === 'image') return r.fulfill({contentType:'image/svg+xml', body:'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'});
          return r.abort();
        }
        // The in-page mock handles EventSource. Block any request that bypasses it.
        if (url.pathname === '/api/v3/events' && !REAL_LOCAL_EVENTS) return r.abort();
        if (['PATCH','POST'].includes(req.method()) && /\/tables\/[^/]+\/views/.test(url.pathname)) {
          const shadow = shadowView(req.method(), url.pathname, req.postDataJSON());
          if (shadow) return r.fulfill({json:shadow});
        }
        if (!['GET', 'HEAD'].includes(req.method()) &&
            (req.method() !== 'POST' || !isReadOnlyPost(url.pathname))) return r.fulfill({json:{}});
        if (req.method() === 'POST') {
          const query = url.pathname === '/api/v3/explain' && explainUsingShadowView(req.postDataJSON());
          try {
            return await r.fulfill({response: await r.fetch({maxRedirects:0,
              headers:{...req.headers(), origin:process.env.AUTH_ORIGIN || BASE},
              ...(query ? {postData:query} : {}),
            })});
          } catch {
            return r.abort().catch(() => {});
          }
        }
        return r.continue();
      });
      // Force the theme without touching saved preferences on the server.
      await page.route('**/api/v3/me', async r => {
        if (new URL(r.request().url()).origin !== BASE_ORIGIN || r.request().method() !== 'GET') return r.fallback();
        let res;
        try { res = await r.fetch({maxRedirects:0}); } catch { return r.fulfill({status:502, json:{detail:'Stand API unavailable'}}); }
        let body = await res.json().catch(() => null);
        if (body && body.prefs) body = {...body, prefs: {...body.prefs, theme, ...(process.env.DENSITY ? {density: process.env.DENSITY} : {}), reduced_motion: process.env.REDUCED_MOTION === 'reduce', open_tabs: [], help_progress: Object.fromEntries(['shell','home','products','tasks','sales','reports','tables','supply','finance','team','factory','editor','settings','feedback','autopilot','new-products','insights'].flatMap(s => [1,2,3].map(v => [s+'-v'+v,'skipped']))), onboarding: {...(body.prefs.onboarding || {}), dismissed: true}}};
        await r.fulfill({response: res, json: body});
      });
      if (V20) await page.routeWebSocket('**/*', socket => socket.close());
      await preparePage?.({page, role, theme});
      if (!REAL_LOCAL_EVENTS) await page.addInitScript(() => {
        const NativeEventSource = window.EventSource;
        // Simulate an open platform stream, including its initial handshake.
        window.EventSource = class extends NativeEventSource {
          constructor(url, options) {
            if (new URL(url, location.href).pathname !== '/api/v3/events') {
              super(url, options);
              return;
            }
            const stream = new EventTarget();
            let closed = false;
            stream.close = () => { closed = true; };
            setTimeout(() => {
              if (!closed) stream.dispatchEvent(new MessageEvent('ready', {data:'{}'}));
            });
            return stream;
          }
        };
      });
      async function signIn() {
        const request = () => page.request.post(BASE + '/api/auth/local/login', {maxRedirects:0, headers: {origin: process.env.AUTH_ORIGIN || BASE}, data: {login, password}});
        let resp = await request();
        // The stand returns a short Retry-After while another login owns the database lock.
        for (let attempt = 0; resp.status() === 429 && attempt < 3; attempt++) {
          const seconds = Number(resp.headers()['retry-after']);
          if (!(seconds > 0 && seconds <= 5)) break;
          await page.waitForTimeout(seconds * 1000);
          resp = await request();
        }
        if (!resp.ok()) throw new Error(`login ${role}: ${resp.status()}`);
        sessions.set(role, await page.context().cookies());
        unauthorized = false;
      }
      if (signingIn.has(role)) await signingIn.get(role);
      if (sessions.has(role)) {
        await page.context().addCookies(sessions.get(role));
      } else {
        const firstLogin = signIn();
        signingIn.set(role, firstLogin);
        try { await firstLogin; }
        finally { signingIn.delete(role); }
      }
      async function authenticated() {
        const response = await page.request.get(BASE + '/api/v3/me', {maxRedirects:0});
        return response.ok();
      }
      async function restoreSession(route, verify = true) {
        if (!verify && !unauthorized && !await page.locator('.auth-page input[type="password"]:visible').count()) return;
        if (await authenticated() && !unauthorized) return;
        process.stdout.write(`! refreshing expired/revoked stand session: ${role}\n`);
        await signIn();
        await page.goto(BASE + route, {waitUntil:'domcontentloaded'});
        await settle(page);
        if (!await authenticated() || unauthorized) throw new Error(`stand session ${role} is not available after reauthentication`);
        errors.length = 0;
      }
      await page.goto(BASE + ENTRY_ROUTE, {waitUntil:'domcontentloaded'}); await settle(page);
      await restoreSession(ENTRY_ROUTE);
      const read = async route => {
        const response = await page.request.get(BASE + route, {maxRedirects:0});
        return response.ok() ? response.json() : null;
      };
      let routes = (process.env.ROUTES || '').split(',').filter(Boolean);
      if (!routes.length) {
        routes = await page.evaluate(() => [...new Set([...document.querySelectorAll('nav a[href^="/"],.sidebar a[href^="/"]')].map(a => a.getAttribute('href')).filter(h => !/[?#]/.test(h)))]);
        const me = V20 ? await read('/api/v3/me') : null;
        if (me) {
          const allowed = new Set(me.sections);
          if (me.permissions.includes('tables.read')) allowed.add('tables');
          if (me.permissions.includes('reports.read')) { allowed.add('reports'); allowed.add('insights'); }
          if (me.permissions.includes('mp_actions.read')) allowed.add('factory');
          if (me.permissions.includes('design.read') || ['sales.read', 'mp_actions.read'].every(permission => me.permissions.includes(permission))) allowed.add('editor');
          routes = [...new Set([...routes, ...[...allowed].map(section => '/' + section)])];
        }
        if (!routes.length) routes = ['/'];
        // Help is opened by a footer button rather than a navigation anchor.
        if (!routes.includes('/help')) routes.push('/help');
        // SectionTabs hides secondary groups behind menus on desktop. Enumerate
        // their canonical addresses too, so role/width cannot reduce coverage.
        const source = fs.readFileSync(path.join(__dirname, '../../apps/platform/src/experience/section-routing.ts'), 'utf8').split('} as const;')[0];
        const sections = Object.fromEntries([...source.matchAll(/(?:\b([\w-]+)|"([\w-]+)"):\s*\[([\s\S]*?)\]/g)].map(m => ['/'+(m[1] || m[2]), [...m[3].matchAll(/"([\w-]+)"/g)].map(t => t[1])]));
        routes = routes.flatMap(route => sections[route]?.length ? sections[route].map(tab => `${route}?tab=${tab}`) : [route]);
        // Inspect a product, its data form and an open table as well as registries.
        if (me) routes = await auditRoutes(routes, read, me);
        if (!me && routes.some(route => route.split('?')[0] === '/products')) {
          const response = await page.request.get(BASE + '/api/v3/products?limit=1');
          if (response.ok()) {
            const item = (await response.json()).items?.[0];
            if (item) routes.push(`/products/${encodeURIComponent(item.id)}?tab=overview`, `/products/${encodeURIComponent(item.id)}?tab=data`);
          }
        }
        if (!me && routes.some(route => route.split('?')[0] === '/tables')) {
          const response = await page.request.get(BASE + '/api/v3/tables');
          if (response.ok()) {
            const item = (await response.json()).items?.[0];
            if (item) routes.push(`/tables/${encodeURIComponent(item.id)}`);
          }
        }
      }
      if (V20 && process.env.ROUTE_PATTERN) routes = routes.filter(route => new RegExp(process.env.ROUTE_PATTERN).test(route));
      for (const [routeIndex, route] of (routesForRole?.(role, routes, theme) ?? routes).entries()) {
        const width = firstWidth;
        if (MATRIX && page.viewportSize().width !== width) await page.setViewportSize({width, height:900});
        const routeKey = [role, theme, widths.join(','), route].join('|');
        if (V20 && completeRoutes.has(routeKey)) continue;
        try { await navigate(page, route, SPA_NAVIGATION && routeIndex % 35 !== 0); } catch (e) { if (!browser.isConnected() || page.isClosed()) throw e; defects.push({type: 'navigation-error', text: String(e.message).split('\n')[0].slice(0, 160), role, theme, width, route, tab: ''}); continue; }
        try {
          await settle(page);
          await restoreSession(route, !V20);
        } catch (error) {
          if (!browser.isConnected() || page.isClosed()) throw error;
          const detail = [String(error.message || error).split('\n')[0], ...errors.splice(0)].join(' | ').slice(0,500);
          defects.push({type:'render-error',text:detail,role,theme,width,route,tab:''});
          coverage.push({role,theme,width,route,tab:'',checks:[...CHECKS],defects:1,failed:true});
          process.stdout.write(`! ${role} ${theme} ${width} ${route}: render-error\n`);
          writeResults();
          continue;
        }
        const settings = V20 && route === '/settings?tab=profile';
    const tabsHaveAddresses = V20 && (/^\/(?:products\/[^?]+\?|finance\?tab=expenses|sales\?tab=prices|reports\?tab=marketplaces)/.test(route) ||
      route.startsWith('/sales?tab=ads&marketing='));
    const tabSelector = route.startsWith('/tasks?') && route.includes('&task=') ? '.task-inspector [role="tab"]' :
      settings ? 'main .p23-route:not([hidden]) .p12-settings .p12-tabs > .content-tabs > [role="tablist"] [role="tab"]:not([aria-selected="true"])' :
          route.includes('?tab=') ? 'main .p23-route:not([hidden]) :is(.p6-tabs button,[role="tabpanel"] [role="tab"])' : 'main .p23-route:not([hidden]) :is([role="tab"],.p6-tabs button)';
    const tabs = tabsHaveAddresses && !process.env.ROUTES ? [] :
      await page.locator(tabSelector).evaluateAll((els, skipActive) => els.map((t, i) => ({
        i, name: t.textContent.trim(),
        group: t.closest('[role="tablist"]')?.getAttribute('aria-label'),
        visible: t.checkVisibility({visibilityProperty:true}),
        active: t.getAttribute('aria-selected') === 'true',
      })).filter(t => t.name && t.visible && (!skipActive || !t.active)), V20);
        const states = [{i: -1, name: ''}, ...tabs.slice(0, MAX_TABS)];
        for (const tab of states) {
          const started = Date.now();
          if (tab.i >= 0) {
        if (MATRIX && page.viewportSize().width !== firstWidth) await page.setViewportSize({width:firstWidth, height:900});
        const t = tab.group ? page.getByRole('tablist', {name:tab.group, exact:true}).getByRole('tab', {name:tab.name, exact:true}).first() :
          page.locator(tabSelector).filter({hasText:new RegExp('^\\s*' + tab.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\s*$')}).first();
            const clickTab = () => t.click({timeout:3000}).then(() => true, () => false);
            if (!await clickTab() && V20) {
              // A preceding probe can leave a popup above the tab or close the inspector.
              const restored = await navigate(page, route, false).then(() => settle(page)).then(() => true, () => false);
              if (!restored || !await clickTab()) {
                defects.push({type:'tab-error', text:'Tab could not be opened', role, theme, width:firstWidth, route, tab:tab.name});
                continue;
              }
            }
            try { await settle(page); } catch (error) {
              if (!browser.isConnected() || page.isClosed()) throw error;
              const detail = [String(error.message || error).split('\n')[0], ...errors.splice(0)].join(' | ').slice(0,500);
              defects.push({type:'render-error',text:detail,role,theme,width,route,tab:tab.name});
              coverage.push({role,theme,width,route,tab:tab.name,checks:[...CHECKS],defects:1,failed:true});
              writeResults();
              break;
            }
          }
          for (const width of widths) {
          if (page.viewportSize().width !== width) {
            await page.setViewportSize({width, height:900});
            await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
          }
          if (!V20 && !CONSOLE_ONLY) await page.evaluate(async () => { const height = document.documentElement.scrollHeight; for (let y = 0; y < height; y += 900) { scrollTo(0, y); await new Promise(r => setTimeout(r, 16)); } scrollTo(0, 0); });
          await onState?.({page, role, theme, width, route, tab: tab.name});
          const checks = new Set(CHECKS);
          if (BASIC_WIDTHS.includes(width))
            for (const name of ['legacy','layout-rhythm','block-rules','content']) checks.delete(name);
          if (PROBE_ROUTE_PATTERN && !PROBE_ROUTE_PATTERN.test(route))
            for (const name of ['hover','focus']) checks.delete(name);
          const found = checks.has('legacy') ? await page.evaluate(detect).catch(e => [{type: 'detector-error', text: String(e).slice(0, 120), rect: {x: 0, y: 0, w: 10, h: 10}, detail: '', path: ''}]) : [];
          const actualTheme = await page.evaluate(() => document.documentElement.dataset.theme);
          if (actualTheme !== theme) found.push({type:'theme-mismatch',text:`Expected ${theme}, got ${actualTheme}`,rect:{x:0,y:0,w:10,h:10},detail:'',path:'html'});
          if (checks.has('layout-rhythm')) {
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
          if (checks.has('block-rules')) found.push(...await page.evaluate(blockRules));
          // H18 readable tables and popover menus inside the viewport.
          if (checks.has('table-text-cut')) found.push(...await page.evaluate(tableTextCut));
          if (checks.has('empty-fields')) found.push(...await page.evaluate(emptyFields));
          if (checks.has('legacy') || checks.has('empty-table')) found.push(...await page.evaluate(emptyTable));
          if (checks.has('menu-offscreen')) found.push(...await menuOffscreen(page, {limit:MENU_LIMIT}));
          if (checks.has('content')) found.push(...await page.evaluate(interactionGeometry));
          // V20 readability detectors (CHECKS=...,v20).
          if (V20) found.push(...await page.evaluate(visualReadability));
          const onDefect = d => evidence(page, d, slug(`${route}-${d.type}`), {theme, width});
          if (checks.has('hover')) found.push(...await hoverDefects(page, {limit:HOVER_LIMIT, onDefect}));
          if (checks.has('focus')) found.push(...await focusDefects(page, {limit:FOCUS_LIMIT, onDefect}));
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
          const rendered = V20 ? await page.evaluate(() => ({
            address: location.pathname + location.search,
            heading: [...document.querySelectorAll('main h1')].find(el => el.checkVisibility({visibilityProperty:true}))?.textContent?.trim(),
            active: [...document.querySelectorAll('main [role="tab"][aria-selected="true"]')].filter(el => el.checkVisibility({visibilityProperty:true})).map(el => el.textContent.trim()),
            settings: document.querySelector('main .p23-route:not([hidden]) [data-p12-settings]')?.getAttribute('data-p12-settings'),
          })) : {};
          coverage.push({role,theme,width,route,tab:tab.name,checks:[...checks],defects:defectCount,...rendered});
          const where = `${role} ${theme} ${width} ${route}${tab.name ? ' › ' + tab.name : ''}`;
          const pageFile = path.join('pages', `${String(coverage.length).padStart(5, '0')}-${slug(role + '-' + theme + '-' + width + route + (tab.name ? '-' + tab.name : ''))}.png`);
          if (!NO_PAGES && (found.length || ALL_PAGES) && (!PAGE_SHOT_WIDTHS.length || PAGE_SHOT_WIDTHS.includes(width)) &&
              !await page.locator('input[type="password"]:visible').count()) {
            await page.screenshot({path: path.join(OUT, pageFile), mask:[page.locator('[data-sensitive]')]}).then(() => { coverage.at(-1).page = pageFile; }).catch(() => {});
          }
          for (const d of SAMPLE_EVIDENCE || NO_EVIDENCE ? found : found.slice(0, 60)) {
            const key = [role, theme, width, route, tab.name, d.type, d.path, d.text].join('|');
            if (seenKeys.has(key)) { seenKeys.set(key, seenKeys.get(key) + 1); continue; }
            seenKeys.set(key, 1);
            const file = d.crop || await onDefect(d);
            defects.push({...d, role, theme, width, route, tab: tab.name, crop: file, page: pageFile});
          }
          if (consoleErrors) { defects.push({type: 'console-error', text: consoleErrors, role, theme, width, route, tab: tab.name}); }
          if (V20 && OPEN_LIMIT > 0 && (!OPEN_ROUTE_PATTERN || OPEN_ROUTE_PATTERN.test(route))) {
            const state = {role, theme, width, route, tab: tab.name};
            const addressBefore = page.url();
            const opened = await inspectOpenElements(page, {
              limit: OPEN_LIMIT,
              checkEmptyFields: checks.has('empty-fields'),
              onDefect,
              onOpen: record => openEvidence(page, record, state),
            checkedShell: checkedShell.get(width),
            });
            interactions.push({...state, candidates:opened.candidates, results:opened.results});
            for (const defect of opened.defects) {
              const key = [role, theme, width, route, tab.name, defect.type, defect.path, defect.text, defect.opener].join('|');
              if (seenKeys.has(key)) continue;
              seenKeys.set(key, 1);
              defects.push({...defect, ...state, page:pageFile});
            }
            const interactionErrors = errors.splice(0).join(' || ').slice(0, 300);
            if (interactionErrors) defects.push({type:'console-error', text:interactionErrors, ...state});
            if (page.url() !== addressBefore) {
              const previous = new URL(addressBefore);
              await navigate(page, previous.pathname + previous.search + previous.hash, true);
              await settle(page);
            }
          }
          process.stdout.write(`${where}: ${defectCount} (${Date.now()-started}ms)\n`);
          if (!V20 || coverage.length % 20 === 0) writeResults();
          }
        }
        if (V20) completeRoutes.add(routeKey);
      }
      } finally {
        await page.context().close().catch(() => {});
      }
    }
  }
}

function writeResults() {
  fs.writeFileSync(path.join(OUT, 'defects.json'), JSON.stringify(defects, null, 1));
  fs.writeFileSync(path.join(OUT, 'coverage.json'), JSON.stringify(coverage, null, 1));
  if (OPEN_LIMIT > 0) fs.writeFileSync(path.join(OUT, 'interactions.json'), JSON.stringify(interactions, null, 1));
}

async function main({onState, afterSweep, routesForRole, preparePage} = {}) {
  fs.mkdirSync(path.join(OUT, 'crops'), {recursive: true});
  fs.mkdirSync(path.join(OUT, 'pages'), {recursive: true});
  try {
    const run = (role, themes) => sweepRole(role, onState, routesForRole, preparePage, themes);
    if (PARALLEL_CONTEXTS === 1) {
      for (const role of ROLES) await run(role);
    } else {
      browser = await launch();
      const matrix = ROLES.flatMap(role => THEMES.map(theme => [role, [theme]]));
      for (let start = 0; start < matrix.length; start += PARALLEL_CONTEXTS) {
        const batch = await Promise.allSettled(matrix.slice(start, start + PARALLEL_CONTEXTS).map(([role, themes]) => run(role, themes)));
        const rejected = batch.find(outcome => outcome.status === 'rejected');
        if (rejected) throw rejected.reason;
      }
    }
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
module.exports = {detect, isReadOnlyPost, main};
