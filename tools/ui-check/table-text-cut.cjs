// H18 readable tables. Runs in the browser and returns {type, text, rect, path, detail}
// like the other sweep detectors.
// - table-text-cut: a visible table cell (td, row header) or phone card value whose text
//   is clamped or ellipsized (scrollHeight > clientHeight + 1 or scrollWidth > clientWidth + 1
//   under a clipping overflow or line clamp) with no way to read it. A title tooltip counts
//   for ordinary columns, never for long-text columns (.col-longtext: comment, basis,
//   reason, decision, note, description, product name).
// - table-overflow: a table scrolls in a desktop content area wide enough to
//   fit normal columns. A docked inspector can leave much less room than the viewport.
function tableTextCut() {
  const root = document.querySelector('main') || document.body;
  const defects = [];
  const shown = el => {
    if (!el.isConnected || el.closest('[hidden],[inert],.sr-only,[aria-hidden="true"]')) return false;
    if (el.checkVisibility && !el.checkVisibility({visibilityProperty: true, opacityProperty: true})) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  };
  const box = el => { const r = el.getBoundingClientRect(); return {x: Math.round(r.x + scrollX), y: Math.round(r.y + scrollY), w: Math.round(r.width), h: Math.round(r.height)}; };
  const path = el => { const parts = []; for (let n = el; n && n !== root && parts.length < 4; n = n.parentElement) parts.unshift([n.tagName.toLowerCase(), ...[...n.classList].slice(0, 2)].join('.')); return parts.join(' > '); };
  const ownText = el => [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('').trim();
  const skip = el => el.closest('input,textarea,select,option,[contenteditable],svg,canvas,.sr-only,[aria-hidden="true"],[role="tooltip"]');
  // Long text is known by the H18 column class or, for tables without kinds, by its header.
  const LONG = /(?<!\p{L})(коммент|основани|причин|решени|описани|примечани|заметк|пояснени|назван|наименовани|товар|предложени|рекомендац)/iu;
  const header = cell => {
    if (cell.matches('.data-card dd')) return cell.previousElementSibling?.textContent || '';
    const table = cell.closest('table'), row = table?.querySelector('thead tr:last-child');
    return row && cell.cellIndex >= 0 ? row.cells[cell.cellIndex]?.textContent || '' : '';
  };
  const cells = [...root.querySelectorAll('td, tbody th, .data-card dd')].filter(shown);
  const seen = new Set();
  for (const cell of cells) {
    const long = !!cell.closest('.col-longtext') || (cell.matches('.data-card dd') && !!cell.parentElement?.matches('.col-longtext')) || LONG.test(header(cell));
    for (const el of [cell, ...cell.querySelectorAll('*')]) {
      if (seen.has(el) || skip(el) || !shown(el)) continue;
      const cs = getComputedStyle(el);
      const clamp = cs.webkitLineClamp && cs.webkitLineClamp !== 'none';
      const clipsY = el.scrollHeight > el.clientHeight + 1 && (clamp || cs.overflowY === 'hidden' || cs.overflowY === 'clip');
      const clipsX = el.scrollWidth > el.clientWidth + 1 && (cs.textOverflow === 'ellipsis' || cs.overflowX === 'hidden' || cs.overflowX === 'clip');
      if (!clipsX && !clipsY) continue;
      // Only text that is actually cut: the element (or a descendant) carries text.
      const text = (el.textContent || '').trim();
      if (text.length < 2 || el.clientWidth === 0) continue;
      // Scrollable boxes are a visible way to read the rest.
      if (['auto', 'scroll'].includes(cs.overflowX) || ['auto', 'scroll'].includes(cs.overflowY)) continue;
      const tip = el.closest('[title]');
      const titled = tip && cell.contains(tip) && tip.getAttribute('title').trim().length >= Math.min(text.length, 2);
      if (titled && !long) continue;
      seen.add(el);
      for (const inner of el.querySelectorAll('*')) seen.add(inner);
      defects.push({type: 'table-text-cut', text: text.slice(0, 80), rect: box(el), path: path(el),
        detail: `${clipsY ? `${el.scrollHeight}px of text in ${el.clientHeight}px` : `${el.scrollWidth}px of text in ${el.clientWidth}px`}${long ? ', long-text column (a tooltip does not count)' : ', no tooltip'}`});
    }
  }
  if (innerWidth >= 1280 && root.clientWidth >= 960) {
    for (const scroller of [...root.querySelectorAll('.table-scroll')].filter(shown)) {
      if (scroller.closest('[data-table-wide]')) continue;
      const table = scroller.querySelector('table');
      if (!table || !shown(table)) continue;
      if (scroller.scrollWidth > scroller.clientWidth + 1)
        defects.push({type: 'table-overflow', text: (scroller.closest('[data-table-id]')?.dataset.tableId || scroller.getAttribute('aria-label') || '').slice(0, 80),
          rect: box(scroller), path: path(scroller), detail: `table ${scroller.scrollWidth}px in ${scroller.clientWidth}px; not marked wide`});
    }
  }
  return defects;
}
module.exports = {tableTextCut};
