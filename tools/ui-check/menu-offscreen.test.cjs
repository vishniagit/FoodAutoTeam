const {test} = require('node:test');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PW);
const {menuOffscreen} = require('./menu-offscreen.cjs');

// H18: the chart actions panel was right-aligned to a summary at the left edge (x −251..69 at 390 px).
const style = `<style>*{box-sizing:border-box}body{margin:0;font:14px/1.4 sans-serif}main{padding:16px}
.menu{position:relative;display:inline-block}.menu>div{position:absolute;top:100%;right:0;width:320px;background:#fff;border:1px solid #888}
.menu:not([open])>div{display:none}</style>`;
const types = async page => (await menuOffscreen(page)).map(d => d.type);

test('menu-offscreen: details and aria-haspopup panels must stay in the viewport', async () => {
  const browser = await chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage({viewport: {width: 390, height: 800}});
    await page.setContent(style + `<main><details class="menu"><summary aria-label="Действия с графиком">⚙</summary><div>Вид графика</div></details></main>`);
    assert.deepEqual(await types(page), ['menu-offscreen']);
    await page.addStyleTag({content: '.menu>div{position:fixed;left:16px;right:16px;bottom:16px;top:auto;width:auto}'});
    assert.deepEqual(await types(page), []);

    // A popup button whose panel opens past the right edge.
    await page.setContent(style + `<main style="text-align:right"><button aria-haspopup="menu" aria-controls="m" onclick="document.getElementById('m').hidden=false">⋯</button>
      <div id="m" role="menu" hidden style="position:absolute;top:60px;left:300px;width:240px;background:#fff">Пункт</div></main>
      <script>document.addEventListener('keydown',e=>{if(e.key==='Escape')document.getElementById('m').hidden=true})</script>`);
    assert.deepEqual(await types(page), ['menu-offscreen']);
    await page.addStyleTag({content: '#m{left:auto!important;right:16px}'});
    assert.deepEqual(await types(page), []);

    // An in-flow disclosure is page content, not a popover.
    await page.setContent(style + `<main><details><summary>Подробнее</summary><div style="width:2000px">длинный текст</div></details></main>`);
    assert.deepEqual(await types(page), []);
  } finally { await browser.close(); }
});
