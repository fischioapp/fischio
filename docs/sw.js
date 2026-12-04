// Service worker: l'app si apre anche senza rete, mostrando gli ultimi dati scaricati.
const VERSIONE = "fischio-v38";
const GUSCIO = ["./", "index.html", "manifest.webmanifest", "icone/icona-192.png", "icone/icona-512.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(VERSIONE).then(c => c.addAll(GUSCIO)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys()
    .then(k => Promise.all(k.filter(x => x !== VERSIONE).map(x => caches.delete(x))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET") return;
  if (url.origin !== location.origin) return;   // richieste a siti esterni (risultati in diretta): mai dalla copia salvata
  // dati e pagina: prima la rete (dati freschi), se manca la rete la copia salvata
  if (url.pathname.endsWith(".json") || e.request.mode === "navigate") {
    e.respondWith(fetch(e.request).then(r => {
      const copia = r.clone();
      caches.open(VERSIONE).then(c => c.put(e.request, copia));
      return r;
    }).catch(() => caches.match(e.request, {ignoreSearch: true})));
    return;
  }
  // resto (icone, font): prima la copia salvata
  e.respondWith(caches.match(e.request).then(c => c || fetch(e.request).then(r => {
    if (r.ok || r.type === "opaque") {
      const copia = r.clone();
      caches.open(VERSIONE).then(x => x.put(e.request, copia));
    }
    return r;
  })));
});
