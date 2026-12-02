// Service worker: installable app + offline home screen.
//  - app shell (HTML, JS, CSS, icons): network first, cache as fallback
//  - /api/launcher: network first, last good answer as fallback (marked x-from-cache: 1)
//  - service icons: cache first (they rarely change)
//  - everything else under /api/: network only (live data, actions)
const VERSION = 'homelab-v2';
const SHELL = ['/', '/manifest.webmanifest', '/icon-192.png', '/icon-512.png', '/favicon-64.png'];

self.addEventListener('install', (e) => {
	e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL).catch(() => {})).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
	e.waitUntil(
		caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k)))).then(() => self.clients.claim())
	);
});

async function networkFirst(req, mark) {
	const cache = await caches.open(VERSION);
	try {
		const res = await fetch(req);
		if (res.ok && res.type === 'basic') cache.put(req, res.clone());
		return res;
	} catch {
		const hit = (await cache.match(req)) || (req.mode === 'navigate' ? await cache.match('/') : undefined);
		if (!hit) throw new Error('offline');
		if (!mark) return hit;
		const h = new Headers(hit.headers);
		h.set('x-from-cache', '1');
		return new Response(await hit.blob(), { status: 200, headers: h });
	}
}

async function cacheFirst(req) {
	const cache = await caches.open(VERSION);
	const hit = await cache.match(req);
	if (hit) return hit;
	const res = await fetch(req);
	if (res.ok) cache.put(req, res.clone());
	return res;
}

self.addEventListener('fetch', (e) => {
	const url = new URL(e.request.url);
	if (e.request.method !== 'GET' || url.origin !== location.origin) return;
	if (url.pathname.startsWith('/outpost.goauthentik.io/')) return;
	if (url.pathname.startsWith('/api/launcher/icon/')) return e.respondWith(cacheFirst(e.request));
	if (url.pathname === '/api/launcher') return e.respondWith(networkFirst(e.request, true));
	if (url.pathname.startsWith('/api/')) return;
	e.respondWith(networkFirst(e.request, false));
});
