const { test } = require('node:test');
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PW);
const { visualReadability } = require('./v20.cjs');
const { inventory, inspectOpenElements } = require('./v20-interactions.cjs');

test('V20 detects value wraps, broken words and contrast, and clears repaired text', async () => {
  const browser = await chromium.launch({ executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 800 } });
    await page.setContent(`<style>
      body{background:white;color:#202020;font:14px / 1.4 sans-serif}
      .value,.date,.word{width:55px;overflow-wrap:anywhere}
      .faint{color:#999}.ok{width:95px}
      .cut{width:80px;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
    </style><main>
      <p class="value">12 345 678 ₽</p><p class="date">18.11.2026</p>
      <p class="word">Характеристика</p><p class="faint">Бледный текст</p>
      <p class="ok">Перенос между словами допустим</p>
      <p class="cut" title="Длинный заголовок без действия">Длинный заголовок без действия</p>
      <button class="cut" title="Длинный заголовок кнопки">Длинный заголовок кнопки</button>
    </main>`);
    const found = await page.evaluate(visualReadability);
    assert.deepEqual(found.filter(d => d.type === 'value-wrap').map(d => d.text), ['12 345 678 ₽', '18.11.2026']);
    assert.deepEqual(found.filter(d => d.type === 'word-wrap').map(d => d.text), ['Характеристика']);
    assert.deepEqual(found.filter(d => d.type === 'small-text-contrast').map(d => d.text), ['Бледный текст']);
    assert.deepEqual(found.filter(d => d.type === 'touch-text-cut').map(d => d.text), ['Длинный заголовок без действия']);
    await page.addStyleTag({ content: '.value,.date,.word,.cut{width:350px}.faint{color:#535353}' });
    assert.deepEqual(await page.evaluate(visualReadability), []);
  } finally { await browser.close(); }
});

test('V20 checks fixed menus, clipped text and blocked controls, and allows scrollports', async () => {
  const browser = await chromium.launch({ executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 800 } });
    await page.setContent(`<style>
      body{margin:0;font:14px sans-serif;background:white;color:#161616}
      .mobile-tabbar{position:fixed;bottom:0;width:100%;height:60px;background:#eee;z-index:2}
      .spacer{height:1000px}
      .menu{position:fixed;left:350px;top:30px;width:90px;height:55px;overflow:hidden;background:white}
      .item{white-space:nowrap;width:90px;overflow:hidden;text-overflow:ellipsis}
      .form-spacer{height:65px}
    </style><main>
      <div class="spacer"></div>
      <details open><summary>Обычное раскрытие</summary><p>Прокручиваемый текст страницы</p></details>
      <button>Последний контрол</button>
    </main><nav class="mobile-tabbar">Нижняя навигация</nav>
    <div class="menu" role="menu"><p class="item">Пункт с длинной подписью</p><div class="form-spacer"></div><button>Действие</button></div>`);
    const found = await page.evaluate(visualReadability, { overlayOnly: true });
    assert(found.some(d => d.type === 'menu-offscreen' && d.path === 'div.menu'));
    assert(found.some(d => d.type === 'overlay-text-cut' && d.text === 'Пункт с длинной подписью'));
    assert(found.some(d => d.type === 'overlay-scroll-cut' && d.text === 'Действие'));
    assert((await page.evaluate(visualReadability)).some(d => d.type === 'bottom-nav-cover' && d.text === 'Последний контрол'));
    assert.equal(await page.evaluate(() => scrollY), 0);
    await page.addStyleTag({ content: '.menu{left:20px;width:300px;overflow:auto}.item{width:auto;white-space:normal}main{padding-bottom:70px}' });
    assert.deepEqual(await page.evaluate(visualReadability), []);
    assert.deepEqual(await page.evaluate(visualReadability, { overlayOnly: true }), []);
    await page.setContent(`<style>
      .excerpt{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;width:160px}
    </style><section role="dialog">
      <p class="excerpt">Длинный отзыв покупателя с подробным описанием заказа и доставки.</p>
      <button>Показать текст полностью</button>
      <p class="excerpt">Другое длинное сообщение покупателя без возможности раскрытия.</p>
      <button>Закрыть</button>
    </section>`);
    const clipped = await page.evaluate(visualReadability, { overlayOnly: true });
    assert.deepEqual(clipped.filter(d => d.type === 'overlay-text-cut').map(d => d.text),
      ['Другое длинное сообщение покупателя без возможности раскрытия.']);
  } finally { await browser.close(); }
});

test('V20 measures OKLCH text on CSS mixed surfaces', async () => {
  const browser = await chromium.launch({ executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  try {
    const page = await browser.newPage();
    await page.setContent(`<style>
      body{background:oklch(20% 0 0);font:12px sans-serif}
      main{background:color-mix(in srgb, white 10%, transparent)}
      p{color:oklch(51% 0 0)}
    </style><main><p>Слабый контраст</p></main>`);
    assert((await page.evaluate(visualReadability)).some(d => d.type === 'small-text-contrast'));
    await page.addStyleTag({content:'p{color:oklch(85% 0 0)}'});
    assert.deepEqual(await page.evaluate(visualReadability), []);
  } finally { await browser.close(); }
});

test('V20 allows a nested list whose last action can be revealed by scrolling the page', async () => {
  const browser = await chromium.launch({executablePath:process.env.CH, args:['--no-sandbox', '--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage({viewport:{width:390, height:800}});
    await page.setContent(`<style>
      body{margin:0}.navigation{position:fixed;inset:auto 0 0;height:60px;background:white;z-index:2}
      main{padding-top:600px;padding-bottom:100px}.list{height:190px;overflow:auto}.rows{height:300px}
    </style><main><div class="list"><div class="rows"></div><button>Последнее действие списка</button></div></main>
    <nav class="navigation">Разделы</nav>`);
    assert(!(await page.evaluate(visualReadability)).some(d => d.type === 'bottom-nav-cover'));
    assert.equal(await page.evaluate(() => scrollY), 0);
    assert.equal(await page.locator('.list').evaluate(el => el.scrollTop), 0);
    await page.addStyleTag({content:'main{padding-bottom:0}'});
    assert((await page.evaluate(visualReadability)).some(d => d.type === 'bottom-nav-cover' && d.text === 'Последнее действие списка'));
  } finally { await browser.close(); }
});

test('V20 opens sampled controls, measures actual scrolling, and restores the base screen', async () => {
  const browser = await chromium.launch({ executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 800 } });
    await page.setContent(`<style>.chart-menu div{position:absolute;top:25px;left:365px;width:130px;max-height:75px;overflow:auto}.chart-menu p{height:140px}</style>
      <main><details class="chart-menu"><summary>Действия с графиком</summary><div><p>Настройки</p><button>Скачать</button></div></details>
      <button>Удалить</button></main>`);
    const candidates = await page.evaluate(inventory, {trigger:'summary,main button',inspect:'Действия|Удалить',skip:'Удалить'});
    assert.deepEqual(candidates.map(c => c.kind), ['chart-menu']);
    const result = await inspectOpenElements(page, {limit:3, onDefect:async () => 'crop.png', onOpen:async () => 'page.png'});
    assert.equal(result.results.length, 1);
    assert.equal(result.results[0].outcome, 'opened');
    assert.equal(result.results[0].scrollVerified, 1);
    assert(result.defects.some(d => d.type === 'menu-offscreen' && d.crop === 'crop.png'));
    assert.equal(await page.locator('details[open]').count(), 0);
  } finally { await browser.close(); }
});

test('V20 checks desktop table overflow and toast hit-testing', async () => {
  const browser = await chromium.launch({ executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.setContent(`<style>
      .port{width:1000px;overflow:auto} table{width:1100px}
      .toast{position:fixed;z-index:1;top:0;left:0;background:white;width:220px;height:40px}
    </style><main><button>Применить</button>
      <div class="port"><table><caption>Поставки</caption><tbody><tr><td>Ячейка</td></tr></tbody></table></div>
    </main><div class="toast" data-sonner-toast>Запись скопирована</div>`);
    const found = await page.evaluate(visualReadability);
    assert(found.some(d => d.type === 'desktop-table-scroll' && d.text === 'Поставки'));
    assert(found.some(d => d.type === 'toast-cover' && d.text === 'Применить'));
    await page.addStyleTag({content: 'table{width:100%}.toast{left:600px}'});
    assert.deepEqual(await page.evaluate(visualReadability), []);
  } finally { await browser.close(); }
});

test('V20 detects intersecting labels in an open toolbar', async () => {
  const browser = await chromium.launch({ executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 800 } });
    await page.setContent(`<style>.actions{display:flex;gap:4px}.tight{width:30px;white-space:nowrap;justify-content:center;display:flex}</style>
      <div class="actions" data-v20-open><button>Готово</button><button class="tight">Сбросить к стандартному</button></div>`);
    assert((await page.evaluate(visualReadability, {overlayOnly:true})).some(d => d.type === 'overlay-text-overlap'));
    await page.addStyleTag({content: '.tight{width:auto}'});
    assert.deepEqual(await page.evaluate(visualReadability, {overlayOnly:true}), []);
  } finally { await browser.close(); }
});

test('V20 ignores tooltips on charts scrolled out of view but still checks visible charts', async () => {
  const browser = await chromium.launch({ executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  try {
    const page = await browser.newPage({ viewport: { width:390, height:800 } });
    await page.setContent(`<style>
      body{height:1300px}.chart{position:absolute;left:20px;top:1000px;width:350px;height:200px}
      .chart-tooltip{position:absolute;left:320px;top:0;width:80px;background:white}
    </style><main><div class="chart"><div class="chart-tooltip">Подпись</div></div></main>`);
    assert(!(await page.evaluate(visualReadability)).some(d => d.type === 'menu-offscreen'));
    await page.evaluate(() => scrollTo(0, 600));
    assert((await page.evaluate(visualReadability)).some(d => d.type === 'menu-offscreen'));
  } finally { await browser.close(); }
});
