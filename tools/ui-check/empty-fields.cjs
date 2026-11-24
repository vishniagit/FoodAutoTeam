function emptyFields({ overlayOnly = false } = {}) {
  const scope = overlayOnly ? document.querySelector('[data-v20-open]') : document;
  if (!scope) return [];
  const textTypes = new Set(['text', 'search', 'email', 'url', 'tel', 'password']);
  const visible = node => {
    const box = node.getBoundingClientRect();
    return box.width > 2 && box.height > 2 &&
      node.checkVisibility({ opacityProperty: true, visibilityProperty: true }) &&
      !node.closest('[inert],[hidden]') &&
      !/^rect\(0px, 0px, 0px, 0px\)$/.test(getComputedStyle(node).clip);
  };
  const hasVisibleText = label => {
    if (!label || !visible(label)) return false;
    const walker = document.createTreeWalker(label, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (node.textContent.trim() && visible(node.parentElement)) return true;
    }
    return false;
  };
  return [...scope.querySelectorAll('input, textarea, [contenteditable="true"][role="textbox"]')].flatMap(field => {
    if (!visible(field) || (field instanceof HTMLInputElement && !textTypes.has(field.type))) return [];
    if (String(field.value ?? field.textContent).trim()) return [];
    const placeholder = getComputedStyle(field, '::placeholder');
    if (field.getAttribute('placeholder')?.trim() && Number(placeholder.opacity) > 0 &&
      !['transparent', 'rgba(0, 0, 0, 0)'].includes(placeholder.color)) return [];
    const associated = [...(field.labels ?? []), ...((field.getAttribute('aria-labelledby') ?? '')
      .split(/\s+/).filter(Boolean).map(id => document.getElementById(id)))];
    if (associated.some(hasVisibleText)) return [];
    const box = field.getBoundingClientRect();
    return [{
      type: 'empty-unlabeled-field',
      text: (field.getAttribute('aria-label') || associated.find(Boolean)?.textContent || '').trim().slice(0, 110),
      detail: 'Empty text field without a visible label or placeholder',
      path: field.localName + (field.classList.length ? '.' + [...field.classList].slice(0, 2).join('.') : ''),
      rect: { x: box.x + scrollX, y: box.y + scrollY, w: box.width, h: box.height },
    }];
  });
}

module.exports = { emptyFields };
