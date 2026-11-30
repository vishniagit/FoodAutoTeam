const { test } = require('node:test');
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PW);
const { emptyTable } = require('./empty-table.cjs');

test('empty table needs visible headers, evidence of data and no empty or loading state', async () => {
  const browser = await chromium.launch({ executablePath: process.env.CH, args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    const scan = async ({ counter = '', body = '', region = '', table = '', head = '' } = {}) => {
      await page.setContent(`<main><small>${counter}</small><section class="p23-block">
        <table ${table}><caption>Реестр</caption><thead ${head}><tr><th>Товар</th></tr></thead>
        <tbody>${body}</tbody></table>${region}
      </section></main>`);
      return page.evaluate(emptyTable);
    };
    for (const counter of ['Найдено 7', 'Найдено: 1 234', 'Загружено: 3']) {
      const [defect] = await scan({ counter });
      assert.equal(defect.type, 'empty-table');
      assert.equal(defect.text, 'Реестр');
      assert.ok(defect.rect.h > 0);
    }
    assert.equal((await scan({ table: 'data-has-rows="true"' })).length, 1);
    assert.equal((await scan({ counter: 'Найдено 2', body: '<tr aria-hidden="true"><td></td></tr>' })).length, 1);
    for (const scenario of [
      { counter: 'Найдено 0' },
      { counter: 'Найдено нет данных' },
      { counter: 'Найдено 7', body: '<tr><td>Гранола</td></tr>' },
      { counter: 'Найдено 7', region: '<div class="empty">По фильтру ничего нет</div>' },
      { counter: 'Найдено 7', region: '<p role="status">Нет данных по выбранному складу</p>' },
      { counter: 'Найдено 7', region: '<div class="skeleton">Загрузка</div>' },
      { counter: 'Найдено 7', head: 'hidden' },
    ]) assert.deepEqual(await scan(scenario), [], JSON.stringify(scenario));
  } finally {
    await browser.close();
  }
});
