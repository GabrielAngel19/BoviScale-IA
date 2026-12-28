// El build fija la lista de recursos públicos y la versión a partir de su contenido.
const prefix = 'boviscale-campo-';
const cacheName = prefix + '__CAMPO_BUILD__';
const filenames = /* CAMPO_ASSETS */ [];
const base = self.registration.scope;
const index = new URL('index.html', base).href;
const assets = new Set(filenames.map((name) => new URL(name, base).href));

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(cacheName);
      // addAll confirma el lote completo. La versión activa sigue sirviendo hasta entonces.
      await cache.addAll(
        [...assets].map((url) => new Request(url, { cache: 'reload', credentials: 'omit' })),
      );
    })(),
  );
});
self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const names = await caches.keys();
      await Promise.all(
        names
          .filter((name) => name.startsWith(prefix) && name !== cacheName)
          .map((name) => caches.delete(name)),
      );
      await self.clients.claim();
    })(),
  );
});
self.addEventListener('message', (event) => {
  if (!['ready', 'repair'].includes(event.data) || !event.ports.length) return;
  event.waitUntil(
    (async () => {
      try {
        const cache = await caches.open(cacheName);
        const present = new Set((await cache.keys()).map((request) => request.url));
        const missing = [...assets].filter((url) => !present.has(url));
        if (event.data === 'repair' && missing.length) {
          await cache.addAll(
            missing.map((url) => new Request(url, { cache: 'reload', credentials: 'omit' })),
          );
        }
        event.ports[0].postMessage(!missing.length || event.data === 'repair');
      } catch {
        event.ports[0].postMessage(false);
      }
    })(),
  );
});
self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET' || request.headers.has('Authorization')) return;
  const url = request.url === base ? index : request.url;
  if (!assets.has(url)) return;
  event.respondWith(
    (async () => {
      const cache = await caches.open(cacheName);
      const hit = await cache.match(url);
      if (hit) return hit;
      const response = await fetch(url, { credentials: 'omit', redirect: 'error' });
      if (response.ok) await cache.put(url, response.clone());
      return response;
    })(),
  );
});
