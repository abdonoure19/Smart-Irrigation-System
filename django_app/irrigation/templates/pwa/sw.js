/* Smart Irrigation System - service worker ({{ version }}).
 *
 * Stratégie :
 *  - API /api/ et administration : réseau uniquement (données temps réel,
 *    jamais de commande de pompe servie depuis un cache) ;
 *  - pages HTML : réseau d'abord, page « hors ligne » en secours ;
 *  - fichiers statiques du site : réseau d'abord, cache en secours ;
 *  - CDN versionnés (Bootstrap, Chart.js, polices) : cache d'abord, mis à
 *    jour en arrière-plan.
 */
const CACHE = "{{ version }}";
const PRECACHE = {{ precache|safe }};
const OFFLINE_URL = "/offline/";
const CDN_HOSTS = ["cdn.jsdelivr.net", "fonts.googleapis.com", "fonts.gstatic.com"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

function networkFirst(request) {
  return fetch(request)
    .then((resp) => {
      if (resp.ok) { const copy = resp.clone(); caches.open(CACHE).then((c) => c.put(request, copy)); }
      return resp;
    })
    .catch(() => caches.match(request));
}

function staleWhileRevalidate(request) {
  return caches.open(CACHE).then((cache) =>
    cache.match(request).then((cached) => {
      const network = fetch(request)
        .then((resp) => { if (resp && (resp.ok || resp.type === "opaque")) cache.put(request, resp.clone()); return resp; })
        .catch(() => cached);
      return cached || network;
    })
  );
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;                         // POST/PUT : toujours le réseau
  const url = new URL(req.url);

  if (url.origin === self.location.origin) {
    if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/admin/")) return;
    if (req.mode === "navigate") {
      event.respondWith(fetch(req).catch(() => caches.match(OFFLINE_URL)));
      return;
    }
    if (url.pathname.startsWith("/static/")) event.respondWith(networkFirst(req));
    return;
  }
  if (CDN_HOSTS.includes(url.hostname)) event.respondWith(staleWhileRevalidate(req));
});
