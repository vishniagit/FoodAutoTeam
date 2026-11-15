/* Imported by the generated PWA worker. Only local platform destinations are allowed. */
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const value = event.notification.data?.path;
  const path = typeof value === 'string' && /^\/(?:home|tasks|products|feedback|factory|tables|reports|team|new-products|settings|supply|finance|autopilot)(?:[/?][\w%:/?=&.-]*)?$/.test(value) ? value : '/home';
  const url = new URL(path, self.location.origin).href;
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async (windows) => {
    const window = windows.find((client) => new URL(client.url).origin === self.location.origin);
    if (window) { await window.navigate(url); return window.focus(); }
    return self.clients.openWindow(url);
  }));
});
