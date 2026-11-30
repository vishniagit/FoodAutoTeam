// Runs in the browser, with no dependency on the sweep runner.
function emptyTable() {
  const main = document.querySelector('main');
  if (!main) return [];
  const visible = el => el.checkVisibility({ visibilityProperty: true }) && el.getClientRects().length > 0;
  const hasVisible = (region, selector) => [...region.querySelectorAll(selector)].some(visible);
  const counters = main.innerText.matchAll(/(?:Найдено|Загружено)\s*:?\s*(\d+(?:[ \u00a0\u202f]\d{3})*)(?!\d)/giu);
  const resultsExist = [...counters].some(([, count]) => Number(count.replace(/\s/g, '')) > 0);
  const loaded = '[data-has-rows="true"], [data-loaded="true"], [data-data-loaded="true"]';
  const empty = '.empty, [data-empty]:not([data-empty="false"]), [data-empty-state]';
  const emptyCopy = /^(Нет данных|Пока ничего нет|Ничего не найдено|Нет строк|Нет записей)(?:[.!\s]|$)/i;
  const busy = '[aria-busy="true"], .skeleton, .p-skeleton, [class*="spinner"]';
  return [...main.querySelectorAll('table')].flatMap(table => {
    const header = table.tHead;
    if (!header || !visible(header) || !table.tBodies.length ||
        hasVisible(table, 'tbody tr:not([aria-hidden="true"])')) return [];
    const region = table.closest('[data-table-region],.p23-block,.card') ?? table.parentElement;
    const explained = hasVisible(region, empty) || [...region.querySelectorAll('p,[role="status"]')]
      .some(el => visible(el) && emptyCopy.test(el.innerText.trim()));
    if (explained || hasVisible(region, busy) ||
        !(resultsExist || table.matches(loaded) || region.matches(loaded) || hasVisible(region, loaded))) return [];
    const { x, y, width: w, height: h } = header.getBoundingClientRect();
    return [{
      type: 'empty-table', text: (table.caption?.textContent || header.innerText).trim().slice(0, 120),
      detail: 'Данные есть, но в tbody нет строк',
      path: `main table:nth-of-type(${[...table.parentElement.children].filter(el => el.tagName === 'TABLE').indexOf(table) + 1})`,
      rect: { x, y, w, h },
    }];
  });
}

module.exports = { emptyTable };
