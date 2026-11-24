const {test} = require('node:test');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PW);
const {tableTextCut} = require('./table-text-cut.cjs');

// H18: a cut cell is a defect unless it can be read; a tooltip never rescues a long-text column.
const base = `<style>*{box-sizing:border-box}body{margin:16px;font:14px/1.4 sans-serif}
.table-scroll{overflow-x:auto;width:100%}table{border-collapse:collapse;width:100%}td{padding:8px;border:1px solid #888}
.clamp{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.one{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.data-card dd{margin:0}</style>`;
const long = 'Ozon: дефицит в регионах — Москва, МО и Дальние регионы, Омск, Тюмень · Ozon: цена выросла на 12.3 % · Ozon: индекс цены «умеренная» — Ozon показывает реже';
const types = async page => (await page.evaluate(tableTextCut)).map(d => d.type);

test('table-text-cut: clamped long text, tooltips and wide tables', async () => {
  const browser = await chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 900}});
    const check = async (html, type, fix) => {
      await page.setContent(base + '<main>' + html + '</main>');
      assert((await types(page)).includes(type), `${type} must be reported`);
      await page.addStyleTag({content: fix});
      assert.deepEqual(await types(page), [], `${type} must clear after the fix`);
    };
    // A long-text cell clamped to two lines: the tooltip does not count.
    await check(`<div class="table-scroll"><table><tr><td style="width:200px">Товар</td><td class="col-longtext"><div class="clamp" title="${long}" style="width:220px">${long}</div></td></tr></table></div>`,
      'table-text-cut', '.clamp{-webkit-line-clamp:none!important;display:block!important;overflow:visible!important}');
    // A table without column kinds: the header «Комментарий и основание» marks long text.
    await check(`<div class="table-scroll"><table><thead><tr><th>Комментарий и основание</th></tr></thead><tbody><tr><td><div class="clamp" title="${long}" style="width:220px">${long}</div></td></tr></tbody></table></div>`,
      'table-text-cut', '.clamp{-webkit-line-clamp:none!important;display:block!important;overflow:visible!important}');
    // An ellipsized ordinary cell without a tooltip.
    await check(`<div class="table-scroll"><table><tr><td><div class="one" style="width:120px">Москва и Московская область</div></td></tr></table></div>`,
      'table-text-cut', '.one{white-space:normal!important}');
    // A phone card value of a long-text column.
    await check(`<div class="data-card"><dl><div class="col-longtext"><dt>Решение</dt><dd><span class="clamp" style="width:200px">${long}</span></dd></div></dl></div>`,
      'table-text-cut', '.clamp{-webkit-line-clamp:none!important;display:block!important;overflow:visible!important}');
    // A table wider than its frame at 1440 px, unless marked wide.
    await check(`<section class="data-table"><div class="table-scroll" style="width:600px"><table style="width:1200px"><tr><td>Название</td><td>1</td></tr></table></div></section>`,
      'table-overflow', '.table-scroll table{width:100%!important}');
    await page.setContent(base + `<main style="width:720px"><div class="table-scroll" style="width:600px"><table style="width:1200px">
      <tr><td>Таблица рядом с инспектором</td></tr></table></div></main>`);
    assert.deepEqual(await types(page), []);
    // Ordinary ellipsis with a tooltip, and a wide analytical table, are fine.
    await page.setContent(base + `<main><div class="table-scroll"><table><tr><td><div class="one" title="Москва и Московская область" style="width:80px">Москва и Московская область</div></td></tr></table></div>
      <section class="data-table" data-table-wide="true"><div class="table-scroll" style="width:600px"><table style="width:1200px"><tr><td>A16</td></tr></table></div></section></main>`);
    assert.deepEqual(await types(page), []);
    // Overflow is only judged on desktop widths.
    await page.setViewportSize({width: 390, height: 800});
    await page.setContent(base + `<main><div class="table-scroll" style="width:300px"><table style="width:900px"><tr><td>x</td></tr></table></div></main>`);
    assert.deepEqual(await types(page), []);
  } finally { await browser.close(); }
});
