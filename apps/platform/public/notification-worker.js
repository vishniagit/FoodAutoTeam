/* Imported by the generated PWA worker. */
self.addEventListener('push', (event) => {
  event.waitUntil((async () => {
    let title = 'Новые уведомления в SlimTeam';
    try {
      const cache = await caches.open('slimteam-push-device-v1');
      const device = await (await cache.match('/notification/device'))?.text();
      const query = new URLSearchParams({ state: 'unread', limit: '3', push: 'true' });
      if (device) query.set('device_id', device);
      const response = await fetch('/api/notifications/inbox?' + query, {
        credentials: 'same-origin', cache: 'no-store', redirect: 'error',
      });
      if (response.status === 401) title = 'Войдите в SlimTeam, чтобы видеть уведомления';
      if (response.ok) {
        const page = await response.json();
        const items = page.items.filter((item) => item.unread);
        if (items.length) {
          for (const item of items) {
            await self.registration.showNotification(item.title, {
              body: item.description || undefined,
              tag: item.id,
              icon: '/icon-192.png',
              data: { path: item.href },
            });
          }
          return;
        }
      }
    } catch {
      // The generic notification carries no inbox content.
    }
    await self.registration.showNotification(title, { tag: 'slimteam-push', icon: '/icon-192.png' });
  })());
});
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const value = event.notification.data?.path;
  const path = typeof value === 'string' ? '/notification/open?' + new URLSearchParams({ ref: value }) : '/home';
  const url = new URL(path, self.location.origin).href;
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async (windows) => {
    const window = windows.find((client) => new URL(client.url).origin === self.location.origin);
    if (window) { await window.navigate(url); return window.focus(); }
    return self.clients.openWindow(url);
  }));
});
