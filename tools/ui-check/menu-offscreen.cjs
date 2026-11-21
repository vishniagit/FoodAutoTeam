// H18 menu-offscreen: opens every visible popover trigger of the main content — a
// `details > summary` whose panel (`details > div`) is positioned (absolute/fixed), and
// every `[aria-haspopup]` control — and flags an opened panel that leaves the viewport.
// Page-level (it clicks), like hoverDefects. Returns sweep defects {type, text, rect, path, detail}.
async function menuOffscreen(page, {limit = 40} = {}) {
  const triggers = await page.evaluate(limit => {
    const root = document.querySelector('main') || document.body;
    const shown = el => !el.closest('[hidden],[inert],[aria-hidden="true"]') && el.checkVisibility({visibilityProperty: true, opacityProperty: true}) && el.getBoundingClientRect().width > 1;
    const found = [];
    root.querySelectorAll('details > summary').forEach(summary => {
      const details = summary.parentElement, panel = details.querySelector(':scope > div');
      if (!panel || !shown(summary) || details.open) return;
      // Only popovers: an in-flow disclosure is part of the page, not a menu.
      details.open = true;
      const position = getComputedStyle(panel).position;
      details.open = false;
      if (!['absolute', 'fixed'].includes(position)) return;
      found.push(summary);
    });
    root.querySelectorAll('[aria-haspopup]:not([aria-haspopup="false"])').forEach(el => {
      if (shown(el) && !el.disabled && el.getAttribute('aria-expanded') !== 'true' && !el.closest('[role="dialog"]')) found.push(el);
    });
    const rowGroups = new Map();
    const distinct = found.filter(el => {
      const row = el.closest('tr,[role="row"],.data-card,.p31-task');
      if (!row) return true;
      const table = row.closest('table,[role="grid"],.data-cards,.p31-board,.p31-list') || row.parentElement;
      const key = [el.localName, el.className, el.getAttribute('aria-haspopup'), el.closest('td')?.cellIndex].join('|');
      if (!rowGroups.has(table)) rowGroups.set(table, new Set());
      const keys = rowGroups.get(table);
      if (keys.has(key)) return false;
      keys.add(key);
      return true;
    });
    return distinct.slice(0, limit).map((el, index) => { el.dataset.menuProbe = String(index); return index; });
  }, limit);
  const reducedMotion = await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches);
  const settle = () => reducedMotion
    ? page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    : page.waitForTimeout(250);
  const defects = [];
  for (const index of triggers) {
    const trigger = page.locator(`[data-menu-probe="${index}"]`);
    if (!await trigger.count()) continue;
    const before = await page.evaluate(() => new Set([...document.querySelectorAll('[data-radix-popper-content-wrapper],[role="menu"],[role="listbox"],[role="dialog"]')]).size);
    const clicked = await trigger.click({timeout: 800}).then(() => true, () => false);
    if (!clicked) continue;
    await settle();
    const result = await page.evaluate(({index, before}) => {
      const trigger = document.querySelector(`[data-menu-probe="${index}"]`);
      if (!trigger) return null;
      const visible = el => el && el.checkVisibility({visibilityProperty: true}) && el.getBoundingClientRect().width > 1;
      let panel = null;
      if (trigger.tagName === 'SUMMARY') panel = trigger.parentElement.open ? trigger.parentElement.querySelector(':scope > div') : null;
      else {
        const id = trigger.getAttribute('aria-controls');
        panel = id && document.getElementById(id);
        if (!visible(panel)) {
          const opened = [...document.querySelectorAll('[data-radix-popper-content-wrapper],[role="menu"],[role="listbox"]')].filter(visible);
          panel = opened.length && opened.length >= before ? opened.at(-1) : null;
        }
      }
      if (!visible(panel)) return {label: (trigger.getAttribute('aria-label') || trigger.textContent || '').trim().slice(0, 60), opened: false};
      const r = panel.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = innerHeight;
      const fixed = getComputedStyle(panel).position === 'fixed' || !!panel.closest('[data-radix-popper-content-wrapper]');
      const out = [];
      if (r.left < -0.5) out.push(`left ${Math.round(r.left)}`);
      if (r.right > vw + 0.5) out.push(`right ${Math.round(r.right)} > ${vw}`);
      // A positioned dropdown may extend below the fold (the page scrolls); a fixed panel may not.
      if (fixed && r.top < -0.5) out.push(`top ${Math.round(r.top)}`);
      if (fixed && r.bottom > vh + 0.5) out.push(`bottom ${Math.round(r.bottom)} > ${vh}`);
      return {label: (trigger.getAttribute('aria-label') || trigger.textContent || '').trim().slice(0, 60), opened: true, out,
        rect: {x: Math.round(r.x + scrollX), y: Math.round(r.y + scrollY), w: Math.round(r.width), h: Math.round(r.height)},
        path: [trigger.tagName.toLowerCase(), ...trigger.parentElement.classList].join('.')};
    }, {index, before});
    if (result?.opened && result.out.length)
      defects.push({type: 'menu-offscreen', text: result.label, rect: result.rect, path: result.path, detail: `panel outside the viewport: ${result.out.join(', ')}`});
    const restoredDetails = await trigger.evaluate(el => {
      if (el.tagName !== 'SUMMARY') return false;
      el.parentElement.open = false;
      return true;
    }, undefined, {timeout:300}).catch(() => false);
    if (!restoredDetails) await page.keyboard.press('Escape').catch(() => {});
    if (!reducedMotion) await page.waitForTimeout(80);
  }
  await page.evaluate(() => document.querySelectorAll('[data-menu-probe]').forEach(el => el.removeAttribute('data-menu-probe'))).catch(() => {});
  return defects;
}
module.exports = {menuOffscreen};
