"use strict";
// Solo la carcasa; nunca /api/ (los datos no se guardan en el dispositivo).
var CACHE = "sala-carcasa-v1";
var CARCASA = ["/index.html", "/entrar.html", "/app.css", "/app.js", "/entrar.js",
  "/manifest.webmanifest", "/iconos/icono.svg", "/iconos/icono-192.png", "/iconos/icono-512.png"];

self.addEventListener("install", function (ev) {
  ev.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(CARCASA); })
    .then(function () { return self.skipWaiting(); }));
});
self.addEventListener("activate", function (ev) {
  ev.waitUntil(caches.keys().then(function (ks) {
    return Promise.all(ks.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});
self.addEventListener("fetch", function (ev) {
  var req = ev.request;
  var url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.indexOf("/api/") === 0) return; // red directa, sin caché
  if (CARCASA.indexOf(url.pathname) === -1) return;
  ev.respondWith(fetch(req).then(function (r) {
    if (r.ok) {
      var copia = r.clone();
      caches.open(CACHE).then(function (c) { c.put(req, copia); });
    }
    return r;
  }).catch(function () { return caches.match(req); }));
});
