const { visualReadability } = require('./v20.cjs');

const surface = [
  '[role="menu"]', '[role="listbox"]', '[role="dialog"]', '[role="alertdialog"]',
  '[role="tooltip"]', '.chart-tooltip', '[data-sonner-toast]', '.shell-side-panel', '.mobile-navigation',
  'details[open] > :not(summary)', '[data-v20-open]',
].join(',');
const trigger = [
  'summary', '[aria-haspopup]', 'button[aria-expanded="false"]', '.chart[tabindex="0"]',
  'main button[title]', 'main a[title]', 'main [title]',
  'main button', 'main [role="button"]', '.mobile-tabbar button', 'header button',
].join(',');
const inspectLabel = /^(?:новая? |новый |новое |создать(?:\s|$)|добавить(?:\s|$)|настроить(?:\s|$)|редактировать(?:\s|$)|изменить(?:\s|$)|открыть детали|просмотр(?:\s|$)|почему(?:\?| так)|пробный прогон$|подробнее|как (?:считаем|это работает)|помощь|справка|уведомления|показать (?:детали|настройки)|действия с графиком|все разделы|ещё$)/iu;
const skipLabel = /(?:выход|выйти|отправить|удалить|синхронизи|пересчита|импортировать|загрузить файл|добавить строку|добавить ячейку|создать задачу из|создать пустую|создать по шаблону)/iu;

function inventory({ trigger, inspect, skip }) {
  const allow = new RegExp(inspect, 'iu'), deny = new RegExp(skip, 'iu');
  const itemKeys = new Set();
  return [...document.querySelectorAll(trigger)].flatMap((el, index) => {
    if (!el.checkVisibility({opacityProperty: true, visibilityProperty: true}) ||
        !el.getBoundingClientRect().width || el.closest('[hidden],[inert],:disabled,[aria-disabled="true"],[aria-hidden="true"]')) return [];
    const name = (el.getAttribute('aria-label') || el.textContent || '').trim().replace(/\s+/g, ' ');
    const title = el.getAttribute('title');
    const popup = el.getAttribute('aria-haspopup');
    const expanded = el.getAttribute('aria-expanded');
    const summary = el.matches('summary') && !el.parentElement.open;
    const role = el.getAttribute('role');
    if (deny.test(name)) return [];
    let kind;
    if (el.matches('.chart-menu-trigger[aria-expanded="false"]')) kind = 'chart-menu';
    else if (summary) kind = el.closest('.chart-menu') ? 'chart-menu' : 'disclosure';
    else if (el.matches('.chart[tabindex="0"]')) kind = 'chart-tooltip';
    else if (el.matches('.p23-layout-toolbar button[aria-pressed="false"]')) kind = 'layout';
    else if ((role === 'combobox' || popup === 'listbox') && expanded !== 'true') kind = 'select';
    else if (popup && popup !== 'false' && expanded !== 'true') kind = popup === 'dialog' ? 'popover' : 'menu';
    else if (expanded === 'false') kind = 'expand';
    else if (title && !el.matches('button,a,[role="button"]') && el.scrollWidth > el.clientWidth + 2) kind = 'tooltip';
    else if (['button'].includes(el.localName) || role === 'button') {
      if (allow.test(name) && name.length < 100) kind = 'form-or-panel';
    }
    if (!kind) return [];
    const classes = [...el.classList].slice(0, 3).join('.');
    const row = el.closest('tr,[role="row"],[data-row-id],.p26-row-card,.mobile-table-card');
    const block = el.closest('[data-block-id],[data-chart-id],table,[role="grid"],.card');
    const section = block?.getAttribute('data-block-id') || block?.getAttribute('data-chart-id') ||
      block?.getAttribute('aria-label') || block?.querySelector('caption,h2,h3')?.textContent?.trim() ||
      block?.classList[0] || '';
    const label = row && (kind === 'menu' || kind === 'expand') ? name.split(':')[0] : name || title || kind;
    const key = [kind, section, classes, label.length < 90 ? label : label.slice(0, 60)].join('|');
    if (itemKeys.has(key)) return [];
    itemKeys.add(key);
    return [{index, kind, name: (name || title || kind).slice(0, 100), key, shell: !el.closest('main')}];
  });
}

async function inspectOpenElements(page, { limit, onDefect, onOpen, checkedShell = new Set() }) {
  const candidates = await page.evaluate(inventory, { trigger, inspect: inspectLabel.source, skip: skipLabel.source });
  await page.locator(trigger).evaluateAll((nodes, candidates) => {
    for (const item of candidates) nodes[item.index]?.setAttribute('data-v20-trigger', String(item.index));
  }, candidates);
  const results = [], defects = [];
  const seen = new Set();
  // Try the overlays with stable semantic triggers first.
  const order = ['chart-menu', 'menu', 'select', 'popover', 'layout', 'form-or-panel', 'expand', 'disclosure', 'chart-tooltip', 'tooltip'];
  const grouped = order.map(kind => candidates.filter(item => item.kind === kind && (!item.shell || !checkedShell.has(item.key))));
  const queue = [];
  for (let i = 0; grouped.some(group => group.length > i); i++) {
    queue.push(...grouped.flatMap(group => group[i] || []));
  }
  const activeSurfaces = page.locator(surface).filter({visible:true});
  const originalUrl = page.url();
  for (const item of queue) {
    if (results.length >= limit || page.url() !== originalUrl) break;
    if (seen.has(item.key)) continue;
    seen.add(item.key);
    const result = { kind: item.kind, name: item.name, outcome: 'no-open' };
    results.push(result);
    const button = page.locator(`[data-v20-trigger="${item.index}"]`);
    const scroll = await page.evaluate(() => ({ x: scrollX, y: scrollY }));
    const prior = await activeSurfaces.all();
    const baseline = await Promise.all(prior.map(el => el.elementHandle().catch(() => null)));
    let nestedOpened = false;
    try {
      const handle = await button.elementHandle({timeout:800});
      // The DOM can change after reading a select or a data-driven dialog.
      // Require the original trigger label before interacting at its index.
      const unchanged = await handle.evaluate((el, name) => {
        const text = (el.getAttribute('aria-label') || el.textContent || '').trim().replace(/\s+/g, ' ');
        return !text || text.slice(0,100) === name;
      }, item.name);
      if (!unchanged) { result.outcome = 'changed-trigger'; continue; }
      if (item.kind === 'tooltip') {
        await handle.hover({timeout:800});
      } else if (item.kind === 'chart-tooltip') {
        await handle.press('ArrowRight', {timeout:800});
        await page.locator('.chart-tooltip:visible').first().waitFor({state:'visible',timeout:450}).catch(() => {});
      } else {
        await handle.click({timeout:800});
      }
      if (page.url() !== originalUrl) { result.outcome = 'navigated'; break; }
      const opened = await page.evaluateHandle(({selector, prior, item, kind}) => {
        if (item.matches('.p23-layout-toolbar button[aria-pressed="true"]')) return item.parentElement;
        const fresh = [...document.querySelectorAll(selector)].filter(el =>
          !prior.includes(el) && (kind === 'chart-tooltip' || !el.matches('.chart-tooltip')) &&
          el.checkVisibility({visibilityProperty:true}) && el.getBoundingClientRect().width > 1);
        if (fresh.length) return fresh.find(el => el.matches('[role="dialog"],[role="menu"],[role="listbox"],.shell-side-panel')) || fresh[0];
        if (item.getAttribute('aria-expanded') === 'true') {
          const target = document.getElementById(item.getAttribute('aria-controls') || '') ||
            (item.nextElementSibling?.matches('div,section,ul') ? item.nextElementSibling : null);
          if (target?.checkVisibility({visibilityProperty:true})) return target;
        }
        return null;
      }, {selector: surface, prior: baseline, item: handle, kind:item.kind});
      const target = opened.asElement();
      if (!target) {
        if (item.kind === 'tooltip') result.outcome = 'native-title';
        else if (await handle.evaluate(el => el.getAttribute('aria-expanded') === 'true' || el.closest('details')?.open))
          result.outcome = 'inline-expanded';
        continue;
      }
      result.outcome = 'opened';
      if (item.shell) checkedShell.add(item.key);
      async function measure(target, record) {
        await target.evaluate(el => el.setAttribute('data-v20-open',''));
        try {
          const geometry = await target.evaluate(el => {
            const box = el.getBoundingClientRect();
            const scrollable = [...[el], ...el.querySelectorAll('*')].filter(node =>
              node.scrollHeight > node.clientHeight + 2 && node.clientHeight > 2 &&
              ['auto','scroll'].includes(getComputedStyle(node).overflowY));
            const canScroll = scrollable.map(node => {
              const previous = node.scrollTop;
              node.scrollTop = previous ? 0 : node.scrollHeight;
              const moved = node.scrollTop !== previous;
              node.scrollTop = previous;
              return moved;
            });
            return { shape: el.getAttribute('role') || el.classList[0] || el.localName,
              rect: { x: Math.round(box.x + scrollX), y: Math.round(box.y + scrollY), w: Math.round(box.width), h: Math.round(box.height) },
              scrollable: canScroll.length, scrollVerified: canScroll.filter(Boolean).length };
          });
          Object.assign(record, geometry);
          const found = await page.evaluate(visualReadability, {overlayOnly:true});
          for (const defect of found) {
            defect.opener = record.name;
            defect.crop = await onDefect(defect);
            defects.push(defect);
          }
          record.defects = found.length;
          record.page = await onOpen(record);
        } finally { await target.evaluate(el => el.removeAttribute('data-v20-open')).catch(() => {}); }
      }
      await measure(target, result);
      const actions = page.locator('[role="menuitem"]').filter({visible:true})
        .filter({hasText:/^(?:Редактировать|Изменить|Почему\?|Открыть детали|Просмотр|Настроить график|Как считаем)$/iu});
      if (await actions.count()) {
        const label = (await actions.first().innerText()).trim();
        await actions.first().click({timeout:800});
        if (page.url() === originalUrl) {
          const panel = page.locator('[role="dialog"],.shell-side-panel').filter({visible:true}).last();
          if (await panel.count()) {
            const child = { kind:'nested-form-or-panel', name: label, outcome:'opened' };
            results.push(child);
            nestedOpened = true;
            await measure(await panel.elementHandle(), child);
          }
        }
      }
    } catch (error) {
      result.outcome = 'interaction-error';
      result.detail = String(error.message || error).split('\n')[0].slice(0, 160);
    } finally {
      for (const handle of baseline) await handle?.dispose();
      if (page.url() === originalUrl) {
        await page.keyboard.press('Escape').catch(() => {});
        if (item.kind === 'chart-tooltip') await page.mouse.move(1, 1).catch(() => {});
        if (nestedOpened) await page.keyboard.press('Escape').catch(() => {});
        if (item.kind === 'layout') await page.locator('.p23-layout-toolbar button[aria-pressed="true"]:visible').first().click({timeout:400}).catch(() => {});
        if (['disclosure','chart-menu'].includes(item.kind)) {
          await button.evaluate(el => {
            if (el.parentElement instanceof HTMLDetailsElement) el.parentElement.open = false;
          }, undefined, {timeout:300}).catch(() => {});
        } else if (item.kind === 'expand') {
          const stillExpanded = await button.getAttribute('aria-expanded', {timeout:300}).then(value => value === 'true').catch(() => false);
          if (stillExpanded) await button.click({timeout:400}).catch(() => {});
        }
        await page.evaluate(({x,y}) => scrollTo({left:x, top:y, behavior:'instant'}), scroll).catch(() => {});
      }
    }
  }
  await page.locator('[data-v20-trigger]').evaluateAll(nodes => nodes.forEach(node => node.removeAttribute('data-v20-trigger')));
  return { candidates: candidates.length, results, defects };
}

module.exports = { inspectOpenElements, inventory };
