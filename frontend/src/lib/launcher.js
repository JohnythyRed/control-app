// Launcher data: load from the server, merge with the user's layout, save (debounced).
// The layout lives on the server (same on phone and laptop); the service worker keeps a copy
// of the last response so the home screen opens offline too.

export async function loadLauncher() {
	const res = await fetch('/api/launcher', { credentials: 'same-origin', redirect: 'manual' });
	if (res.type === 'opaqueredirect' || res.status === 401) {
		location.reload();
		throw new Error('Přihlášení vypršelo');
	}
	if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `Chyba ${res.status}`);
	const data = await res.json();
	data.offline = res.headers.get('x-from-cache') === '1';
	data.layout = normalize(data.layout, data.tiles);
	return data;
}

/** Make the stored layout consistent with the tiles the user can see right now. */
export function normalize(layout, tiles) {
	const l = structuredClone(layout);
	l.categories ??= [];
	l.order ??= {};
	l.favorites ??= [];
	l.lists ??= [];
	l.tiles ??= {};
	l.custom ??= [];
	const ids = new Set([...tiles.map((t) => t.id), ...l.custom.map((c) => c.id)]);
	const placed = new Set();
	for (const c of l.categories) {
		l.order[c.id] = (l.order[c.id] ?? []).filter((id) => ids.has(id) && !placed.has(id));
		l.order[c.id].forEach((id) => placed.add(id));
	}
	// Tiles not placed anywhere yet (new service, custom link) go to the end of their category.
	for (const t of [...tiles, ...l.custom.map((c) => ({ ...c, category: c.category ?? 'home' }))]) {
		if (placed.has(t.id)) continue;
		let cat = l.categories.find((c) => c.id === (l.tiles[t.id]?.category ?? t.category));
		if (!cat) {
			cat = { id: t.category ?? 'other', name: CATEGORY_NAMES[t.category] ?? 'Ostatní', collapsed: false };
			if (!l.categories.find((c) => c.id === cat.id)) l.categories.push(cat);
			l.order[cat.id] ??= [];
		}
		l.order[cat.id].push(t.id);
		placed.add(t.id);
	}
	l.favorites = l.favorites.filter((id) => ids.has(id));
	for (const list of l.lists) list.tiles = (list.tiles ?? []).filter((id) => ids.has(id));
	return l;
}

const CATEGORY_NAMES = { media: 'Média', home: 'Domácnost', ai: 'AI', monitoring: 'Monitoring', dev: 'Vývoj', admin: 'Správa' };

let timer;
let pending = null;
export function saveLayout(layout, onState) {
	pending = structuredClone(layout);
	clearTimeout(timer);
	onState?.('saving');
	timer = setTimeout(async function flush() {
		const body = JSON.stringify({ layout: pending });
		try {
			const res = await fetch('/api/launcher/layout', {
				method: 'PUT',
				credentials: 'same-origin',
				headers: { 'Content-Type': 'application/json' },
				body
			});
			if (!res.ok) throw new Error(String(res.status));
			onState?.('saved');
		} catch {
			onState?.('error');
			timer = setTimeout(flush, 5000); // offline or server down: keep trying
		}
	}, 600);
}

export async function post(path, body) {
	const res = await fetch(path, {
		method: 'POST',
		credentials: 'same-origin',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(body)
	});
	if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `Chyba ${res.status}`);
	return res.json();
}

export async function searchIcons(q) {
	const res = await fetch(`/api/launcher/icons?q=${encodeURIComponent(q)}`, { credentials: 'same-origin' });
	return res.ok ? (await res.json()).icons : [];
}

export const isAndroid = () => /Android/i.test(navigator.userAgent);

/** URL that opens the native Android app (falls back to the browser when it is not installed). */
export function appUrl(url, pkg) {
	const u = new URL(url);
	return `intent://${u.host}${u.pathname}${u.search}#Intent;scheme=https;package=${pkg};S.browser_fallback_url=${encodeURIComponent(url)};end`;
}

export const APP_NAMES = { 'org.jellyfin.mobile': 'Jellyfin', 'com.x8bit.bitwarden': 'Bitwarden', 'io.homeassistant.companion.android': 'Home Assistant' };

export function uid(prefix) {
	return `${prefix}-${Math.random().toString(36).slice(2, 8)}`;
}

export function greeting(name) {
	const h = new Date().getHours();
	const part = h < 5 ? 'Dobrou noc' : h < 10 ? 'Dobré ráno' : h < 18 ? 'Dobrý den' : 'Dobrý večer';
	return `${part}, ${name}`;
}
