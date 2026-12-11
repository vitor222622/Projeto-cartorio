// Permite instalar o site no celular ("Adicionar à tela inicial"). Rede primeiro: sempre busca a versão mais nova; o cache só ajuda se a internet cair.
const V = 'escrituras-v2-11';
const BASE = ['./', 'index.html', 'app.js', 'style.css', 'itbi.js', 'itbi.css', 'animacoes.js', 'inicio.js', 'inicio.css', 'selo.png', 'selo-branco.png', 'logo.png', 'manifest.webmanifest', 'icon-192.png', 'manual.html'];
self.addEventListener('install', e => { e.waitUntil(caches.open(V).then(c => c.addAll(BASE)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', e => {
  const r = e.request;
  if (r.method !== 'GET' || new URL(r.url).origin !== location.origin) return;      // os dados (Apps Script e serviço ITBI) nunca passam pelo cache
  e.respondWith(fetch(r).then(res => { const cp = res.clone(); caches.open(V).then(c => c.put(r, cp)); return res; }).catch(() => caches.match(r)));
});
