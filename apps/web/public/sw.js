const CACHE_PREFIX = 'slimteam-shell-v';
const CACHE = CACHE_PREFIX + '1';
self.addEventListener('install', event => { event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(['/offline.html', '/icon-192.png']))); self.skipWaiting(); });
self.addEventListener('activate', event => { event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE && k.startsWith(CACHE_PREFIX) && /^\d+$/.test(k.slice(CACHE_PREFIX.length))).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
// Never cache authenticated pages or API responses.
self.addEventListener('fetch', event => { if (event.request.mode === 'navigate') event.respondWith(fetch(event.request).catch(() => caches.match('/offline.html'))); });

self.addEventListener('notificationclick', event => {
  event.notification.close();
  const data = event.notification.data || {};
  const url = new URL('/', self.location.origin);
  if ((data.kind === 'task' || data.kind === 'approval') && typeof data.id === 'string') {
    url.searchParams.set('workKind', data.kind);
    url.searchParams.set('workId', data.id);
  }
  event.waitUntil(self.clients.matchAll({type:'window',includeUncontrolled:true}).then(async clients => {
    const existing = clients.find(client => new URL(client.url).origin === self.location.origin);
    if (existing) { await existing.navigate(url.href); await existing.focus(); }
    else await self.clients.openWindow(url.href);
  }));
});
