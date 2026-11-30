const { test } = require('node:test');
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PW);
const { censusRoute, requestKind } = require('../../scripts/ui-census.cjs');

const base = 'http://127.0.0.1:13296';

test('census cancels outside requests and forwards only reads', () => {
  const kind = (url, method) => requestKind(base, new URL(url, base), method);
  assert.equal(kind('https://example.invalid/data', 'GET'), 'abort');
  assert.equal(kind('/api/v3/events', 'GET'), 'abort');
  assert.equal(kind('/go%2Fcode', 'GET'), 'abort');
  assert.equal(kind('/api/v3/products', 'GET'), 'read');
  assert.equal(kind('/api/v3/reports/query', 'POST'), 'read');
  assert.equal(kind('/api/auth/local/login', 'POST'), 'stub');
  assert.equal(kind('/api/v3/action', 'POST'), 'stub');
  assert.equal(kind('/api/v3/tables/1', 'PATCH'), 'stub');
  assert.equal(kind('/api/v3/tables/1', 'DELETE'), 'stub');
});

test('census waits for the workspace, pending 202 and the loading indicator', async () => {
  const browser = await chromium.launch({ executablePath: process.env.CH, args: ['--no-sandbox'] });
  try {
    const context = await browser.newContext();
    const html = `<!doctype html><meta charset="utf-8"><main class="auth-page"><i class="skeleton"></i></main><script>
      setTimeout(async () => {
        document.body.innerHTML = '<div class="live-shell"><main><h1>Товары</h1><i class="skeleton"></i></main></div>';
        await fetch('/api/v3/products');
        document.querySelector('.skeleton').remove();
        setTimeout(async () => {
          const response = await fetch('/api/v3/products');
          if (response.ok && response.status !== 202) {
            document.querySelector('main').insertAdjacentHTML('beforeend', '<table><tbody><tr><td>Гранола</td></tr></tbody></table>');
            throw new Error('Пример ошибки');
          }
        }, 400);
      }, 60);
    </script>`;
    let reads = 0;
    await context.route('**/*', route => {
      const pathname = new URL(route.request().url()).pathname;
      if (pathname === '/api/v3/products') {
        reads++;
        return route.fulfill({ status: reads === 2 ? 200 : 202, json: {} });
      }
      if (pathname === '/failed') return route.fulfill({ status: 503, contentType: 'text/html', body: '<h1>503</h1>' });
      return route.fulfill({ contentType: 'text/html', body: html });
    });
    const metrics = await censusRoute(context, base, '/products', 3_000);
    assert.equal(metrics.rows, 1);
    assert.equal(metrics.h1, 'Товары');
    assert.equal(metrics.errors.length, 1);
    assert.deepEqual(await censusRoute(context, base, '/products', 1_300), {
      failed: 'таймаут ожидания ответов после HTTP 202',
    });
    assert.deepEqual(await censusRoute(context, base, '/failed', 1_000), { failed: 'HTTP 503' });
  } finally {
    await browser.close();
  }
});
