const {test} = require('node:test');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PW);
const {blockRules} = require('./block-rules.cjs');

// Minimal block frame with the H17 geometry; each case breaks one rule and then repairs it.
const base = `<style>*{box-sizing:border-box}body{margin:16px;font:14px/1.4 sans-serif}
.card{position:relative;display:flex;flex-direction:column;border:1px solid #888;padding:24px;margin:0 0 16px}
.card-heading{display:flex;align-items:center;gap:8px;min-height:44px;border-bottom:1px solid #888;margin-bottom:12px}
.card-heading h2{margin:0;font-size:17px;flex:1 1 auto;min-width:0}
.button{height:32px;padding:0 12px;border:0}
.actions{display:flex;gap:8px}
p{margin:0}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;align-items:stretch}
.kpi{display:grid;padding:16px;overflow:hidden;width:180px}
.kpi strong{font-size:22px}
</style>`;
const types = async page => (await page.evaluate(blockRules)).map(d => d.type);

test('block rules: each §9 detector catches its defect and accepts the repaired block', async () => {
  const browser = await chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage({viewport: {width: 1000, height: 900}});
    const check = async (html, type, fix) => {
      await page.setContent(base + '<main>' + html + '</main>');
      assert(( await types(page)).includes(type), `${type} must be reported`);
      await page.addStyleTag({content: fix});
      assert(!(await types(page)).includes(type), `${type} must clear after the fix`);
    };

    await check(`<ul><li data-attention="critical" style="box-shadow:inset 3px 0 0 #b00">Критичный остаток</li></ul>`,
      'attention-stripe-overlap', 'li{padding-inline-start:8px}');
    await page.setContent(base + '<main><ul><li data-attention="critical" style="box-shadow:3px 0 0 #b00">Внешняя тень</li></ul></main>');
    assert(!((await types(page)).includes('attention-stripe-overlap')));

    // Glued «Почему?» / «Открыть»: 0 px, then the shared 8 px gap.
    await check(`<section class="card"><div class="card-heading"><h2>Аномалии</h2></div><p>Строка</p><div class="row" style="display:flex"><button class="button">Почему?</button><button class="button">Открыть</button></div></section>`,
      'button-tight', '.row{gap:8px}');
    // F21: a filter bar of glued fields — period trigger, select and search input.
    await check(`<div class="filter-bar" style="display:flex"><button class="select" aria-haspopup="dialog">Октябрь 2026</button><button role="combobox" class="select">Все площадки</button><input aria-label="Поиск" style="height:32px"></div><section class="card"><div class="card-heading"><h2>Выручка</h2></div><p>Текст</p></section>`,
      'field-tight', '.filter-bar{gap:12px}');
    // One group, two heights.
    await check(`<section class="card"><div class="card-heading"><h2>Сводка</h2><div class="actions"><button class="button">Обновить</button><button class="button tall" style="height:44px">Ещё</button></div></div><p>Текст</p></section>`,
      'button-height', '.actions .tall{height:32px!important}');
    // A metric beside a standard action keeps its inline text size; its hit area still needs clearance.
    const expenseActions = `<main><section class="card"><div class="actions" style="align-items:center">
      <button class="button">Неразобранные расходы</button><button class="explain-value" style="height:24px">0</button>
    </div></section></main>`;
    await page.setContent(base + expenseActions);
    assert.deepEqual(await types(page), []);
    await page.addStyleTag({content:'.actions{gap:0}'});
    assert.deepEqual(await types(page), ['button-tight']);

    await page.setContent(base + `<main><section class="card"><div id="scroll" style="height:100px;overflow:auto">
      <table><thead style="position:sticky;top:0;z-index:1"><tr><th><button class="button">Подробнее</button></th></tr></thead>
      <tbody><tr><td><button class="button">Подробнее · 0</button></td></tr><tr><td style="height:180px">Строка</td></tr></tbody></table>
    </div></section></main>`);
    await page.locator('#scroll').evaluate(node => { node.scrollTop = 32; });
    assert(!(await types(page)).includes('button-tight'));

    await page.setContent(base + `<main><section class="card"><div class="actions" style="align-items:center">
      <button class="button" aria-label="Статус">○</button><button class="p31-task-title" style="height:64px">Длинное название задачи</button>
    </div></section></main>`);
    assert.deepEqual(await types(page), []);
    // A chart header with only controls.
    await check(`<section class="card"><div class="card-heading"><h2 class="t" style="display:none">Выручка</h2><button class="button">Открыть детали</button></div><p>График</p></section>`,
      'header-without-title', '.card-heading .t{display:block!important}');
    // «Свернуть» floats between two cards.
    await check(`<section class="card"><div class="card-heading"><h2>Первый</h2></div><p>Текст</p></section><div class="bar"><button class="button">Свернуть</button></div><section class="card"><div class="card-heading"><h2>Второй</h2></div><p>Текст</p></section>`,
      'control-outside-card', '.bar{display:none}');
    // Short card beside a tall one without stretch.
    await check(`<div class="grid" style="align-items:start"><section class="card"><div class="card-heading"><h2>Сводка дня</h2></div><p>Коротко</p></section><section class="card"><div class="card-heading"><h2>Аномалии</h2></div><p style="height:300px">Длинный список</p></section></div>`,
      'row-height', '.grid{align-items:stretch!important}');
    await page.setContent(base + `<main><div class="grid" style="align-items:start">
      <details class="card" open><summary>Что считать</summary><div style="height:200px">Метрики</div></details>
      <details class="card"><summary>Как показать</summary><p>Варианты</p></details>
    </div></main>`);
    assert(!(await types(page)).includes('row-height'));
    // A footer pinned far below a short body leaves a hole.
    await check(`<section class="card" style="height:400px"><div class="card-heading"><h2>Задачи</h2></div><p>Одна строка</p><div class="footer" style="margin-top:auto">Все задачи</div></section>`,
      'empty-gap', '.card{height:auto!important}');
    // An aria-hidden chart is content, not emptiness; a really empty card body still is.
    await check(`<section class="card"><div class="card-heading"><h2>Цена → продажи</h2></div><div class="plot" aria-hidden="true" style="height:280px;visibility:hidden"></div><p>Таблица</p></section>`,
      'empty-gap', '.plot{visibility:visible!important}');
    // Sparkline wider than its tile.
    await check(`<section class="card kpi"><span>Выручка</span><strong>8,92 млн ₽</strong><svg class="sparkline" width="260" height="32"></svg><small>19.10–17.11</small></section>`,
      'kpi-overflow', '.kpi svg{width:100%}');
    // A value that does not fit is cut, not shown.
    await check(`<section class="card kpi"><span>Выручка</span><strong style="display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">1 055 246 999,99 ₽ за месяц</strong></section>`,
      'kpi-overflow', '.kpi{width:480px!important}');
    // Two value sizes in one row of tiles.
    await check(`<div style="display:flex;gap:16px"><section class="card kpi"><span>Выручка</span><strong>8,92 млн ₽</strong></section><section class="card kpi"><span>Прибыль</span><strong class="big" style="font-size:28px">1,06 млн ₽</strong></section></div>`,
      'kpi-font', '.kpi .big{font-size:22px!important}');

    // On a phone the header action must stay on the title row.
    await page.setViewportSize({width: 390, height: 800});
    await check(`<section class="card"><div class="card-heading" style="flex-wrap:wrap"><h2 style="flex-basis:100%">Сводка дня</h2><button class="button">Обновить</button></div><p>Текст</p></section>`,
      'header-wrap-phone', '.card-heading{flex-wrap:nowrap!important}.card-heading h2{flex-basis:auto!important}');

    // Segmented controls share one track and are not «glued buttons»; hidden content is ignored.
    await page.setContent(base + `<main><section class="card"><div class="card-heading"><h2>Согласования</h2></div><div class="segmented-control" role="group" style="display:flex"><button aria-pressed="true" class="button">Ждут моего решения</button><button aria-pressed="false" class="button">Мои запросы</button></div><section class="card" hidden style="display:none"><button class="button">x</button></section></section></main>`);
    assert.deepEqual(await types(page), []);
  } finally { await browser.close(); }
});
