// Browser geometry shared by the sweep and the minimal HTML regression tests.
// Keep this function self-contained: Playwright serializes it into the page.
function interactionGeometry({mode = 'content', index = 0, selector = ''} = {}) {
  const visible = el => {
    if (el.closest('[hidden],[inert],.sr-only,[aria-hidden="true"]')) return false;
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    return r.width > 1 && r.height > 1 && cs.visibility !== 'hidden' && Number(cs.opacity) !== 0
      && (!el.checkVisibility || el.checkVisibility({opacityProperty: true, visibilityProperty: true}));
  };
  const path = el => {
    const parts = [];
    for (let e = el; e && parts.length < 5; e = e.parentElement) {
      parts.unshift(e.localName + (e.id ? `#${e.id}` : [...e.classList].slice(0, 2).map(c => `.${c}`).join('')));
      if (e.id) break;
    }
    return parts.join('>');
  };
  const rect = el => {
    const r = el.getBoundingClientRect();
    return {x: r.x + scrollX, y: r.y + scrollY, w: r.width, h: r.height};
  };
  const text = el => (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 100);
  const issue = (el, type, detail) => ({type, detail, text: text(el), rect: rect(el), path: path(el)});
  const clipped = (el, paint = false, viewport = true) => {
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    let left = r.left, right = r.right, top = r.top, bottom = r.bottom;
    if (paint) {
      const outline = cs.outlineStyle === 'none' ? 0 : Math.max(0, parseFloat(cs.outlineWidth) + parseFloat(cs.outlineOffset));
      left -= outline; right += outline; top -= outline; bottom += outline;
      // CSS shadows are comma-separated, but rgb()/color() may contain commas too.
      for (const shadow of cs.boxShadow.split(/,(?![^()]*\))/)) {
        if (/inset|^none$/.test(shadow)) continue;
        const px = [...shadow.matchAll(/(-?[\d.]+)px/g)].map(m => Number(m[1]));
        if (px.length < 2) continue;
        const [x, y, blur = 0, spread = 0] = px, reach = Math.max(0, blur / 2 + spread);
        left = Math.min(left, r.left + x - reach); right = Math.max(right, r.right + x + reach);
        top = Math.min(top, r.top + y - reach); bottom = Math.max(bottom, r.bottom + y + reach);
      }
    }
    // The page can scroll past a container larger than the viewport; its own
    // outline is not clipped by that viewport. Smaller controls must fit.
    let clip = {left: !viewport || r.width > innerWidth ? -1e9 : 0, top: !viewport || r.height > innerHeight ? -1e9 : 0,
      right: !viewport || r.width > innerWidth ? 1e9 : innerWidth, bottom: !viewport || r.height > innerHeight ? 1e9 : innerHeight};
    for (let e = el.parentElement; e; e = e.parentElement) {
      if (!viewport && (e === document.body || e === document.documentElement)) continue;
      const s = getComputedStyle(e), b = e.getBoundingClientRect();
      // An inline ancestor (notably a context-menu trigger around a table row)
      // has no clipping box. Each overflow axis is independent.
      if (s.display === 'contents' || s.display === 'inline') continue;
      const x = b.left + e.clientLeft, y = b.top + e.clientTop;
      if (s.overflowX !== 'visible') {clip.left = Math.max(clip.left, x); clip.right = Math.min(clip.right, x + e.clientWidth);}
      if (s.overflowY !== 'visible') {clip.top = Math.max(clip.top, y); clip.bottom = Math.min(clip.bottom, y + e.clientHeight);}
    }
    const cut = {left: clip.left - left, top: clip.top - top, right: right - clip.right, bottom: bottom - clip.bottom};
    return {cut: Object.fromEntries(Object.entries(cut).filter(([, n]) => n > 1.5)), clip,
      // Partially offscreen contents of a deliberate scroller are not a hover bug.
      bodyClipped: r.left < clip.left - 1.5 || r.top < clip.top - 1.5 || r.right > clip.right + 1.5 || r.bottom > clip.bottom + 1.5};
  };
  if (mode !== 'content') {
    const el = mode === 'focus' ? document.activeElement : document.querySelectorAll(selector)[index];
    if (!el || el === document.body) return null;
    const cs = getComputedStyle(el), geometry = clipped(el, true);
    return {visible: visible(el), rect: rect(el), geometry, key: [...document.querySelectorAll('*')].indexOf(el),
      focused: el.matches(':focus-visible'), ring: cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0 || cs.boxShadow !== 'none',
      siblings: [el.previousElementSibling, el.nextElementSibling].filter(e => e && visible(e)).map(e => ({path: path(e), text:text(e), rect: rect(e)})),
      defect: issue(el, mode === 'focus' ? 'focus-clipped' : 'hover-clipped', '')};
  }
  const out = [];
  const controls = document.querySelectorAll('[role="checkbox"],input[type="checkbox"],[role="radio"],input[type="radio"]');
  for (const el of controls) {
    if (!visible(el)) continue;
    const r = el.getBoundingClientRect();
    for (let e = el.parentElement; e && e !== document.body; e = e.parentElement) {
      const cs = getComputedStyle(e), b = e.getBoundingClientRect();
      if (cs.display === 'contents' || cs.display === 'inline' || b.width <= 0) continue;
      const bordered = ['Top','Bottom','Left','Right'].some(side => parseFloat(cs[`border${side}Width`]) > 0 && cs[`border${side}Style`] !== 'none');
      const background = !['transparent','rgba(0, 0, 0, 0)'].includes(cs.backgroundColor);
      if (!bordered && !background) continue;
      const gaps = [r.left - b.left, b.right - r.right, r.top - b.top, b.bottom - r.bottom];
      // Inspect the full document, including controls below the page fold.
      // Only rows actually clipped by a nested scrollport are excluded.
      if (!clipped(el, false, false).bodyClipped && Math.min(...gaps) < 7.5)
        out.push(issue(el, 'checkbox-edge', `nearest painted container ${path(e)}; gaps ${gaps.map(n => n.toFixed(1)).join('/')}px`));
      break;
    }
  }
  for (const el of document.querySelectorAll('body *')) {
    if (!visible(el) || el.closest('svg,canvas,input,textarea,select,option,[contenteditable],[role="tooltip"],[data-sonner-toast]')) continue;
    const own = [...el.childNodes].filter(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim());
    if (!own.length) continue;
    const cs = getComputedStyle(el), lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.2;
    const clamp = Number(cs.webkitLineClamp) || 0;
    const truncates = cs.textOverflow === 'ellipsis' || clamp > 0;
    const cut = el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 2;
    if (truncates && cut && el.clientWidth > 0) {
      const full = el.getAttribute('title') || el.closest('[title]')?.getAttribute('title');
      // An aria-label names a control; it does not expose clipped text to a mouse user.
      if (!full?.trim()) out.push(issue(el, 'ellipsis-room', 'truncated text without title/tooltip'));
      const p = el.parentElement, ps = p && getComputedStyle(p);
      // H17: free room ends at the next visible sibling below (a KPI label is followed by its value).
      let next = el.nextElementSibling;
      while (next && (!visible(next) || ['absolute','fixed'].includes(getComputedStyle(next).position) || next.getBoundingClientRect().top < el.getBoundingClientRect().bottom - 1)) next = next.nextElementSibling;
      const limit = next ? next.getBoundingClientRect().top : p && p.getBoundingClientRect().bottom - parseFloat(ps.paddingBottom);
      const room = p && limit - el.getBoundingClientRect().bottom;
      if (room >= lh - 1 && (cs.whiteSpace === 'nowrap' || clamp === 1))
        out.push(issue(el, 'ellipsis-room', `${Math.round(room)}px free for a second line`));
    }
    // Range rectangles include inline descendants; collect only this element's
    // own text runs and merge their baselines to avoid counting styled spans twice.
    const lines = new Set();
    for (const node of own) {
      const range = document.createRange(); range.selectNodeContents(node);
      for (const r of range.getClientRects()) if (r.width > 1 && r.height > 1) lines.add(Math.round(r.top / 2));
    }
    if (lines.size > 1 && lh / parseFloat(cs.fontSize) < 1.3 - 0.01)
      out.push(issue(el, 'dense-text', `line-height ${cs.lineHeight} / font-size ${cs.fontSize}`));
  }
  return out;
}

const hoverSelector = '.card,a[data-clickable],button[data-clickable],[role="button"],[data-clickable],[data-interaction-row],tr.clickable,.task-line,.kanban-item';

async function hoverDefects(page, {limit = 24, onDefect} = {}) {
  const found = [];
  const reduced = await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches);
  const count = await page.locator(hoverSelector).evaluateAll((els, limit) => {
    const candidates = els.filter(e => !e.closest('[hidden],[inert],[aria-hidden="true"]') && e.checkVisibility({opacityProperty:true, visibilityProperty:true}) && e.getBoundingClientRect().width > 1).slice(0, limit);
    candidates.forEach((el, index) => el.setAttribute('data-sweep-hover', String(index)));
    return candidates.length;
  }, limit);
  try { for (let index = 0; index < count; index++) {
    const args = {mode: 'hover', selector: `[data-sweep-hover="${index}"]`, index:0};
    await page.evaluate(({selector}) => document.querySelector(selector)?.scrollIntoView({block:'center', inline:'nearest', behavior:'instant'}), args);
    await page.mouse.move(0, 0);
    // Scrolling a virtual list can recycle rows and change spacer heights on
    // the next frame. Finish that layout before comparing hover geometry.
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    // Entering cards can still be translating after those frames. Measure
    // their resting geometry, then test the actual hover transition below.
    // Infinite loading animations must never delay an inspection.
    await page.evaluate(async () => {
      const entering = document.getAnimations().filter(animation =>
        animation.playState === 'running' && animation.effect?.getComputedTiming().endTime <= 500);
      await Promise.all(entering.map(animation => animation.finished.catch(() => {})));
    });
    const before = await page.evaluate(interactionGeometry, args);
    if (!before?.visible) continue;
    const point = before.rect;
    const scroll = await page.evaluate(() => ({x: scrollX, y: scrollY}));
    await page.mouse.move(Math.max(1, Math.min(point.x - scroll.x + point.w / 2, (await page.viewportSize()).width - 1)), Math.max(1, Math.min(point.y - scroll.y + Math.min(point.h / 2, 30), (await page.viewportSize()).height - 1)));
    await page.waitForTimeout(reduced ? 32 : 150);
    const after = await page.evaluate(interactionGeometry, args);
    if (!after) {
      const defect = {...before.defect, detail:'element disappeared on hover'};
      if (onDefect) defect.crop = await onDefect(defect);
      found.push(defect); continue;
    }
    const moved = Math.abs(before.rect.x - after.rect.x) > 0.5 || Math.abs(before.rect.y - after.rect.y) > 0.5;
    const neighbor = before.siblings.some((s, i) => {
      const n = after.siblings[i];
      return n?.path === s.path && n.text === s.text && (Math.abs(n.rect.x - s.rect.x) > 0.5 || Math.abs(n.rect.y - s.rect.y) > 0.5);
    });
    // A wide row intentionally extends beyond a horizontal scrollport. Ignore
    // that existing clipping unless hovering moved it or introduced new clipping.
    const newCut = Object.entries(after.geometry.cut).some(([side,n]) => n > (before.geometry.cut[side] || 0) + 0.5);
    if (!after.visible || moved || neighbor || newCut || (!before.geometry.bodyClipped && Object.keys(after.geometry.cut).length)) {
      const defect = {...after.defect, detail: JSON.stringify({moved, neighbor, disappeared: !after.visible, cut: after.geometry.cut})};
      if (onDefect) defect.crop = await onDefect(defect);
      found.push(defect);
    }
  }
  } finally { await page.locator('[data-sweep-hover]').evaluateAll(els => els.forEach(el => el.removeAttribute('data-sweep-hover'))); }
  await page.mouse.move(0, 0);
  return found;
}

async function focusDefects(page, {limit = 40, onDefect} = {}) {
  const found = [], visited = new Set();
  const original = await page.evaluate(() => {
    const el = document.activeElement;
    if (el && el !== document.body) el.setAttribute('data-sweep-original-focus', '');
    const sentinel = document.createElement('button');
    sentinel.id = 'sweep-focus-start'; sentinel.style.cssText = 'position:fixed;width:1px;height:1px;opacity:0';
    document.body.prepend(sentinel); sentinel.focus({preventScroll:true});
    return {x: scrollX, y: scrollY};
  });
  try {
    for (let i = 0; i < limit; i++) {
      await page.keyboard.press('Tab');
      // Product focus handlers can reveal the full control on the next frame.
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const state = await page.evaluate(interactionGeometry, {mode:'focus'});
      if (!state || visited.has(state.key)) break;
      visited.add(state.key);
      if (state.visible && state.focused && state.ring && Object.keys(state.geometry.cut).length) {
        const defect = {...state.defect, detail: JSON.stringify(state.geometry.cut)};
        if (onDefect) defect.crop = await onDefect(defect);
        found.push(defect);
      }
    }
  } finally {
    await page.evaluate(({x,y}) => {
      document.getElementById('sweep-focus-start')?.remove();
      const el = document.querySelector('[data-sweep-original-focus]');
      el?.focus({preventScroll:true}); el?.removeAttribute('data-sweep-original-focus');
      scrollTo(x,y);
    }, original);
  }
  return found;
}

module.exports = {interactionGeometry, hoverDefects, focusDefects};
