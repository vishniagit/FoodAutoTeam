const {test} = require('node:test');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PW);
const {inspectOpenElements} = require('./v20-interactions.cjs');

test('opening waits for a delayed popup and keeps the original dialog open', async () => {
  const browser = await chromium.launch({executablePath:process.env.CH, args:['--no-sandbox','--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage();
    await page.setContent(`
      <main>
      <button aria-haspopup="listbox" aria-expanded="false">Фоновое меню</button>
      <section role="dialog" aria-modal="true" aria-label="Черновик">
        <button aria-haspopup="listbox" aria-expanded="false" aria-controls="options">Площадка</button>
        <button aria-haspopup="listbox" aria-expanded="false" aria-controls="owners">Исполнитель</button>
      </section></main>
      <script>
        const draft = document.querySelector('[role="dialog"]');
        draft.addEventListener('click', event => {
          const button = event.target;
          setTimeout(() => {
            const list = document.createElement('div');
            list.id = button.getAttribute('aria-controls');
            list.setAttribute('role','listbox');
            list.textContent = 'Доступные варианты';
            draft.append(list);
            button.setAttribute('aria-expanded','true');
          }, 900);
        });
        document.addEventListener('keydown', event => {
          if (event.key !== 'Escape') return;
          const open = draft.querySelector('[role="listbox"]');
          if (!open) {draft.remove(); return;}
          draft.querySelector('[aria-controls="' + open.id + '"]').setAttribute('aria-expanded','false');
          open.remove();
        });
      </script>
    `);
    const {results} = await inspectOpenElements(page, {limit:2, onDefect:async () => {}, onOpen:async () => {}});
    assert.deepEqual(results.map(item => [item.name,item.outcome]), [
      ['Площадка','opened'],
      ['Исполнитель','opened'],
    ]);
    assert.equal(await page.getByRole('dialog',{name:'Черновик'}).count(), 1);
    assert.equal(await page.getByRole('listbox').count(), 0);

    await page.setContent(`
      <main>
        <button aria-haspopup="dialog" aria-controls="filters" onclick="sheet.hidden=false">Фильтры</button>
        <button aria-haspopup="dialog" aria-controls="help" onclick="helpDialog.hidden=false">Справка</button>
        <section id="sheet" role="dialog" hidden>
          <div id="filters">Список фильтров</div>
          <button aria-label="Закрыть" onclick="sheet.hidden=true">×</button>
        </section>
        <section id="helpDialog" role="dialog" hidden>
          <div id="help">Справочная информация</div>
          <button aria-label="Закрыть" onclick="helpDialog.hidden=true">×</button>
        </section>
      </main>
    `);
    const mobile = await inspectOpenElements(page, {limit:2, onDefect:async () => {}, onOpen:async () => {}});
    assert.deepEqual(mobile.results.map(item => [item.name,item.shape,item.outcome]), [
      ['Фильтры','dialog','opened'],
      ['Справка','dialog','opened'],
    ]);
    assert.equal(await page.getByRole('dialog').count(), 0);
  } finally {
    await browser.close();
  }
});
