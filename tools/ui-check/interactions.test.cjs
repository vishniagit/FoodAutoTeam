const {test} = require('node:test');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PW);
const {interactionGeometry, hoverDefects, focusDefects} = require('./interactions.cjs');
const {detect} = require('./sweep.cjs');

test('interaction detectors reject broken geometry and accept accessible replacements', async () => {
  const browser = await chromium.launch({executablePath: process.env.CH, args:['--no-sandbox','--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    await page.setContent(`<style>
      * {box-sizing:border-box} body {margin:20px;font:16px/1.5 sans-serif}
      .clip {overflow:hidden; border:1px solid; width:300px}
      .card {background:#eee;height:60px}
      .card:hover {transform:translateY(-4px)}
      button:focus-visible {outline:2px solid blue;outline-offset:3px}
      .edge {border:1px solid; background:#eee; width:160px; padding:0}
      input {width:18px;height:18px;margin:0}
      .room {height:80px;width:150px}
      .ellipsis {overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
      .dense {width:100px;line-height:1.1}
    </style>
    <div class="clip"><button data-state="closed" id="focus" style="width:100%">Фокус</button></div>
    <div class="clip"><div class="card" data-state="closed" id="card">Карточка</div></div>
    <div class="edge"><input type="checkbox" aria-label="Выбрать"></div>
    <div class="room"><div class="ellipsis">Длинное название товара с уточнениями</div></div>
    <p class="dense">Несколько строк плотного текста</p>`);
    const broken = await page.evaluate(interactionGeometry);
    assert(broken.some(d => d.type === 'checkbox-edge'));
    assert(broken.some(d => d.type === 'ellipsis-room' && /without title/.test(d.detail)));
    assert(broken.some(d => d.type === 'ellipsis-room' && /second line/.test(d.detail)));
    assert(broken.some(d => d.type === 'dense-text'));
    assert((await hoverDefects(page)).some(d => d.type === 'hover-clipped' && d.detail.includes('"moved":true')));
    assert((await focusDefects(page)).some(d => d.type === 'focus-clipped'));
    await page.addStyleTag({content:`.card:hover {transform:none;background:#ddd}
      button:focus-visible {outline-offset:-2px}
      .edge {padding:8px} input {width:32px;height:32px}
      .ellipsis {white-space:normal;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;line-height:1.4}
      .dense {line-height:1.4}`});
    await page.locator('.ellipsis').evaluate(e=>e.title=e.textContent);
    assert.deepEqual(await page.evaluate(interactionGeometry), []);
    assert.deepEqual(await hoverDefects(page), []);
    assert.deepEqual(await focusDefects(page), []);
    // A title does not excuse a single-line ellipsis with room for another line.
    await page.addStyleTag({content:'.ellipsis {display:block;white-space:nowrap}'});
    assert((await page.evaluate(interactionGeometry)).some(d => d.type === 'ellipsis-room' && /second line/.test(d.detail)));
    // H17 §5: a one-line KPI label with a tooltip, directly followed by its value, has no free line.
    await page.locator('.ellipsis').evaluate(e=>e.insertAdjacentHTML('afterend','<strong style="display:block">8,92 млн ₽</strong>'));
    assert(!(await page.evaluate(interactionGeometry)).some(d => d.type === 'ellipsis-room'));
    await page.setContent('<style>body{margin:20px;height:900px;overflow:auto}.edge{margin-top:1200px;border:1px solid;background:#eee}input{width:32px;height:32px;margin:0}</style><div class="edge"><input type="checkbox" aria-label="Below the fold"></div>');
    assert((await page.evaluate(interactionGeometry)).some(d => d.type === 'checkbox-edge'));
    await page.addStyleTag({content:'.edge{padding:8px}'});
    assert.deepEqual(await page.evaluate(interactionGeometry), []);
  } finally {await browser.close();}
});

test('hover checks paint beyond the nearest scroller and focus follows repeated controls', async () => {
  const browser = await chromium.launch({executablePath: process.env.CH, args:['--no-sandbox','--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    await page.setContent(`<style>
      body {margin:20px} .clip {overflow:hidden;width:280px} .card {height:50px;margin:8px}
      .card:hover {box-shadow:0 -20px 8px red}
      button:focus-visible {outline:2px solid blue;outline-offset:3px}
    </style><div class="clip"><div style="overflow:visible"><div class="card">Shadow</div></div></div>
    <button>First</button><button>Second</button><div class="clip"><button style="width:100%">Clipped third</button></div>`);
    assert((await hoverDefects(page)).some(d => d.type === 'hover-clipped'));
    assert((await focusDefects(page)).some(d => d.text === 'Clipped third'));
    await page.setContent('<style>.clip {overflow:auto;width:150px}.card{width:300px;height:50px;background:#eee}</style><div class="clip"><div class="card">Wide scrolling row</div></div>');
    assert.deepEqual(await hoverDefects(page), []);
    await page.setContent('<style>body{margin:20px}.card{height:40px}.card:hover{height:60px}</style><div class="card">Moving</div><p>Neighbor</p>');
    assert((await hoverDefects(page)).some(d => d.detail.includes('"neighbor":true')));
    await page.setContent('<div class="card" onpointerenter="this.hidden=true" style="height:40px">Disappearing</div>');
    assert((await hoverDefects(page)).some(d => /disappear/.test(d.detail)));
  } finally {await browser.close();}
});

test('a short populated collection is distinct from an unexplained empty screen', async () => {
  const browser = await chromium.launch({executablePath: process.env.CH, args:['--no-sandbox','--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:900}});
    await page.setContent('<main><h1>ИИ-таблицы</h1><button>Все таблицы</button> <button>Мои таблицы</button> <button>Импорт xlsx csv</button> <button>Создать таблицу</button></main>');
    assert((await page.evaluate(detect)).some(d => d.type === 'near-empty'));
    await page.locator('main').evaluate(el => el.insertAdjacentHTML('beforeend','<ul><li><button><strong>Товары</strong> Обновляется автоматически</button></li></ul>'));
    assert(!(await page.evaluate(detect)).some(d => d.type === 'near-empty'));
  } finally {await browser.close();}
});

test('entrance motion settles before hover while real hover movement remains detectable', async () => {
  const browser = await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox','--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    await page.setContent(`<style>
      body{margin:24px}.card{height:80px;background:#eee;animation:enter 320ms linear}
      @keyframes enter{from{transform:translateY(12px)}to{transform:none}}
    </style><section class="card">Карточка появилась</section>`);
    assert.deepEqual(await hoverDefects(page), []);
    await page.addStyleTag({content:'.card{animation:none}.card:hover{transform:translateY(-4px)}'});
    assert((await hoverDefects(page)).some(defect => defect.type === 'hover-clipped' && defect.detail.includes('"moved":true')));
  } finally {await browser.close();}
});
