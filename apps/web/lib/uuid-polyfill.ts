// Browsers expose crypto.randomUUID only in secure contexts (HTTPS or
// localhost). The workspace is also opened over plain HTTP on the office
// network, so provide an RFC 4122 v4 implementation on getRandomValues,
// which is available everywhere.
if (typeof globalThis.crypto !== 'undefined' && typeof globalThis.crypto.randomUUID !== 'function') {
  const crypto = globalThis.crypto;
  Object.defineProperty(crypto, 'randomUUID', {configurable: true, writable: true, value: function randomUUID() {
    const b = crypto.getRandomValues(new Uint8Array(16));
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    const h = Array.from(b, x => x.toString(16).padStart(2, '0')).join('');
    return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
  }});
}
// navigator.clipboard is also secure-context only: copy through a hidden
// textarea instead.
if (typeof navigator !== 'undefined' && typeof document !== 'undefined' && !navigator.clipboard) {
  Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText(text: string) {
    const area = document.createElement('textarea');
    area.value = text; area.setAttribute('readonly', ''); area.style.position = 'fixed'; area.style.opacity = '0';
    document.body.appendChild(area); area.select();
    const copied = document.execCommand('copy');
    area.remove();
    return copied ? Promise.resolve() : Promise.reject(new Error('Не удалось скопировать текст'));
  }}});
}
export {};
