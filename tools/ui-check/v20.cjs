// Runs in Chromium via page.evaluate, both on the base screen and after a control opens.
function visualReadability({ overlayOnly = false, navigation = true } = {}) {
  const out = [];
  const overlaySelector = [
    '[role="menu"]', '[role="listbox"]', '[role="dialog"]', '[role="alertdialog"]',
    '[role="tooltip"]', '.chart-tooltip', '[data-sonner-toast]', '.shell-side-panel',
    'details[open] > :not(summary)', '[data-v20-open]',
  ].join(',');
  const active = overlayOnly ? document.querySelector('[data-v20-open]') : null;
  const overlays = (active ? [active] : [...document.querySelectorAll(overlaySelector)]).filter(visible);
  const roots = overlayOnly ? overlays : [document.body];
  const skip = 'svg,canvas,script,style,input,textarea,select,[contenteditable],.sr-only,[hidden],[inert]';
  const controls = 'button,a[href],input,textarea,select,[role="button"],[role="checkbox"],summary,[tabindex="0"]';
  const styles = new WeakMap();
  function styleOf(el) {
    if (!styles.has(el)) styles.set(el, getComputedStyle(el));
    return styles.get(el);
  }
  const rectOf = box => ({ x: Math.round(box.left + scrollX), y: Math.round(box.top + scrollY), w: Math.round(box.width), h: Math.round(box.height) });
  function visible(el) {
    return el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) &&
      el.getBoundingClientRect().width > 1 && el.getBoundingClientRect().height > 1;
  }
  function cssPath(el) {
    const parts = [];
    for (let node = el; node && node !== document.body && parts.length < 5; node = node.parentElement) {
      const classes = [...node.classList].slice(0, 2);
      parts.unshift(node.localName + (classes.length ? '.' + classes.join('.') : ''));
    }
    return parts.join('>');
  }
  function add(type, el, text, detail, box = el.getBoundingClientRect()) {
    out.push({ type, text: text.trim().slice(0, 100), detail, path: cssPath(el), rect: rectOf(box) });
  }
  const colors = new Map();
  let context;
  function color(value) {
    if (colors.has(value)) return colors.get(value);
    const match = value.match(/^rgba?\(([\d.]+), ([\d.]+), ([\d.]+)(?:, ([\d.]+))?\)$/);
    let rgba = match ? match.slice(1, 4).map(Number).concat(Number(match[4] ?? 1)) : null;
    if (!rgba && CSS.supports('color', value)) {
      context ??= document.createElement('canvas').getContext('2d', {willReadFrequently:true});
      if (context) {
        context.clearRect(0, 0, 1, 1);
        context.fillStyle = value;
        context.fillRect(0, 0, 1, 1);
        const [r, g, b, a] = context.getImageData(0, 0, 1, 1).data;
        rgba = [r, g, b, a / 255];
      }
    }
    colors.set(value, rgba);
    return rgba;
  }
  const composite = (fg, bg) => fg.slice(0, 3).map((value, i) => value * fg[3] + bg[i] * (1 - fg[3]));
  const luminance = rgb => rgb.slice(0, 3).reduce((sum, value, i) => {
    const s = value / 255;
    return sum + [0.2126, 0.7152, 0.0722][i] * (s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4);
  }, 0);
  function contrast(el, style) {
    const fg = color(style.color);
    if (!fg || fg[3] === 0) return null;
    let bg = [255, 255, 255];
    const layers = [];
    for (let node = el; node; node = node.parentElement) {
      const cs = styleOf(node);
      if (cs.opacity !== '1' || cs.mixBlendMode !== 'normal' || cs.filter !== 'none') return null;
      if (layers.at(-1)?.[3] === 1) continue;
      if (cs.backgroundImage !== 'none' || cs.backdropFilter !== 'none') return null;
      const layer = color(cs.backgroundColor);
      if (!layer) return null;
      layers.push(layer);
    }
    for (const layer of layers.reverse()) bg = composite(layer, bg);
    const a = luminance(composite(fg, bg)), b = luminance(bg);
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  }
  function lines(range, node, start, length) {
    range.setStart(node, start);
    range.setEnd(node, start + length);
    const boxes = [...range.getClientRects()].filter(box => box.width > 0 && box.height > 0);
    return boxes.filter((box, i) => boxes.findIndex(other => Math.abs(other.top - box.top) < 2) === i);
  }
  function paintedText(el, runs) {
    const clip = {left:0, top:0, right:innerWidth, bottom:innerHeight};
    for (let parent = el; parent !== document.body && parent; parent = parent.parentElement) {
      const style = styleOf(parent);
      if (style.display === 'inline' || (style.overflowX === 'visible' && style.overflowY === 'visible')) continue;
      const rect = parent.getBoundingClientRect();
      if (style.overflowX !== 'visible') {
        clip.left = Math.max(clip.left, rect.left + parent.clientLeft);
        clip.right = Math.min(clip.right, rect.left + parent.clientLeft + parent.clientWidth);
      }
      if (style.overflowY !== 'visible') {
        clip.top = Math.max(clip.top, rect.top + parent.clientTop);
        clip.bottom = Math.min(clip.bottom, rect.top + parent.clientTop + parent.clientHeight);
      }
    }
    return runs.map(rect => {
      const left = Math.max(clip.left, rect.left), right = Math.min(clip.right, rect.right);
      const top = Math.max(clip.top, rect.top), bottom = Math.min(clip.bottom, rect.bottom);
      return {left, top, right, bottom, width:right - left, height:bottom - top};
    }).filter(rect => rect.width > 1 && rect.height > 1);
  }
  const visited = new Set();
  const range = document.createRange();
  const overlayText = [];
  // Dates, intervals and locally formatted quantities. A bare run of digits is
  // also useful: codes and SKU must stay readable if a column becomes very narrow.
  const quantities = /(?<![\p{L}\d])(?:\d{1,2}[./]\d{1,2}[./]\d{2,4}|\d{4}-\d{2}-\d{2}|[+−-]?\d+(?:[ \u00a0\u202f]\d{3})*(?:[,.]\d+)?(?:[\t \u00a0\u202f]*(?:₽|%|шт\.?|млн(?:[ \u00a0\u202f]*₽)?|тыс\.?))?)(?![\p{L}\d])/gu;
  for (const root of roots) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let node; (node = walker.nextNode()); ) {
      if (visited.has(node)) continue;
      visited.add(node);
      const el = node.parentElement, text = node.data.trim();
      if (text.length < 2 || el.closest(skip) || !visible(el)) continue;
      const cs = styleOf(el);
      const size = parseFloat(cs.fontSize);
      if (size > 0 && size <= 14 && /[\p{L}\d]{2}/u.test(text) &&
          !el.closest(':disabled,[aria-disabled="true"],[aria-hidden="true"]:not([role="tooltip"])')) {
        const ratio = contrast(el, cs);
        if (ratio !== null && ratio < 4.5) add('small-text-contrast', el, text, `${ratio.toFixed(3)}:1, ${size}px (min 4.5:1)`);
      }
      if (/\d/.test(text) && cs.whiteSpace !== 'nowrap') {
        const wrapped = [...node.data.matchAll(quantities)].find(match => lines(range, node, match.index, match[0].length).length > 1);
        if (wrapped) add('value-wrap', el, wrapped[0], 'Number or date spans multiple lines', range.getBoundingClientRect());
      }
      // An unbroken run wrapping by itself means CSS inserted an emergency
      // break. Ordinary word boundaries and intentional hyphens are excluded.
      if (cs.overflowWrap !== 'normal' || ['break-all', 'break-word'].includes(cs.wordBreak) || cs.hyphens === 'auto') {
        const wrapped = [...node.data.matchAll(/\p{L}{5,}/gu)].find(match => lines(range, node, match.index, match[0].length).length > 1);
        if (wrapped) add('word-wrap', el, wrapped[0], 'Word split inside a run of letters', range.getBoundingClientRect());
      }
      const titleOnly = innerWidth <= 480 && el.closest('[title]') && !el.closest('a[href],button,[role="button"],[tabindex="0"]');
      if (overlayOnly || titleOnly) {
        for (let clip = el; clip && clip !== document.body; clip = clip.parentElement) {
          const style = styleOf(clip);
          const cutsX = ['hidden', 'clip'].includes(style.overflowX) && clip.scrollWidth > clip.clientWidth + 2;
          const cutsY = ['hidden', 'clip'].includes(style.overflowY) && clip.scrollHeight > clip.clientHeight + 2;
          if ((!cutsX && !cutsY) || !clip.clientWidth) continue;
          const reveal = clip.nextElementSibling;
          if (!cutsX && cutsY && Number(style.webkitLineClamp) > 0 && reveal?.matches('button,[role="button"]') &&
              !reveal.matches(':disabled,[aria-disabled="true"]') && visible(reveal)) {
            const label = (reveal.getAttribute('aria-label') || reveal.textContent).trim();
            if ((clip.id && reveal.getAttribute('aria-controls') === clip.id && reveal.getAttribute('aria-expanded') === 'false') ||
                /^(?:Показать текст полностью|Show full text)$/iu.test(label)) continue;
          }
          const box = clip.getBoundingClientRect();
          const runs = lines(range, node, 0, node.length);
          if (runs.some(run => (cutsX && (run.right > box.right + 2 || run.left < box.left - 2)) ||
              (cutsY && (run.bottom > box.bottom + 2 || run.top < box.top - 2)))) {
            if (overlayOnly) add('overlay-text-cut', el, text, 'Text exceeds a clipping ancestor');
            else add('touch-text-cut', el, text, 'Full text available only as a mouse title');
            break;
          }
        }
      }
      if (overlayOnly && el.closest(controls) && overlayText.length < 120) {
        const runs = paintedText(el, lines(range, node, 0, node.length));
        if (runs.length) overlayText.push({el, text, runs, control:el.closest(controls)});
      }
    }
  }
  for (const [i, a] of overlayText.entries()) {
    const hit = overlayText.slice(i + 1).find(b => a.control !== b.control && a.runs.some(first =>
      b.runs.some(second => {
        const width = Math.min(first.right, second.right) - Math.max(first.left, second.left);
        const height = Math.min(first.bottom, second.bottom) - Math.max(first.top, second.top);
        return width > 4 && height > 4 && width * height > 0.2 * Math.min(first.width * first.height, second.width * second.height);
      })));
    if (hit) add('overlay-text-overlap', a.el, a.text, `Overlaps ${hit.text.slice(0, 80)}`);
  }
  for (const el of overlays) {
    const box = el.getBoundingClientRect();
    const style = styleOf(el);
    const chart = el.matches('.chart-tooltip') && el.closest('.chart')?.getBoundingClientRect();
    if (chart && (chart.bottom <= 0 || chart.top >= innerHeight || chart.right <= 0 || chart.left >= innerWidth)) continue;
    if (box.left < -2 || box.right > innerWidth + 2 || box.top < -2 || box.bottom > innerHeight + 2) {
      // Inline disclosures are part of the scrollable page. A portal or
      // positioned menu/tooltip must fit without scrolling the page itself.
      const positioned = el.closest('[data-radix-popper-content-wrapper]') || ['absolute', 'fixed'].includes(style.position);
      const inline = el.matches('details[open] > :not(summary),[data-v20-open]') && !positioned;
      if (!inline || el.matches('.chart-tooltip')) add('menu-offscreen', el, el.getAttribute('aria-label') || el.innerText || '',
        `Bounds ${[box.left, box.top, box.right, box.bottom].map(Math.round).join(', ')} in ${innerWidth}×${innerHeight}`);
    }
    if (el.scrollHeight > el.clientHeight + 2 && ['hidden', 'clip'].includes(style.overflowY)) {
      const bottom = el.getBoundingClientRect().top + el.clientTop + el.clientHeight;
      const hidden = [...el.querySelectorAll(controls)].find(control => visible(control) && control.getBoundingClientRect().bottom > bottom + 2);
      if (hidden) add('overlay-scroll-cut', el, hidden.getAttribute('aria-label') || hidden.innerText || '', 'Control extends past a non-scrollable edge');
    }
    if (el.matches('[data-sonner-toast]') && box.top < innerHeight && box.bottom > 0) {
      const covered = [...document.querySelectorAll('main button,main a[href],main input')].find(control => {
        if (!visible(control) || control.closest(':disabled,[aria-disabled="true"]')) return false;
        const rect = control.getBoundingClientRect();
        const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
        if (x <= box.left || x >= box.right || y <= box.top || y >= box.bottom) return false;
        const stack = document.elementsFromPoint(x, y);
        return el.contains(stack[0]) && stack.some(hit => control.contains(hit));
      });
      if (covered) add('toast-cover', covered, covered.getAttribute('aria-label') || covered.innerText || '', 'Toast intercepts the centre of a control');
    }
  }
  if (!overlayOnly && innerWidth >= 1280) {
    const seen = new Set();
    for (const table of document.querySelectorAll('main table,main [role="grid"]')) {
      if (!visible(table)) continue;
      for (let port = table.parentElement; port && port !== document.body; port = port.parentElement) {
        if (!['auto', 'scroll'].includes(styleOf(port).overflowX)) continue;
        const extra = port.scrollWidth - port.clientWidth;
        if (port.clientWidth >= 900 && extra > 16 && !seen.has(port)) {
          seen.add(port);
          add('desktop-table-scroll', port, table.getAttribute('aria-label') || table.querySelector('caption')?.textContent || '',
            `Table requires ${extra}px of horizontal scrolling at ${port.clientWidth}px`);
        }
        break;
      }
    }
  }
  if (!overlayOnly && navigation) {
    const bar = [...document.querySelectorAll('.mobile-tabbar, [data-bottom-navigation], nav,footer,[role="navigation"]')]
      .find(el => {
        const box = el.getBoundingClientRect();
        return visible(el) && styleOf(el).position === 'fixed' &&
          box.bottom >= innerHeight - 2 && box.height < innerHeight / 3 && box.width >= innerWidth * 0.8;
      });
    if (bar) {
      const main = document.querySelector('main');
      const candidates = main ? [...main.querySelectorAll(controls)].filter(el => visible(el) && !el.closest('[inert],:disabled,[aria-disabled="true"]')) : [];
      const documentScroll = document.scrollingElement;
      function canRevealInPage(el) {
        const positions = [[documentScroll, documentScroll.scrollLeft, documentScroll.scrollTop, false]];
        for (let node = el.parentElement; node && node !== documentScroll; node = node.parentElement) {
          const overflow = styleOf(node).overflowY;
          if (node.scrollHeight > node.clientHeight + 2 && ['auto', 'scroll', 'hidden'].includes(overflow))
            positions.push([node, node.scrollLeft, node.scrollTop, overflow === 'hidden']);
        }
        try {
          el.scrollIntoView({block:'center', inline:'nearest', behavior:'instant'});
          if (positions.some(([node, , top, hidden]) => hidden && node.scrollTop !== top)) return false;
          const box = el.getBoundingClientRect();
          return el.contains(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2));
        } finally {
          for (const [node, left, top] of positions) node.scrollTo({left, top, behavior:'instant'});
        }
      }
      const scrollers = new Map();
      for (const el of candidates) {
        let scroller = el.parentElement;
        while (scroller && scroller !== documentScroll &&
            !(['auto', 'scroll'].includes(styleOf(scroller).overflowY) && scroller.scrollHeight > scroller.clientHeight + 2)) {
          scroller = scroller.parentElement;
        }
        scroller ??= documentScroll;
        if (!scrollers.has(scroller)) scrollers.set(scroller, []);
        scrollers.get(scroller).push(el);
      }
      for (const [scroller, items] of scrollers) {
        const saved = scroller.scrollTop;
        try {
          scroller.scrollTo({ top: scroller.scrollHeight, behavior: 'instant' });
          const barBox = bar.getBoundingClientRect();
          for (const el of items.slice(-12)) {
            const rect = el.getBoundingClientRect();
            const x = (Math.max(rect.left, barBox.left) + Math.min(rect.right, barBox.right)) / 2;
            const y = (Math.max(rect.top, barBox.top) + Math.min(rect.bottom, barBox.bottom)) / 2;
            if (x <= rect.left || x >= rect.right || y <= rect.top || y >= rect.bottom || y <= barBox.top || y >= barBox.bottom) continue;
            const stack = document.elementsFromPoint(x, y);
            if (!bar.contains(stack[0]) || !stack.some(hit => el.contains(hit)) || el.contains(document.elementFromPoint(x, (rect.top + rect.bottom) / 2))) continue;
            // The inner list can end under the bar while the outer page still scrolls.
            if (scroller !== documentScroll && canRevealInPage(el)) continue;
            add('bottom-nav-cover', el, el.getAttribute('aria-label') || el.innerText || '', 'Control centre remains covered at maximum scroll');
            out.at(-1).scrollEnd = scroller === documentScroll ? '' : cssPath(scroller);
          }
        } finally { scroller.scrollTo({ top: saved, behavior: 'instant' }); }
      }
    }
  }
  return out;
}

module.exports = { visualReadability };
