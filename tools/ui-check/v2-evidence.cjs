// Read-only chart inventory on the live stand, before/after V2. Credentials stay in memory.
const { chromium } = require(process.env.PW);
const fs = require('node:fs');
const path = require('node:path');
const base = process.env.BASE || 'http://127.0.0.1:13184';
const out = process.env.OUT;
if (!out?.startsWith('/tmp/codex-V2-')) throw new Error('Use a private V2 OUT');
fs.mkdirSync(out, { recursive: true });
const accounts = Object.fromEntries(fs.readFileSync('/home/vishnia/Foodautoteam-stand/accounts.env', 'utf8')
  .split('\n').filter(l => l.includes('=')).map(l => { const i = l.indexOf('='); return [l.slice(0, i), l.slice(i + 1).replace(/^["']|["']$/g, '')]; }));
const routes = [
  '/home', '/day', '/sales?period=2026-10', ...['trends', 'abc', 'geo', 'funnel', 'prices', 'ads'].map(t => '/sales?period=2026-10&tab=' + t), '/sales?tab=funnel&period=2026-11-07:2026-11-13',
  '/finance?tab=pnl&month=2026-10', ...['structure', 'unit', 'payouts'].map(t => '/finance?month=2026-10&tab=' + t),
  ...['stock','wb','regions','turnover'].map(t=>'/supply?tab='+t), '/products', '/insights?period=2026-10-01:2026-10-31', '/feedback?tab=insights',
  '/reports', '/reports?tab=builder&template=daily', '/tables', '/new-products?tab=research',
];
const previous = process.env.MERGE === '1' && fs.existsSync(path.join(out,'inventory.json')) ? JSON.parse(fs.readFileSync(path.join(out,'inventory.json'),'utf8')) : {};
const inventory = previous.inventory || [], errors = previous.errors || [];
const save = () => fs.writeFileSync(path.join(out,'inventory.json'),JSON.stringify({inventory:[...new Map(inventory.map(row=>[[row.id,row.width,row.theme].join('|'),row])).values()],errors},null,2));
const slug = s => s.replace(/[^a-z0-9._-]/gi, '_');
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CH, args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage'] });
  try {
    const context = await browser.newContext({ locale: 'ru-RU', reducedMotion: 'reduce', serviceWorkers: 'block' });
    const response = await context.request.post(base + '/api/auth/local/login', { headers: { origin: base }, data: { login: 'stand-head', password: accounts.STAND_HEAD_PASSWORD } });
    if (!response.ok()) throw new Error('Login: ' + response.status());
    for (const theme of (process.env.THEMES || 'light').split(',')) for (const width of (process.env.WIDTHS || '1440,390').split(',').map(Number)) {
      const page = await context.newPage();
      await page.setViewportSize({ width, height: 960 });
      page.on('pageerror', e => errors.push({ width, theme, error: e.message }));
      await page.route('**/*', async r => {
        const u = new URL(r.request().url());
        if (u.origin !== base) return r.abort();
        if (u.pathname === '/api/v3/me' && r.request().method() === 'GET') {
          const res = await r.fetch(), me = await res.json();
          return r.fulfill({ response: res, json: { ...me, prefs: { ...me.prefs, ...(process.env.FRESH_DEFAULTS === '1' ? {sales:{...me.prefs.sales,compare:undefined}} : {}), theme, density: 'comfort', open_tabs: [], onboarding: { dismissed: true }, help_progress: Object.fromEntries(['shell','home','tasks','sales','finance','products','tables','reports','supply','new-products','feedback','insights'].map(s => [s + '-v1', 'skipped'])) } } });
        }
        if (process.env.FRESH_DEFAULTS === '1' && /\/api\/v3\/charts\/preferences\//.test(u.pathname) && r.request().method() === 'GET') return r.fulfill({json:null});
        if (/\/api\/v3\/tables\/[^/]+\/views(?:\/|$)/.test(u.pathname) && ['POST','PATCH','PUT'].includes(r.request().method())) {
          const config=r.request().postDataJSON();
          return r.fulfill({json:{...config,id:u.pathname.split('/views/')[1] || 'v2-preview',version:Number(config.version || 0)+1}});
        }
        // Navigation/chart preference autosaves must not change stand data.
        if (/\/api\/v3\/me\//.test(u.pathname) && r.request().method() !== 'GET') return r.fulfill({ status: 200, json: {} });
        return r.continue();
      });
      const seen = new Set();
      const queue = process.env.ROUTES ? process.env.ROUTES.split(',') : [...routes];
      for (let at = 0; at < queue.length; at++) {
        const route = queue[at];
        await page.goto(base + route);
        await page.waitForTimeout(1500);
        await page.locator('[aria-busy="true"],.skeleton,.p-skeleton').first().waitFor({state:'hidden', timeout:15000}).catch(() => {});
        await page.waitForTimeout(600);
        if (process.env.TRANSFER === '1') {
          const source=page.locator('[data-chart-id="sales.daily"]').filter({visible:true});
          await source.locator('.chart-menu summary').click();
          await source.getByRole('button',{name:'Открыть в конструкторе отчётов',exact:true}).click();
          await page.locator('[data-chart-id="report-transfer"]').waitFor({state:'visible'});
          await page.waitForTimeout(600);
        }
        const links = await page.locator('main a[href]').evaluateAll(els => els.map(e => e.getAttribute('href')).filter(h => /^\/(products|tables|reports)\/[^/?]+/.test(h)));
        for (const section of process.env.OBJECTS === '0' ? [] : ['products', 'tables', 'reports']) {
          if (!queue.some(r => r.startsWith('/' + section + '/'))) {
            const href = links.find(h => h.startsWith('/' + section + '/'));
            if (href) {
              queue.push(href);
              if (section==='products') {
                queue.push(href.replace(/tab=[^&]+/,'tab=stocks'));
                const sku=new URL(href,base).pathname.split('/')[2];
                queue.push('/insights?period=2026-10-01:2026-10-31&sku='+sku);
              }
            }
          }
        }
        // System tables are opened through object buttons rather than links.
        if (route === '/tables') {
          const table = page.locator('main .p89-open').first();
          if (await table.count()) { await table.click(); await page.waitForTimeout(2000); }
        }
        const chartTab = page.getByRole('tab', {name:'График', exact:true});
        if (route.startsWith('/tables') && await chartTab.count()) {
          await chartTab.click(); await page.waitForTimeout(1000);
        }
        if (route.startsWith('/insights') && !new URL(route,base).searchParams.has('sku')) {
          const item=page.locator('.insight-product-open').first();
          if (await item.isVisible()) {await item.click();await page.waitForTimeout(2500);}
        }
        if (route.startsWith('/insights') && new URL(route,base).searchParams.has('sku'))
          await page.locator('.insights-detail .chart svg').first().waitFor({state:'visible',timeout:20000}).catch(()=>{});
        if (route.includes('template=')) {
          await page.locator('details').evaluateAll(els=>els.forEach(el=>{el.open=true;}));
          const line=page.getByRole('tab',{name:'Линия',exact:true});
          const auto=page.getByRole('tab',{name:'Авто',exact:true});
          if (!await auto.count() && await line.isVisible()) {await line.click();await page.waitForTimeout(600);}
        }
        if (route === '/products') {
          const shares=page.locator('.p4-shares').first();
          if (await shares.isVisible()) {await shares.click();await page.waitForTimeout(600);}
        }
        const ids = await page.locator('figure[data-chart-id]').filter({visible:true}).evaluateAll(els => els.map(el => el.dataset.chartId));
        for (const id of ids) {
          if (process.env.TRANSFER === '1' && id !== 'report-transfer') continue;
          const figure = page.locator(`figure[data-chart-id="${id}"]`).filter({visible:true}).first();
          if (!await figure.isVisible()) continue;
          if (seen.has(id)) continue;
          seen.add(id);
          const file = `${slug(id)}-${width}-${theme}.png`;
          await figure.screenshot({ path: path.join(out, file) });
          inventory.push({ route: process.env.TRANSFER === '1' ? '/reports (снимок из продаж)' : route, id, width, theme, file, title: await figure.locator('h2').textContent({timeout:2000}).catch(() => ''), text: await figure.innerText() });
        }
        if (!ids.length && /sales|finance|insights|reports|tables|new-products/.test(route)) {
          const file=`screen-${slug(route)}-${width}-${theme}.png`;
          const empty=page.locator('main .empty').filter({visible:true}).first();
          if (await empty.count()) await empty.screenshot({path:path.join(out,file)});
          else await page.screenshot({path:path.join(out,file)});
          inventory.push({route,id:'screen:'+route,width,theme,file,text:(await page.locator('main').innerText()).slice(-1200)});
        }
        if (route === '/home') {
          for (const [name, selector] of [['movers', '.movers'], ['kpi', '.kpi-row,.kpi-grid'], ['tasks', '[data-block="tasks"]']]) {
            const target = page.locator(selector).first();
            if (await target.isVisible()) { const file = `${name}-${width}-${theme}.png`; await target.screenshot({path:path.join(out,file)}); inventory.push({route,id:name,width,theme,file}); }
          }
        }
        console.log(`${width} ${theme} ${route}: ${seen.size} charts`);
        save();
      }
      await page.close();
    }
    save();
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
