// Console service worker. Shell strategy is NETWORK-FIRST with cache
// fallback: the app is useless without its server, so when the server is
// reachable we always want the latest shell (no two-launch update dance after an
// upgrade), and when it isn't, the API is unreachable too — the cached shell is
// just a nicer error state than a browser error page. API calls are never
// intercepted (live tmux state must never be cached).
// All shell URLs are relative to the SW's own location, so the app works under
// whatever path a reverse proxy mounts it at without caring where it's rooted.
// Upgrades need no VERSION bump to become visible; bump only to purge renamed or
// removed files from the cache.
const VERSION = "console-v4";
const SHELL = [
  "./", "index.html", "markdown.js", "sheet.js", "app.js", "media.js", "work.js", "notify.js", "style.css",
  "manifest.webmanifest", "bud-192.png", "bud-512.png", "bud-maskable-512.png",
  "apple-touch-icon-180.png", "favicon.svg", "favicon-32.png", "favicon-16.png",
  // The app host's shell. Listed so a phone that cannot reach the box shows its shell and
  // its own error, not the browser's; each must be in the server's STATIC. An app's own
  // files are under api/ and never cached: offline, app.html shows its shell and the frame
  // the browser's error.
  "app.html", "apppage.js", "apppage.css", "bridge.js",
  // The faces are part of the shell, not an enhancement: `install` fails as a whole
  // if any entry 404s, so a font listed here must be one the server's STATIC
  // allowlist actually serves. 42 KB across the four.
  "plex-mono-400.woff2", "plex-mono-600.woff2",
  "plex-sans-400.woff2", "plex-sans-600.woff2",
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET") return;              // sends/keys: never intercept
  if (url.pathname.includes("/api/")) return;          // live state: always network
  // Frame art is multi-MB, desktop-only, and already carries max-age. Caching it
  // here would pin megabytes per frame in the phone's storage — the one device that
  // can never display them — and nothing but a VERSION bump would ever evict it.
  if (url.pathname.includes("/frame/")) return;
  e.respondWith(
    fetch(e.request).then((res) => {
      if (res.ok && url.origin === location.origin) {
        const copy = res.clone();
        caches.open(VERSION).then((c) => c.put(e.request, copy));
      }
      return res;
    }).catch(() =>
      caches.match(e.request).then((hit) => hit || caches.match("./"))
    )
  );
});

// ---- Notifications ----
// A push is one JSON message from the console (`notify.py`): title, body, tag, and `url`,
// the console page a tap opens. Every push must show something: a browser that sees a
// silent one shows its own notice, or takes the permission away.
self.addEventListener("push", (e) => {
  let m = {};
  try { m = (e.data && e.data.json()) || {}; } catch (_) { /* shown below, without words of its own */ }
  e.waitUntil(self.registration.showNotification(m.title || "Console", {
    body: m.body || "", tag: m.tag || "", icon: "bud-192.png", data: { url: m.url || "./" },
  }));
});

// Where a tap goes: a page under this console, whatever the message named.
function tapTarget(url, scope) {
  try {
    const to = new URL(url, scope);
    if (to.href.startsWith(scope)) return to.href;
  } catch (_) { /* not an address */ }
  return scope;
}

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const to = tapTarget((e.notification.data || {}).url || "./", self.registration.scope);
  e.waitUntil((async () => {
    // A window already on that page is brought forward and moved, which for a change of
    // hash alone reloads nothing, so a message half typed there survives.
    const page = (u) => { const at = new URL(u); return at.origin + at.pathname; };
    const open = await self.clients.matchAll({ type: "window" });
    const here = open.find((c) => page(c.url) === page(to));
    if (here) {
      try {
        await here.focus();
        if (here.url !== to) await here.navigate(to);
        return;
      } catch (_) { /* a window that cannot be moved: open another */ }
    }
    await self.clients.openWindow(to);
  })());
});
