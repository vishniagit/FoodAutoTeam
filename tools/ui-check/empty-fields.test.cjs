const {test} = require('node:test');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PW);
const {emptyFields} = require('./empty-fields.cjs');

test('empty fields require a visible label, visible placeholder, or value', async () => {
  const browser = await chromium.launch({executablePath: process.env.CH, args: ['--no-sandbox', '--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage();
    await page.setContent(`
      <style>
        .sr-only { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); }
        .transparent::placeholder { opacity:0; }
      </style>
      <label class="sr-only" for="query">Поиск</label><input id="query" type="search">
      <input aria-label="Артикул" placeholder="  "><textarea class="transparent" placeholder="Подсказка" aria-label="Описание"></textarea>
      <label for="labeled">Товар</label><input id="labeled">
      <label><input>Название</label>
      <span id="visible-name">Склад</span><input aria-labelledby="visible-name">
      <input placeholder="Введите имя"><input value="известное значение">
      <input hidden><input type="checkbox"><details><input aria-label="Закрытое поле"></details>
      <div data-v20-open><textarea aria-label="Комментарий"></textarea></div>
    `);
    assert.deepEqual((await page.evaluate(emptyFields)).map(item => item.text),
      ['Поиск', 'Артикул', 'Описание', 'Комментарий']);
    assert.deepEqual((await page.evaluate(emptyFields, {overlayOnly:true})).map(item => item.text), ['Комментарий']);
    await page.locator('#query').evaluate(el => el.placeholder = 'Поиск');
    assert.deepEqual((await page.evaluate(emptyFields)).map(item => item.text), ['Артикул', 'Описание', 'Комментарий']);
  } finally {
    await browser.close();
  }
});
