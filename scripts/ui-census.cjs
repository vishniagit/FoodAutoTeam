// Read-only DOM census of a local SlimTeam SPA. Credentials come from the environment.
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { setTimeout: delay } = require('node:timers/promises');
const { pathToFileURL } = require('node:url');
const { parseArgs } = require('node:util');
const { isReadOnlyPost } = require('../tools/ui-check/read-only.cjs');

const root = path.resolve(__dirname, '..');
const api = '/api/';
const events = '/api/v3/events';
const blocked = { status: 204, body: '' };
const hash = value => createHash('sha256').update(value).digest('hex');
const elapsed = () => performance.now();
const busySelector = '.skeleton, .p-skeleton, [class*="spinner"], [aria-busy="true"], [role="progressbar"]';

class CensusError extends Error {}

function requestKind(base, url, method) {
  if (url.origin !== base) return 'abort';
  let pathname;
  try { pathname = decodeURIComponent(url.pathname); } catch { return 'abort'; }
  if (pathname === events || pathname === '/go' || pathname.startsWith('/go/')) return 'abort';
  if (method === 'GET' || method === 'HEAD' ||
      (method === 'POST' && isReadOnlyPost(url.pathname))) return 'read';
  return 'stub';
}

function browserTools() {
  const tools = process.env.CENSUS_TOOLS || path.join(root, '.tools');
  const latest = (dir, prefix) => fs.readdirSync(dir).filter(name => name.startsWith(prefix))
    .sort((a, b) => a.localeCompare(b, 'en', { numeric: true })).at(-1);
  const browsers = path.join(tools, 'browsers');
  const modules = path.join(process.env.CENSUS_NODE_MODULES || path.join(root, 'node_modules'), '.pnpm');
  const executablePath = process.env.CH ||
    path.join(browsers, latest(browsers, 'chromium-'), 'chrome-linux64/chrome');
  const pw = process.env.PW ||
    path.join(modules, latest(modules, 'playwright-core@'), 'node_modules/playwright-core');
  const libs = path.join(tools, 'browser-libs/root');
  const env = Object.fromEntries(['HOME', 'LANG', 'PATH', 'TMPDIR', 'XDG_CACHE_HOME', 'XDG_CONFIG_HOME']
    .filter(key => process.env[key] !== undefined).map(key => [key, process.env[key]]));
  env.LD_LIBRARY_PATH = [
    path.join(libs, 'usr/lib/x86_64-linux-gnu'), path.join(libs, 'lib/x86_64-linux-gnu'),
    path.join(tools, 'browser-extra-libs/root/usr/lib/x86_64-linux-gnu'),
  ].join(':');
  env.FONTCONFIG_FILE = path.join(tools, 'browser-libs/fonts.conf');
  // The teaching stand provides a wrapper with its own network restrictions.
  for (const key of ['DOC_CHROMIUM', 'DOC_ORIGIN']) if (process.env[key]) env[key] = process.env[key];
  return { chromium: require(pw).chromium, executablePath, env };
}

function isObjectRoute(route) {
  return /^\/(products|tables)\/[^/]+(?:\?.*)?$/.test(route) &&
    !route.startsWith('//') && new URL(route, 'http://127.0.0.1').origin === 'http://127.0.0.1';
}

async function readJSON(context, base, resource) {
  const response = await context.request.get(base + resource, { maxRedirects: 0, timeout: 15_000 });
  if (!response.ok() || response.status() === 202)
    throw new CensusError(`HTTP ${response.status()} при чтении ${resource}.`);
  return response.json();
}

async function objectRoutes(context, base) {
  const products = await readJSON(context, base, '/api/v3/products?limit=1');
  const tables = await readJSON(context, base, '/api/v3/tables');
  const product = products.items[0]?.id;
  const table = (tables.items.find(item => item.source_kind !== 'system') ?? tables.items[0])?.id;
  return [
    ...(product ? ['overview', 'data'].map(tab => `/products/${encodeURIComponent(product)}?tab=${tab}`) : []),
    ...(table ? [`/tables/${encodeURIComponent(table)}`] : []),
  ];
}

async function censusRoute(context, base, route, timeout) {
  const page = await context.newPage();
  const errors = new Set();
  const pending = new Set();
  const preparing = new Set();
  page.on('pageerror', error => errors.add(hash(`${error.name}: ${error.message}`)));
  const track = request => {
    const url = new URL(request.url());
    return url.pathname.startsWith(api) && requestKind(base, url, request.method()) === 'read';
  };
  page.on('request', request => { if (track(request)) pending.add(request); });
  page.on('requestfinished', request => pending.delete(request));
  page.on('requestfailed', request => pending.delete(request));
  page.on('response', response => {
    const request = response.request();
    if (!track(request)) return;
    const key = request.method() + ' ' + request.url() + ' ' + (request.postData() ?? '');
    if (response.status() === 202) preparing.add(key);
    else preparing.delete(key);
  });

  try {
    const deadline = elapsed() + timeout;
    const response = await page.goto(base + route, { waitUntil: 'domcontentloaded', timeout });
    if (!response?.ok()) return { failed: `HTTP ${response?.status() ?? 'без ответа'}` };
    let stable = false;
    while (elapsed() < deadline) {
      if (page.url() !== base + route) return { failed: 'адрес изменился при открытии' };
      if (await page.locator('.auth-page input[type="password"]').isVisible())
        return { failed: 'рабочая область недоступна' };
      const ready = await page.evaluate(selector => {
        const main = document.querySelector('.live-shell main');
        return !!main?.checkVisibility({ visibilityProperty: true }) &&
          ![...main.querySelectorAll(selector)].some(el => el.checkVisibility({ visibilityProperty: true }));
      }, busySelector);
      if (ready && !pending.size && !preparing.size) {
        if (stable) {
          const counts = await page.evaluate(() => {
            const main = document.querySelector('.live-shell main');
            const count = selector => [...main.querySelectorAll(selector)]
              .filter(el => el.checkVisibility({ visibilityProperty: true })).length;
            return {
              rows: count('tbody tr:not([aria-hidden="true"])'),
              cards: count('.card, .p23-block, [class*="registry-card"]'),
              charts: count('svg:not(.lucide), [data-chart-id] canvas, [_echarts_instance_] canvas'),
              svg: count('svg'),
              inputs: count('input, select, textarea, button, [role="combobox"], [role="switch"]'),
              text: main.innerText.trim().length,
              h1: main.querySelector('h1')?.innerText.trim() ?? '',
            };
          });
          if (!pending.size && !preparing.size) return { ...counts, errors: [...errors].sort() };
        }
        stable = true;
      } else stable = false;
      // Poll readiness while requests and React rendering can still change the DOM.
      await delay(100);
    }
    return { failed: preparing.size ? 'таймаут ожидания ответов после HTTP 202' : 'таймаут готовности интерфейса' };
  } catch (error) {
    return { failed: error.name === 'TimeoutError' ? 'таймаут открытия' : 'ошибка открытия страницы' };
  } finally {
    await page.close();
  }
}

async function main() {
  const { values } = parseArgs({ options: {
    origin: { type: 'string' }, output: { type: 'string' }, routing: { type: 'string' },
    baseline: { type: 'string' }, 'expect-sha': { type: 'string' },
  } });
  const { origin, output, routing, baseline } = values;
  const url = new URL(origin);
  const base = url.origin;
  if (url.protocol !== 'http:' || !['127.0.0.1', '[::1]', 'localhost'].includes(url.hostname) ||
      ![base, base + '/'].includes(origin) || !output)
    throw new CensusError('Укажите локальный HTTP origin и файл --output.');
  const { CENSUS_LOGIN: login, CENSUS_PASSWORD: password } = process.env;
  if (!login || !password) throw new CensusError('Не заданы CENSUS_LOGIN и CENSUS_PASSWORD.');
  // Keep stand requests off any proxy inherited by the operator's shell.
  process.env.NO_PROXY = process.env.no_proxy = '127.0.0.1,localhost,::1';

  const routingFile = routing ?? path.join(root, 'apps/platform/src/experience/section-routing.ts');
  const { sectionTabs } = await import(pathToFileURL(path.resolve(routingFile)).href);
  const routes = ['/home', '/help', ...Object.entries(sectionTabs)
    .flatMap(([section, tabs]) => tabs.map(tab => `/${section}?tab=${tab}`))];
  const { chromium, executablePath, env } = browserTools();
  const browser = await chromium.launch({ executablePath, env, args: [
    '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage', '--disable-background-networking',
    '--disable-component-update', '--disable-quic', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost',
  ] });
  try {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 1000 }, serviceWorkers: 'block', reducedMotion: 'reduce',
    });
    await context.routeWebSocket('**/*', socket => socket.close());
    await context.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      const kind = requestKind(base, url, request.method());
      if (kind === 'abort') return route.abort();
      if (kind === 'stub') {
        // Automatic preference migration retries on an empty response.
        if (request.method() === 'PUT' && url.pathname === '/api/v3/me/prefs')
          return route.fulfill({ contentType: 'application/json', body: request.postData() ?? '{}' });
        return route.fulfill(blocked);
      }
      try {
        // Do not let an HTTP redirect escape interception on its next hop.
        const response = await route.fetch({ maxRedirects: 0, timeout: 15_000 });
        try {
          if (response.status() >= 300 && response.status() < 400 && response.headers().location)
            return await route.abort();
          return await route.fulfill({ response });
        } finally {
          await response.dispose();
        }
      } catch {
        await route.abort().catch(() => {});
      }
    });
    await context.addInitScript(eventPath => {
      const Native = window.EventSource;
      window.EventSource = class extends Native {
        constructor(url, options) {
          if (new URL(url, location.href).pathname !== eventPath) {
            super(url, options);
            return;
          }
          const stream = new EventTarget();
          stream.close = () => {};
          setTimeout(() => stream.dispatchEvent(new MessageEvent('ready', { data: '{}' })), 0);
          return stream;
        }
      };
    }, events);
    if (values['expect-sha']) {
      const marker = await context.request.get(base + '/release-sha.txt', { maxRedirects: 0, timeout: 15_000 });
      if (!marker.ok() || (await marker.text()).trim() !== values['expect-sha'])
        throw new CensusError('Стенд отдаёт сборку с другим SHA. Проверьте dist-current.');
    }
    // Authentication is the only state-changing request sent to the stand.
    const session = await context.request.post(base + '/api/auth/local/login', {
      maxRedirects: 0, timeout: 15_000, headers: { origin: base }, data: { login, password },
    });
    if (!session.ok()) throw new CensusError(`Вход на стенд вернул HTTP ${session.status()}.`);
    const objects = baseline ? JSON.parse(fs.readFileSync(baseline, 'utf8')).objects : await objectRoutes(context, base);
    if (!Array.isArray(objects) || !objects.every(isObjectRoute))
      throw new CensusError('Неверные адреса карточек в базовой переписи.');
    const result = { objects, routes: {} };
    for (const route of [...new Set([...routes, ...objects])]) {
      result.routes[route] = await censusRoute(context, base, route, 20_000);
      if (result.routes[route].failed) console.log(`${route}: ${result.routes[route].failed}`);
    }
    fs.writeFileSync(output, JSON.stringify(result, null, 2) + '\n', { mode: 0o600, flag: 'wx' });
    const failed = Object.values(result.routes).filter(metrics => metrics.failed).length;
    console.log(`Перепись DOM: ${Object.keys(result.routes).length} маршрутов, ошибок открытия: ${failed}.`);
  } finally {
    await browser.close();
  }
}

if (require.main === module) main().catch(error => {
  // Runtime errors from Playwright can include request credentials or headers.
  console.error(error instanceof CensusError ? error.message : 'Не удалось выполнить перепись DOM.');
  process.exitCode = 1;
});
module.exports = { censusRoute, requestKind };
