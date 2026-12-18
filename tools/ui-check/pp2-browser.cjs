/** PP2 visual matrix and manual RFQ/quote flow in one Chromium process. */
const { fixturePassword } = require('./fixture-password.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const base = process.env.BASE || 'http://127.0.0.1:13242';
const shots = process.env.PP2_SHOTS;
if (!shots) throw new Error('Set PP2_SHOTS');
fs.mkdirSync(shots, { recursive: true });
const visual = '/new-products?kind=idea&selected=pp2-visual-idea';
const flow = '/new-products?kind=idea&selected=pp2-flow-idea';
process.env.ROUTES = visual;
process.env.MATRIX = '0';
process.env.MAX_TABS = '0';

const supplierBlock = page => page.locator('[data-pp1]').last();
const panel = (page, name) => page.locator(`[data-pp2="${name}"]`).last();
const open = (page, name) => supplierBlock(page).getByRole('button', { name, exact: true }).click();
const screenshot = async (page, anchor, name) => {
  await anchor.evaluate(element => element.scrollIntoView({ block: 'start' }));
  await page.screenshot({ path: path.join(shots, name + '.png') });
};
const future = (days) => new Date(Date.now() + 86400000 * days).toISOString().slice(0, 10);

async function capture({ page, role, theme, width, route }) {
  page.setDefaultTimeout(12000);
  const view = route.endsWith('pp2=rfq') ? 'rfq' : 'comparison';
  const block = supplierBlock(page);
  await open(page, view === 'rfq' ? 'RFQ и КП' : 'Сравнение и выбор');
  const scope = panel(page, view);
  if (view === 'comparison') {
    await scope.getByText('Расчёт подтверждён', { exact: true }).filter({ visible: true }).first().waitFor();
    assert.equal(await scope.locator('.pp2-matrix').isVisible(), width === 1440);
    assert.equal(await scope.locator('.pp2-narrow').isVisible(), width === 390);
    if (width === 1440) {
      assert.ok(await scope.locator('.pp2-wide').evaluate(table => table.scrollWidth <= table.clientWidth + 1),
        'Both candidate columns fit the inspector');
    }
    if (role === 'head') {
      await scope.getByText('Полная стоимость единицы', { exact: true }).filter({ visible: true }).waitFor();
      await scope.getByText(/67,50\s₽/).filter({ visible: true }).waitFor();
    } else {
      assert.equal(await scope.getByText('Полная стоимость единицы', { exact: true }).count(), 0);
      assert.equal(await block.getByRole('button', { name: 'RFQ и КП', exact: true }).count(), 0);
    }
  } else {
    await scope.getByText('Письмо отправлено', { exact: true }).waitFor();
    await scope.getByText('Подтверждено закупщиком', { exact: true }).filter({ visible: true }).first().waitFor();
  }
  assert.ok(await scope.evaluate(element => element.scrollWidth <= element.clientWidth + 1), 'PP2 content fits its container');
  await screenshot(page, block, `${role}-${view}-${width}-${theme}`);
  if (view === 'comparison' && role === 'head' && width === 390) {
    await screenshot(page, scope.locator('.pp2-metrics > div').filter({ hasText: 'Полная стоимость единицы' }),
      'head-comparison-economics-390-dark');
    await block.evaluate(element => element.scrollIntoView({ block: 'start' }));
  }
}

async function session(browser, role, width) {
  const page = await browser.newPage({ viewport: { width, height: 900 }, serviceWorkers: 'block',
    colorScheme: 'dark', timezoneId: 'Europe/Moscow', permissions: ['clipboard-read', 'clipboard-write'], acceptDownloads: true });
  page.setDefaultTimeout(12000);
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== base && !['blob:', 'data:'].includes(url.protocol)) return route.abort();
    return route.continue();
  });
  await page.route('**/api/v3/me', async route => {
    const response = await route.fetch();
    const me = await response.json();
    if (me.prefs) me.prefs = {...me.prefs, theme: 'dark', open_tabs: [], reduced_motion: true,
      help_progress: Object.fromEntries(['shell', 'home', 'new-products'].flatMap(section =>
        [1, 2, 3].map(n => [`${section}-v${n}`, 'skipped']))), onboarding: {dismissed: true}};
    await route.fulfill({response, json: me});
  });
  const response = await page.request.post(base + '/api/auth/local/login', {
    headers: { origin: base }, data: { login: 'pp2-' + role, password: fixturePassword() },
  });
  assert.ok(response.ok(), `Login ${role} returned ${response.status()}`);
  await page.goto(base + flow, { waitUntil: 'domcontentloaded' });
  await open(page, 'RFQ и КП');
  return page;
}

const fill = (scope, name, value) => scope.getByLabel(name, { exact: true }).fill(value);
const pick = (scope, name, value) => scope.getByLabel(name, { exact: true }).selectOption(value);
const click = (scope, name) => scope.getByRole('button', { name, exact: true }).click();

async function manualFlow(browser) {
  const buyer = await session(browser, 'buyer', 390);
  try {
    const scope = panel(buyer, 'rfq');
    await click(scope, 'Подготовить запрос КП');
    await pick(scope, 'Кандидат', 'pp2-flow-candidate-1');
    await fill(scope, 'Количество в партии, шт.', '1200');
    await fill(scope, 'Точка поставки', 'Склад Владимир');
    await fill(scope, 'Объём образца, шт.', '12');
    await fill(scope, 'Срок ответа', future(30));
    await pick(scope, 'Модель НДС', 'net');
    await click(scope, 'Создать запрос');
    await scope.getByText('ИИ выключен администратором.', { exact: true }).waitFor();
    await click(scope, 'Скопировать письмо');
    assert.match(await buyer.evaluate(() => navigator.clipboard.readText()), /Серийная партия: 1200 шт\./);
    await click(scope, 'Отметить отправленным');
    await fill(scope, 'Адресат или отправитель', 'fixture@example.invalid');
    await fill(scope, 'Канал', 'Почта');
    await click(scope, 'Записать событие');
    await scope.getByText('Письмо отправлено', { exact: true }).waitFor();
    await click(scope, 'Добавить КП');
    await fill(scope, 'Источник КП', 'Позвонили по поводу условий поставки');
    await fill(scope, 'Условия оплаты', 'Оплата по счёту');
    await click(scope, 'Подтвердить КП');
    await scope.getByText('Оплата по счёту', { exact: false }).filter({ visible: true }).waitFor();
    await click(scope, 'Создать новую редакцию');
    await scope.locator('input[type=file]').setInputFiles({
      name: 'Коммерческое предложение.txt', mimeType: 'text/plain',
      buffer: Buffer.from('Условия серийной партии\nЦена 10,00 EUR за упаковку\nСклад Владимир'),
    });
    const extracted = scope.locator('details').filter({ has: buyer.locator('summary', { hasText: 'Извлечённый текст' }) });
    await extracted.locator('summary').click();
    await extracted.getByText('Цена 10,00 EUR за упаковку').waitFor();
    await pick(scope, 'Единица цены и заказа', 'pack');
    await fill(scope, 'Штук в упаковке', '12');
    await fill(scope, 'Фасовка в КП', 'Дой-пак 300 г');
    await fill(scope, 'Точка поставки в КП', 'Склад Владимир');
    await fill(scope, 'КП действует до', future(35));
    await fill(scope, 'Условия оплаты', 'Аванс и доплата после приёмки');
    await click(scope, 'Добавить тариф');
    const tier = scope.getByRole('group', { name: 'Тариф 1' });
    await fill(tier, 'Объём от', '100');
    await fill(tier, 'Объём до', '200');
    await fill(tier, 'МОК', '80');
    await fill(tier, 'Кратность', '10');
    await fill(tier, 'Цена за единицу', '10,00');
    await fill(tier, 'Валюта тарифа', 'EUR');
    await pick(tier, 'Цена за единицу · основание', 'fragment');
    await fill(tier, 'Цена за единицу · страница', '1');
    await fill(tier, 'Цена за единицу · строка', '2');
    const fragment = tier.getByText('Цена 10,00 EUR за упаковку');
    await fragment.waitFor();
    await screenshot(buyer, fragment.locator('..').locator('..'), 'buyer-quote-fragment-390-dark');
    await click(scope, 'Подтвердить КП');

    const downloaded = buyer.waitForEvent('download');
    await click(scope, 'Скачать исходный файл');
    assert.equal((await downloaded).suggestedFilename(), 'Коммерческое предложение.txt');

    await click(scope, 'Записать ответ');
    await fill(scope, 'Адресат или отправитель', 'fixture@example.invalid');
    await fill(scope, 'Канал', 'Почта');
    const linked = scope.getByLabel('Редакция КП из ответа', { exact: true });
    await linked.selectOption({ label: '2' });
    await click(scope, 'Записать событие');
    await scope.getByText('Ответ получен', { exact: true }).waitFor();

    const finance = await session(browser, 'finance', 1440);
    try {
      const view = panel(finance, 'rfq');
      await click(view, 'Проверить курс и налоговую базу');
      await fill(view, 'Ручной курс, ₽ за единицу валюты', '90');
      await fill(view, 'Дата курса', future(-1));
      await fill(view, 'Основание курса', 'Ведомость финансов');
      await pick(view, 'НДС в цене поставщика', 'yes');
      await fill(view, 'Ставка НДС, %', '20');
      await fill(view, 'Налоговая база и пояснение', 'НДС включён');
      await fill(view, 'Версия условий НДС', 'Условия КП');
      for (const key of ['Доставка', 'Пошлины', 'Дополнительные налоги', 'Сертификация', 'Разовые расходы']) {
        const group = view.getByRole('group', { name: key, exact: true });
        await pick(group, 'Учёт статьи', key === 'Доставка' ? 'add' : 'not_applicable');
        if (key === 'Доставка') await fill(group, 'Сумма, ₽', '6000');
        await fill(group, 'Основание суммы или исключения', 'Согласовано по КП');
      }
      await view.getByRole('checkbox', { name: 'Логистика', exact: true }).check();
      await click(view, 'Подтвердить расчёт');
      await view.getByText(/Расчёт подтверждён финансами/).waitFor();
      await open(finance, 'Сравнение и выбор');
      await panel(finance, 'comparison').getByText(/67,50\s₽/).filter({ visible: true }).waitFor();
    } finally { await finance.close(); }

    await click(scope, 'Создать новую редакцию');
    await scope.locator('input[type=file]').setInputFiles({
      name: 'КП с печатью.pdf', mimeType: 'application/pdf',
      buffer: fs.readFileSync(process.env.PP2_FIXTURE_PDF),
    });
    const fallback = scope.getByText(/Текст из PDF не извлечён: на сервере нет модуля разбора PDF|В документе нет текстового слоя/);
    await fallback.waitFor();
    await screenshot(buyer, fallback.locator('..'), 'buyer-pdf-manual-390-dark');
    const pdfDownload = buyer.waitForEvent('download');
    await click(scope, 'Скачать исходный файл');
    assert.equal((await pdfDownload).suggestedFilename(), 'КП с печатью.pdf');
    await fill(scope, 'Условия оплаты', 'Оплата из PDF внесена вручную');
    await click(scope, 'Подтвердить КП');
    await scope.getByText('Оплата из PDF внесена вручную', { exact: false }).filter({ visible: true }).waitFor();
    await click(scope, 'Закрыть запрос');
    await click(scope, 'Записать событие');
    await scope.getByText('Запрос закрыт', { exact: true }).waitFor();
    console.log('PP2 Playwright: RFQ, copied letter, correspondence, manual and TXT quotes, finance, comparison, PDF fallback and closure');
  } finally { await buyer.close(); }
}

require('./sweep.cjs').main({
  onState: capture,
  afterSweep: manualFlow,
  routesForRole: role => role === 'head' ? [visual + '&pp2=rfq', visual + '&pp2=comparison'] : [visual + '&pp2=comparison'],
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
