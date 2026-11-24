const { visualReadability } = require('./v20.cjs');
const { emptyFields } = require('./empty-fields.cjs');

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
const actionTimeout = 3000;
const surfaceTimeout = 2000;

function openedSurface({ selector, prior, item, kind }) {
  const visible = el => el?.checkVisibility({ visibilityProperty:true }) && el.getBoundingClientRect().width > 1;
  if (item.matches('.p23-layout-toolbar button[aria-pressed="true"]')) return item.parentElement;
  const controlled = document.getElementById(item.getAttribute('aria-controls') || '');
  if (visible(controlled) && !prior.includes(controlled)) {
    const enclosing = controlled.closest('[role="menu"],[role="listbox"],[role="dialog"],[role="alertdialog"],.shell-side-panel');
    return enclosing && !prior.includes(enclosing) ? enclosing : controlled;
  }
  const fresh = [...document.querySelectorAll(selector)].filter(el =>
    !prior.includes(el) && (kind === 'chart-tooltip' || !el.matches('.chart-tooltip')) && visible(el));
  if (fresh.length) return fresh.find(el => el.matches('[role="dialog"],[role="menu"],[role="listbox"],.shell-side-panel')) || fresh[0];
  if (item.getAttribute('aria-expanded') === 'true' && item.nextElementSibling?.matches('div,section,ul') &&
      visible(item.nextElementSibling)) return item.nextElementSibling;
  return null;
}

function inventory({ trigger, inspect, skip }) {
  const allow = new RegExp(inspect, 'iu'), deny = new RegExp(skip, 'iu');
  const itemKeys = new Set();
  const bodyBlocked = getComputedStyle(document.body).pointerEvents === 'none';
  const modal = [...document.querySelectorAll('[role="dialog"],[role="alertdialog"]')].filter(el =>
    el.checkVisibility({visibilityProperty:true}) &&
    (bodyBlocked || el.getAttribute('aria-modal') === 'true' || el.matches('.dialog[data-state="open"]'))).at(-1);
  return [...document.querySelectorAll(trigger)].flatMap((el, index) => {
    if ((modal && !modal.contains(el)) || !el.checkVisibility({opacityProperty: true, visibilityProperty: true}) ||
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

async function inspectOpenElements(page, { limit, onDefect, onOpen, checkedShell = new Set(), checkEmptyFields = false }) {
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
  const originalUrl = page.url();
  for (const item of queue) {
    if (results.length >= limit || page.url() !== originalUrl) break;
    if (seen.has(item.key)) continue;
    seen.add(item.key);
    const result = { kind: item.kind, name: item.name, outcome: 'no-open' };
    results.push(result);
    const button = page.locator(`[data-v20-trigger="${item.index}"]`);
    const scroll = await page.evaluate(() => ({ x: scrollX, y: scrollY }));
    const baseline = await page.evaluateHandle(selector => [...document.querySelectorAll(selector)].filter(el =>
      el.checkVisibility({visibilityProperty:true}) && el.getBoundingClientRect().width > 1), surface);
    let handle, opened, closeSurface = false, nestedOpened = false;
    try {
      if (!await button.count()) {
        result.outcome = 'changed-trigger';
        result.detail = 'Trigger was removed after another probe';
        continue;
      }
      handle = await button.elementHandle({timeout:actionTimeout});
      // The DOM can change after reading a select or a data-driven dialog.
      // Require the original trigger label before interacting at its index.
      const unchanged = await handle.evaluate((el, name) => {
        const text = (el.getAttribute('aria-label') || el.textContent || '').trim().replace(/\s+/g, ' ');
        return !text || text.slice(0,100) === name;
      }, item.name);
      if (!unchanged) {
        result.outcome = 'changed-trigger';
        result.detail = 'Trigger label changed after another probe';
        continue;
      }
      if (item.kind === 'tooltip') {
        await handle.hover({timeout:actionTimeout});
      } else if (item.kind === 'chart-tooltip') {
        await handle.scrollIntoViewIfNeeded({timeout:actionTimeout});
        await handle.press('ArrowRight', {timeout:actionTimeout});
      } else {
        await handle.click({timeout:actionTimeout});
      }
      if (page.url() !== originalUrl) { result.outcome = 'navigated'; break; }
      const args = {selector: surface, prior: baseline, item: handle, kind:item.kind};
      opened = await page.evaluateHandle(openedSurface, args);
      if (!opened.asElement() && ['select', 'menu', 'chart-menu', 'popover', 'chart-tooltip'].includes(item.kind)) {
        await opened.dispose();
        opened = await page.waitForFunction(openedSurface, args, {timeout:surfaceTimeout}).catch(() => null);
      }
      const target = opened?.asElement();
      if (!target) {
        if (item.kind === 'tooltip') result.outcome = 'native-title';
        else if (await handle.evaluate(el => el.getAttribute('aria-expanded') === 'true' || el.closest('details')?.open))
          result.outcome = 'inline-expanded';
        else result.detail = 'Activation produced no visible surface or expanded state';
        continue;
      }
      closeSurface = await target.evaluate(el => el.matches('[role="menu"],[role="listbox"],[role="dialog"],[role="alertdialog"],.shell-side-panel,.mobile-navigation'));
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
          if (checkEmptyFields) found.push(...await page.evaluate(emptyFields, {overlayOnly:true}));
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
      const actions = page.locator('[role="menu"]:visible').last().locator('[role="menuitem"]:visible')
        .filter({hasText:/^(?:Редактировать|Изменить|Почему\?|Открыть детали|Просмотр|Настроить график|Как считаем)$/iu});
      if (result.shape === 'menu' && await actions.count()) {
        const label = (await actions.first().innerText()).trim();
        await actions.first().click({timeout:actionTimeout});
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
      const lines = String(error.message || error).split('\n');
      result.detail = [lines[0], lines.find(line => /intercepts pointer events|not visible|not stable|outside of the viewport|detached from/.test(line))]
        .filter(Boolean).map(line => line.trim().replace(/\x1b\[[\d;]*m/g, '')).join(' · ').slice(0, 240);
    } finally {
      await baseline.dispose();
      if (page.url() === originalUrl) {
        if (closeSurface || nestedOpened) await page.keyboard.press('Escape').catch(() => {});
        if (nestedOpened && await opened?.asElement()?.isVisible().catch(() => false))
          await page.keyboard.press('Escape').catch(() => {});
        if (closeSurface) {
          const panel = opened?.asElement();
          const hidden = await panel?.waitForElementState('hidden', {timeout:500}).then(() => true, () => false);
          if (!hidden) {
            const close = await panel?.$('button[aria-label="Закрыть"]');
            await close?.click({timeout:actionTimeout}).catch(() => {});
            await close?.dispose();
            await panel?.waitForElementState('hidden', {timeout:surfaceTimeout}).catch(() => {});
          }
        }
        if (item.kind === 'chart-tooltip') await page.mouse.move(1, 1).catch(() => {});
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
      await handle?.dispose();
      await opened?.dispose();
    }
  }
  await page.locator('[data-v20-trigger]').evaluateAll(nodes => nodes.forEach(node => node.removeAttribute('data-v20-trigger')));
  return { candidates: candidates.length, results, defects };
}

module.exports = { inspectOpenElements, inventory };
