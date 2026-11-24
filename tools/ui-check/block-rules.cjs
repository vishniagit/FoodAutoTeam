// H17 block rules (docs/platform/design/block-rules.md §9). Runs in the browser and
// returns {type, text, rect, path, detail} like the other sweep detectors.
// Types: button-tight, button-height, header-without-title, header-wrap-phone,
// control-outside-card, row-height, empty-gap, kpi-overflow, kpi-font,
// attention-stripe-overlap.
function blockRules() {
  const root = document.querySelector('main') || document.body;
  const defects = [];
  const shown = el => {
    if (!el.isConnected || el.closest('[hidden],[inert],.sr-only,[aria-hidden="true"]')) return false;
    if (!el.checkVisibility({visibilityProperty: true, opacityProperty: true})) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  };
  // Part of a control scrolled out of an inner scroller is not on screen: measure only what the clip boxes show.
  const visibleRect = el => {
    const r = el.getBoundingClientRect();
    let left = r.left, top = r.top, right = r.right, bottom = r.bottom;
    for (let a = el.parentElement; a && a !== document.documentElement; a = a.parentElement) {
      const o = getComputedStyle(a);
      if (o.overflowX === 'visible' && o.overflowY === 'visible') continue;
      const c = a.getBoundingClientRect();
      left = Math.max(left, c.left); top = Math.max(top, c.top); right = Math.min(right, c.right); bottom = Math.min(bottom, c.bottom);
    }
    return right - left > 1 && bottom - top > 1 ? new DOMRect(left, top, right - left, bottom - top) : null;
  };
  const box = el => { const r = el.getBoundingClientRect(); return {x: r.x + scrollX, y: r.y + scrollY, w: r.width, h: r.height}; };
  const path = el => { const parts = []; for (let n = el; n && n !== root && parts.length < 4; n = n.parentElement) parts.unshift([n.tagName.toLowerCase(), ...[...n.classList].slice(0, 2)].join('.')); return parts.join(' > '); };
  const label = el => (el.getAttribute('aria-label') || el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 60);
  const add = (type, el, detail) => defects.push({type, text: label(el), rect: box(el), path: path(el), detail});
  const round = v => Math.round(v * 10) / 10;
  const inFlow = el => { const s = getComputedStyle(el); return s.position !== 'absolute' && s.position !== 'fixed' && s.display !== 'none' && s.display !== 'contents'; };
  // Segmented controls and icon toggle strips share one track by design.
  const JOINED = '[role="tablist"],[role="radiogroup"],.segmented,.segmented-control,.chart-views,.chart-grain,.density-picker,.v6-task-views,.chart-legend';
  const CONTROL = 'button,a.button,[role="button"]';
  // Checkboxes, switches, radios and tabs are form/navigation controls with their own geometry rules.
  const controls = (scope, extra = '') => [...scope.querySelectorAll(CONTROL + extra)].filter(el => shown(el) && !el.closest(JOINED) && !el.classList.contains('kpi-link') && !el.matches('[role="checkbox"],[role="switch"],[role="radio"],[role="tab"],[role="menuitem"]'));
  const cards = [...root.querySelectorAll('.card')].filter(shown);
  const host = el => el.closest('.card,.page-header') || root;
  const sameLine = (a, b) => { const top = Math.max(a.top, b.top), bottom = Math.min(a.bottom, b.bottom); return bottom - top > Math.min(a.height, b.height) / 2; };

  for (const row of root.querySelectorAll(':is(li,.block-row,.card)[data-attention]')) {
    if (!shown(row)) continue;
    const style = getComputedStyle(row);
    // The solid inset shadow occupies the padding box and does not affect layout.
    const stripe = style.boxShadow.match(/\b([1-9]\d*(?:\.\d+)?)px 0px 0px 0px inset\b/);
    if (!stripe) continue;
    const start = row.getBoundingClientRect().left + parseFloat(style.borderLeftWidth);
    const end = start + Number(stripe[1]);
    const walker = document.createTreeWalker(row, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (!node.textContent.trim() || !shown(node.parentElement)) continue;
      const clip = visibleRect(node.parentElement);
      if (!clip) continue;
      range.selectNodeContents(node);
      const overlap = [...range.getClientRects()].some(rect =>
        Math.min(rect.right, clip.right, end) - Math.max(rect.left, clip.left, start) > 0.5);
      if (!overlap) continue;
      add('attention-stripe-overlap', row, 'text intersects the solid inset attention stripe');
      break;
    }
  }

  // button-tight / button-height: buttons on one line within one card or page header.
  // F21 field-tight: inputs, native selects and select triggers are checked the same way.
  const FIELD = 'input:not([type="checkbox"]):not([type="radio"]):not([type="hidden"]):not([type="file"]),select,textarea,[role="combobox"],.select';
  const INLINE_ACTION = '.explain-value,.p31-task-title';
  const pinnedCell = cell => cell && [cell, cell.closest('thead')]
    .some(element => element && getComputedStyle(element).position === 'sticky');
  const byHost = new Map();
  for (const button of controls(root, ',' + FIELD)) {
    const rect = visibleRect(button);
    if (!rect) continue;
    const group = host(button);
    if (!byHost.has(group)) byHost.set(group, []);
    byHost.get(group).push({button, rect});
  }
  for (const buttons of byHost.values()) {
    buttons.sort((a,b) => a.rect.top - b.rect.top);
    for (let i = 0; i < buttons.length; i++) {
      const {button:a, rect:ra} = buttons[i];
      for (let j = i + 1; j < buttons.length; j++) {
        const {button:b, rect:rb} = buttons[j];
        if (rb.top >= ra.bottom) break;
        if (!sameLine(ra, rb) || a.contains(b) || b.contains(a)) continue;
        // Fixed columns and table headers cover cells as they scroll past.
        const cellA = a.closest('td,th'), cellB = b.closest('td,th');
        if (cellA && cellB && cellA !== cellB && (pinnedCell(cellA) || pinnedCell(cellB))) continue;
        const gap = Math.max(ra.left, rb.left) - Math.min(ra.right, rb.right);
        const tight = a.matches(FIELD) || b.matches(FIELD) ? 'field-tight' : 'button-tight';
        if (gap < 6 && gap > -Math.min(ra.width, rb.width)) add(tight, ra.left < rb.left ? a : b, `${round(gap)} px between «${label(a)}» and «${label(b)}»; minimum 6`);
        else if (gap < 6) add(tight, a, `«${label(a)}» overlaps «${label(b)}»`);
        const comparableButtons = a.matches(INLINE_ACTION) === b.matches(INLINE_ACTION);
        if (tight === 'button-tight' && comparableButtons && a.parentElement === b.parentElement && gap < 48 && Math.abs(ra.height - rb.height) > 4)
          add('button-height', a, `heights ${round(ra.height)} and ${round(rb.height)} px in one group (tolerance 4)`);
      }
    }
  }

  // Header rules: a block header always has a title; on a phone actions stay on its row.
  const phone = innerWidth <= 480;
  for (const card of cards) {
    const heading = card.querySelector(':scope > .card-heading');
    if (!heading || !shown(heading)) continue;
    const title = [...heading.querySelectorAll('h1,h2,h3,h4,[role="heading"]')].find(el => shown(el) && el.textContent.trim());
    const own = controls(heading, ',a[href],select,input:not([type="hidden"])');
    if (!title) { if (own.length) add('header-without-title', heading, `${own.length} control(s) without a title: ${own.map(label).join(', ')}`); continue; }
    if (!phone) continue;
    const t = title.getBoundingClientRect();
    const trigger = card.querySelector(':scope > .block-menu-trigger');
    for (const control of [...own, ...(trigger && shown(trigger) ? [trigger] : [])]) {
      const r = control.getBoundingClientRect();
      if (r.top + r.height / 2 > t.bottom + 2) add('header-wrap-phone', control, `action top ${round(r.top - t.top)} px below the title top; title bottom ${round(t.height)} px`);
    }
  }

  // control-outside-card: block controls between cards, outside any card and the page header.
  const cardBoxes = cards.map(card => card.getBoundingClientRect());
  for (const control of [...root.querySelectorAll('button,a[href],[role="button"]')].filter(shown)) {
    if (control.closest('.card,.page-header,[role="dialog"],[role="tablist"],.tabs,nav,[data-radix-popper-content-wrapper]')) continue;
    // Form fields (select triggers, checkboxes, switches) are filters, not block controls.
    if (control.matches('[role="checkbox"],[role="switch"],[role="radio"],[role="combobox"],[role="tab"],.select,.checkbox')) continue;
    const r = control.getBoundingClientRect();
    const above = cardBoxes.some(c => c.bottom <= r.top + 1), below = cardBoxes.some(c => c.top >= r.bottom - 1);
    if (above && below) add('control-outside-card', control, 'control between cards, outside a card and the page header');
  }

  // row-height: sibling blocks that start on one line end on one line too.
  const parents = new Set(cards.map(card => card.closest('.p23-block') || card).map(el => el.parentElement));
  for (const parent of parents) {
    if (!parent) continue;
    // Each native disclosure can expand independently. Its collapsed and
    // expanded height is part of the control state, even in a shared row.
    const items = [...parent.children].filter(el =>
      el.matches('.p23-block,.card') && !el.matches('details') && shown(el) && inFlow(el));
    const rows = new Map();
    for (const el of items) { const r = el.getBoundingClientRect(); const key = Math.round(r.top / 3); (rows.get(key) || rows.set(key, []).get(key)).push([el, r]); }
    for (const row of rows.values()) {
      if (row.length < 2) continue;
      const heights = row.map(([, r]) => r.height);
      if (Math.max(...heights) - Math.min(...heights) > 8) add('row-height', row[0][0], `heights ${heights.map(round).join(', ')} px in one row (tolerance 8)`);
    }
  }

  // empty-gap: vertical emptiness inside a card between neighbouring children (and below the last one).
  for (const card of cards) {
    if (card.classList.contains('kpi')) continue;
    const style = getComputedStyle(card);
    const r = card.getBoundingClientRect();
    const inner = {top: r.top + parseFloat(style.borderTopWidth) + parseFloat(style.paddingTop), bottom: r.bottom - parseFloat(style.borderBottomWidth) - parseFloat(style.paddingBottom)};
    // A decorative chart is aria-hidden but still fills the card: geometry counts it.
    const painted = el => !el.closest('[hidden],[inert]') && el.checkVisibility({visibilityProperty: true}) && el.getBoundingClientRect().height > 1;
    const children = [...card.children].filter(el => painted(el) && inFlow(el)).map(el => [el, el.getBoundingClientRect()]).sort((a, b) => a[1].top - b[1].top);
    if (!children.length) continue;
    let bottom = inner.top, previous = null;
    for (const [el, cr] of children) {
      if (previous && cr.top - bottom > 48) add('empty-gap', el, `${round(cr.top - bottom)} px empty above «${label(el).slice(0, 30)}»; maximum 48`);
      bottom = Math.max(bottom, cr.bottom);
      previous = el;
    }
    if (inner.bottom - bottom > 48) add('empty-gap', card, `${round(inner.bottom - bottom)} px empty below the last child; maximum 48`);
  }

  // KPI tiles: nothing leaves the tile, the mini chart keeps the inner padding; one value size per row.
  const tiles = [...root.querySelectorAll('.kpi')].filter(shown);
  for (const tile of tiles) {
    const t = tile.getBoundingClientRect(), s = getComputedStyle(tile);
    const content = {left: t.left + parseFloat(s.borderLeftWidth) + parseFloat(s.paddingLeft) - 0.5, right: t.right - parseFloat(s.borderRightWidth) - parseFloat(s.paddingRight) + 0.5};
    for (const el of tile.querySelectorAll('*')) {
      if (!shown(el) || el.classList.contains('kpi-link') || el.closest('.block-menu-trigger,[data-radix-popper-content-wrapper]')) continue;
      // What an inner clipping box (an ellipsis label, a sparkline frame) hides is not an overflow.
      let r = el.getBoundingClientRect();
      for (let a = el.parentElement; a && a !== tile; a = a.parentElement) {
        const o = getComputedStyle(a);
        if (o.overflowX === 'visible' && o.overflowY === 'visible') continue;
        const c = a.getBoundingClientRect();
        r = {left: Math.max(r.left, c.left), right: Math.min(r.right, c.right), top: Math.max(r.top, c.top), bottom: Math.min(r.bottom, c.bottom)};
      }
      if (r.left < t.left - 0.5 || r.right > t.right + 0.5 || r.top < t.top - 0.5 || r.bottom > t.bottom + 0.5) { add('kpi-overflow', el, `child leaves the tile by ${round(Math.max(t.left - r.left, r.right - t.right, t.top - r.top, r.bottom - t.bottom))} px`); continue; }
      if (el.matches('.sparkline-control,svg.sparkline') && (r.left < content.left || r.right > content.right)) add('kpi-overflow', el, 'mini chart is outside the tile padding');
    }
    const value = tile.querySelector(':scope > .kpi-value, :scope > strong');
    if (value && shown(value) && value.scrollWidth > value.clientWidth + 1) add('kpi-overflow', value, `value is cut: needs ${value.scrollWidth} px, has ${value.clientWidth}`);
  }
  const valueSize = tile => {
    const value = tile.querySelector(':scope > .kpi-value, :scope > strong');
    if (!value) return null;
    let size = parseFloat(getComputedStyle(value).fontSize);
    for (const el of value.querySelectorAll('*')) if (shown(el) && [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) size = Math.max(size, parseFloat(getComputedStyle(el).fontSize));
    return size;
  };
  const tileRows = new Map();
  for (const tile of tiles) {
    const key = `${[...parents].indexOf(tile.parentElement)}:${Math.round(tile.getBoundingClientRect().top / 3)}`;
    const group = tile.parentElement;
    if (!tileRows.has(group)) tileRows.set(group, new Map());
    const rows = tileRows.get(group);
    if (!rows.has(key)) rows.set(key, []);
    rows.get(key).push(tile);
  }
  for (const row of [...tileRows.values()].flatMap(rows => [...rows.values()])) {
    const sizes = row.map(valueSize).filter(v => v !== null);
    if (sizes.length > 1 && Math.max(...sizes) - Math.min(...sizes) > 0.5) add('kpi-font', row[0], `value font sizes ${sizes.map(round).join(', ')} px in one row`);
  }
  return defects;
}
module.exports = {blockRules};
