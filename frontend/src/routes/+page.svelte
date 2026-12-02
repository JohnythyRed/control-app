<script>
	import { onMount, tick } from 'svelte';
	import { flip } from 'svelte/animate';
	import ServiceIcon from '#lib/ServiceIcon.svelte';
	import Sheet from '#lib/Sheet.svelte';
	import { loadLauncher, saveLayout, post, searchIcons, isAndroid, appUrl, APP_NAMES, uid, greeting, normalize } from '#lib/launcher.js';

	let data = $state(null);
	let layout = $state(null);
	let error = $state('');
	let edit = $state(false);
	let query = $state('');
	let saveState = $state('');

	// sheets
	let tileSheet = $state(null); // tile id
	let openSheet = $state(null); // tile for "open in app?"
	let rememberChoice = $state(true);
	let addSheet = $state(false);
	let addKind = $state('link');
	let newName = $state('');
	let newUrl = $state('');
	let newCat = $state('');
	let sugSheet = $state(null);
	let sugFamily = $state(false);
	let iconQuery = $state('');
	let iconHits = $state([]);
	let catSheet = $state(null);

	let vitals = $state(null); // admins: CPU, RAM, temperature now
	async function load() {
		try {
			data = await loadLauncher();
			layout = data.layout;
			error = '';
		} catch (e) {
			error = e.message;
		}
		if (data?.me.is_admin)
			fetch('/api/metrics/overview', { credentials: 'same-origin' })
				.then((r) => (r.ok ? r.json() : null))
				.then((o) => o && (vitals = { cpu: o.cpu?.values[0]?.value, ram: o.ram?.values[0]?.value, temp: o.temp?.values[0]?.value, power: o.power?.values[0]?.value }))
				.catch(() => {});
	}
	onMount(() => {
		load();
		const t = setInterval(() => !edit && !dragging && !press && !anySheet() && load(), 30000);
		// While a tile is held or dragged the page must not scroll (touchmove must be cancelled before the
		// browser starts scrolling, so this listener is not passive).
		const block = (e) => press?.hold && e.cancelable && e.preventDefault();
		window.addEventListener('touchmove', block, { passive: false });
		return () => {
			clearInterval(t);
			window.removeEventListener('touchmove', block);
		};
	});
	const anySheet = () => tileSheet || openSheet || addSheet || sugSheet || catSheet || detail || peek;

	function persist() {
		saveLayout($state.snapshot(layout), (s) => (saveState = s));
	}

	// ---------- derived ----------
	let tiles = $derived.by(() => {
		if (!data || !layout) return {};
		const m = {};
		for (const t of data.tiles) m[t.id] = { ...t };
		for (const c of layout.custom) m[c.id] = { ...c, status: 'unknown', custom: true };
		for (const [id, o] of Object.entries(layout.tiles))
			if (m[id]) Object.assign(m[id], { name: o.name || m[id].name, icon: o.icon || m[id].icon, hidden: !!o.hidden, open: o.open });
		return m;
	});
	const shown = (ids) => ids.filter((id) => tiles[id] && (edit || !tiles[id].hidden));
	let problems = $derived(Object.values(tiles).filter((t) => t.status === 'down' && !t.hidden).length);
	let results = $derived.by(() => {
		const q = query.trim().toLowerCase();
		if (!q) return [];
		return Object.values(tiles)
			.filter((t) => !t.hidden && (t.name.toLowerCase().includes(q) || (t.description ?? '').toLowerCase().includes(q) || t.url.toLowerCase().includes(q)))
			.sort((a, b) => a.name.toLowerCase().indexOf(q) - b.name.toLowerCase().indexOf(q));
	});

	// ---------- opening ----------
	// Tiles are real <a href> links: the phone opens them natively (window.open from script can be
	// blocked silently in an installed app). Script only steps in for edit mode, long press and native apps.
	let suppressClick = false;
	function tileClick(e, id) {
		const t = tiles[id];
		if (suppressClick) {
			e.preventDefault();
			suppressClick = false;
			return;
		}
		if (edit) {
			// Opened on click (not on pointerup): the tap's own click would otherwise land on the sheet's
			// backdrop and close it right away on phones.
			e.preventDefault();
			openTileSheet(id);
			return;
		}
		if (t.android && isAndroid() && t.open !== 'web') {
			e.preventDefault();
			if (t.open === 'app') location.href = appUrl(t.url, t.android);
			else openSheet = t;
		}
		// otherwise: let the browser follow the link
	}
	function openLink(url) {
		// A real link click (works where window.open is blocked).
		const a = Object.assign(document.createElement('a'), { href: url, target: '_blank', rel: 'noopener' });
		document.body.appendChild(a);
		a.click();
		a.remove();
	}
	function choose(how) {
		const t = openSheet;
		if (rememberChoice) {
			layout.tiles[t.id] = { ...(layout.tiles[t.id] ?? {}), open: how };
			persist();
		}
		openSheet = null;
		if (how === 'app') location.href = appUrl(t.url, t.android); // intent:// must be a navigation
		else openLink(t.url);
	}
	function openResult(t) {
		if (t.android && isAndroid() && t.open !== 'web') {
			if (t.open === 'app') location.href = appUrl(t.url, t.android);
			else openSheet = t;
		} else openLink(t.url);
	}

	// ---------- long press: help bubble ----------
	let peek = $state(null); // {id, r: tile rect, top, left}
	let peekEl = $state(null);
	let peekAt = 0;
	function showPeek(id, el) {
		const r = el.getBoundingClientRect();
		peek = { id, r: { top: r.top, bottom: r.bottom, cx: r.left + r.width / 2 }, top: -9999, left: 0 };
		peekAt = Date.now();
		navigator.vibrate?.(12);
	}
	// Place the bubble once its height is known: above the tile, else below, else wherever it fits.
	$effect(() => {
		if (!peek || !peekEl) return;
		const h = peekEl.offsetHeight;
		const w = peekEl.offsetWidth;
		const { r } = peek;
		let top = r.top - 10 - h;
		if (top < 12) top = r.bottom + 10;
		if (top + h > innerHeight - 12) top = Math.max(12, innerHeight - 12 - h);
		const left = Math.min(Math.max(r.cx - w / 2, 12), innerWidth - 12 - w);
		if (top !== peek.top || left !== peek.left) Object.assign(peek, { top, left, below: top > r.top });
	});
	// Restart from the bubble (admins): first tap asks, second tap restarts.
	let restart = $state(null); // {id, phase: 'ask' | 'busy' | 'done' | 'error', text}
	let askTimer;
	async function restartTile(t) {
		if (restart?.id !== t.id || restart.phase === 'done' || restart.phase === 'error') {
			restart = { id: t.id, phase: 'ask' };
			clearTimeout(askTimer);
			askTimer = setTimeout(() => restart?.phase === 'ask' && (restart = null), 4000);
			return;
		}
		if (restart.phase !== 'ask') return;
		clearTimeout(askTimer);
		restart = { id: t.id, phase: 'busy' };
		navigator.vibrate?.(10);
		try {
			const r = await post(`/api/launcher/tiles/${t.id}/restart`, {});
			await load();
			restart = { id: t.id, phase: 'done', text: r.status === 'ok' ? 'Restartováno, běží' : r.status === 'down' ? 'Restartováno, zatím nenaběhlo – zkus za chvíli' : 'Restartováno' };
		} catch (e) {
			restart = { id: t.id, phase: 'error', text: `Restart se nepovedl: ${e.message}` };
		}
	}

	function closePeek() {
		if (Date.now() - peekAt < 450) return; // the finger that opened it is just lifting
		if (restart?.phase === 'busy') return;
		peek = null;
		restart = null;
	}
	let peekTile = $derived(peek ? tiles[peek.id] : null);

	// ---------- detail (i) ----------
	let detail = $state(null); // tile id
	let detailTile = $derived(detail ? tiles[detail] : null);
	function openDetail(id) {
		peek = null;
		detail = id;
	}
	function toggleFavorite(id) {
		const i = layout.favorites.indexOf(id);
		if (i >= 0) layout.favorites.splice(i, 1);
		else layout.favorites.push(id);
		navigator.vibrate?.(8);
		persist();
	}

	// ---------- drag & drop (tiles) ----------
	// Normal mode: hold 420 ms = help bubble; moving the finger after that starts edit mode and drags the
	// tile (like a phone home screen). Edit mode: hold 160 ms (touch) or move 5 px (mouse) = drag.
	// A quick swipe always scrolls the page. Moves and the drop are handled on the window, because the
	// pressed tile element can be re-created while it moves between categories.
	let dragging = $state(null); // {id, zone, origin, added, x, y, w, h, ox, oy}
	let press = null; // {id, zone, el, x0, y0, lx, ly, r, mouse, timer, hold, peeked}
	let scrollRaf = 0;
	let hoverRaf = 0;

	function zoneList(zone) {
		if (zone === 'fav') return layout.favorites;
		if (zone.startsWith('list:')) return layout.lists.find((l) => l.id === zone.slice(5))?.tiles;
		return layout.order[zone.slice(4)];
	}

	function tileDown(e, id, zone) {
		if (e.button > 0 || dragging) return;
		suppressClick = false;
		const el = e.currentTarget;
		const r = el.getBoundingClientRect();
		const mouse = e.pointerType === 'mouse';
		press = { id, zone, el, x0: e.clientX, y0: e.clientY, lx: e.clientX, ly: e.clientY, r, mouse, hold: false, peeked: false };
		press.timer = setTimeout(
			() => {
				if (!press) return;
				press.hold = true; // from now on the page does not scroll under this finger
				if (edit) startDrag();
				else {
					press.peeked = true;
					suppressClick = true;
					showPeek(id, el);
				}
			},
			edit ? (mouse ? 9999999 : 160) : 420
		);
	}
	function startDrag() {
		const p = press;
		clearTimeout(p.timer);
		p.hold = true;
		suppressClick = true;
		if (!edit) {
			edit = true;
			query = '';
		}
		peek = null;
		navigator.vibrate?.(10);
		dragging = { id: p.id, zone: p.zone, origin: p.zone, added: null, x: p.lx, y: p.ly, w: p.r.width, h: p.r.height, ox: p.x0 - p.r.left, oy: p.y0 - p.r.top };
		autoScroll();
	}
	function winMove(e) {
		if (!press) return catMove(e);
		press.lx = e.clientX;
		press.ly = e.clientY;
		const moved = Math.hypot(e.clientX - press.x0, e.clientY - press.y0);
		if (!dragging) {
			if (press.peeked) {
				if (moved > 12) startDrag(); // held, then moved: pick the tile up
			} else if (press.mouse && edit && moved > 5) startDrag();
			else if (moved > 10) {
				clearTimeout(press.timer); // the finger is scrolling, not pressing
				press = null;
			}
			return;
		}
		dragging.x = e.clientX;
		dragging.y = e.clientY;
		cancelAnimationFrame(hoverRaf);
		hoverRaf = requestAnimationFrame(() => dragging && hover(dragging.x, dragging.y));
	}
	function winUp() {
		catUp();
		if (!press) return;
		clearTimeout(press.timer);
		press = null;
		if (dragging) {
			cancelAnimationFrame(scrollRaf);
			cancelAnimationFrame(hoverRaf);
			hover(dragging.x, dragging.y);
			dragging = null;
			navigator.vibrate?.(6);
			persist();
		}
	}
	function winCancel() {
		// The browser took the gesture over (scroll, system gesture). A drag in progress is kept as it is.
		clearTimeout(press?.timer);
		press = null;
		catUp();
		if (dragging) {
			cancelAnimationFrame(scrollRaf);
			dragging = null;
			persist();
		}
	}

	/** Index where the dragged tile belongs in a grid: count the other tiles before the point (reading order).
	 * Uses layout positions (offsetLeft/Top), not the animated ones, so tiles do not swap back and forth. */
	function slotIndex(grid, x, y) {
		const g = grid.getBoundingClientRect();
		const px = x - g.left;
		const py = y - g.top;
		let idx = 0;
		for (const cell of grid.querySelectorAll(':scope > .cell')) {
			const tid = cell.dataset.cell;
			if (tid === dragging.id) continue;
			const cx = cell.offsetLeft + cell.offsetWidth / 2;
			const cy = cell.offsetTop + cell.offsetHeight / 2;
			const sameRow = Math.abs(cy - py) < cell.offsetHeight / 2;
			if (cy < py - cell.offsetHeight / 2 || (sameRow && cx < px)) idx++;
		}
		return idx;
	}
	function place(list, id, idx) {
		const others = list.filter((x) => x !== id);
		others.splice(Math.min(idx, others.length), 0, id);
		if (others.join() !== list.join()) list.splice(0, list.length, ...others);
	}
	function hover(x, y) {
		const grid = document.elementsFromPoint(x, y).find((el) => el.classList?.contains('grid') && el.dataset.zone);
		if (!grid) return;
		const to = grid.dataset.zone;
		const id = dragging.id;
		const target = zoneList(to);
		if (!target) return;
		// Leaving a favorites / list zone this drag added a copy to: take the copy out again.
		if (dragging.added && dragging.added !== to) {
			const l = zoneList(dragging.added);
			if (l) l.splice(l.indexOf(id), 1);
			dragging.added = null;
			dragging.zone = dragging.origin;
		}
		const idx = slotIndex(grid, x, y);
		const from = dragging.zone;
		if (to === from) return place(target, id, idx);
		if (from.startsWith('cat:') && to.startsWith('cat:')) {
			const src = zoneList(from);
			src.splice(src.indexOf(id), 1);
			place(target, id, idx);
			layout.tiles[id] = { ...(layout.tiles[id] ?? {}), category: to.slice(4) };
			dragging.zone = to;
			dragging.origin = to;
		} else if (!to.startsWith('cat:') && !target.includes(id)) {
			// Into favorites or a list: a copy (the tile stays in its category).
			place(target, id, idx);
			dragging.added = to;
			dragging.zone = to;
		} else if (!to.startsWith('cat:') && target.includes(id)) {
			dragging.zone = to;
			place(target, id, idx);
		}
	}
	function autoScroll() {
		cancelAnimationFrame(scrollRaf);
		const step = () => {
			if (!dragging) return;
			const top = 110;
			const bottom = innerHeight - 170;
			const v = dragging.y < top ? -(top - dragging.y) / 5 : dragging.y > bottom ? (dragging.y - bottom) / 5 : 0;
			if (v) {
				window.scrollBy(0, Math.max(-22, Math.min(22, v)));
				hover(dragging.x, dragging.y);
			}
			scrollRaf = requestAnimationFrame(step);
		};
		scrollRaf = requestAnimationFrame(step);
	}
	function removeFrom(zone, id) {
		const l = zoneList(zone);
		l.splice(l.indexOf(id), 1);
		persist();
	}

	// ---------- drag & drop (categories) ----------
	let catDrag = $state(null);
	function catDown(e, id) {
		e.preventDefault();
		catDrag = { id };
		navigator.vibrate?.(10);
	}
	function catMove(e) {
		if (!catDrag) return;
		const el = document.elementsFromPoint(e.clientX, e.clientY).find((x) => x.dataset?.cat && x.dataset.cat !== catDrag.id);
		if (!el) return;
		const r = el.getBoundingClientRect();
		const cats = layout.categories;
		const from = cats.findIndex((c) => c.id === catDrag.id);
		const to = cats.findIndex((c) => c.id === el.dataset.cat) + (e.clientY > r.top + r.height / 2 ? 1 : 0);
		if (to === from || to === from + 1) return;
		const [c] = cats.splice(from, 1);
		cats.splice(to > from ? to - 1 : to, 0, c);
	}
	function catUp() {
		if (catDrag) persist();
		catDrag = null;
	}
	function toggleFold(item) {
		if (edit) return;
		item.collapsed = !item.collapsed;
		persist();
	}

	// ---------- tile sheet ----------
	function openTileSheet(id) {
		tileSheet = id;
		iconQuery = '';
		iconHits = [];
	}
	let sheetTile = $derived(tileSheet ? tiles[tileSheet] : null);
	function override(id, patch) {
		layout.tiles[id] = { ...(layout.tiles[id] ?? {}), ...patch };
		persist();
	}
	function categoryOf(id) {
		return layout.categories.find((c) => layout.order[c.id]?.includes(id))?.id ?? '';
	}
	function moveToCategory(id, cat) {
		for (const c of layout.categories) layout.order[c.id] = layout.order[c.id].filter((x) => x !== id);
		layout.order[cat].push(id);
		override(id, { category: cat });
	}
	function toggleIn(list, id) {
		const i = list.indexOf(id);
		if (i >= 0) list.splice(i, 1);
		else list.push(id);
		persist();
	}
	let iconTimer;
	function findIcons() {
		clearTimeout(iconTimer);
		iconTimer = setTimeout(async () => (iconHits = iconQuery.length > 1 ? await searchIcons(iconQuery) : []), 250);
	}
	const COLORS = ['#7c5cff', '#2f9e74', '#e8590c', '#e64980', '#1c7ed6', '#f59f00', '#0ca678', '#868e96'];
	function setMono(id, color) {
		override(id, { icon: `mono:${tiles[id].name.slice(0, 2)}:${color}` });
	}
	function resetTile(id) {
		delete layout.tiles[id];
		persist();
	}
	function deleteCustom(id) {
		layout.custom = layout.custom.filter((c) => c.id !== id);
		layout = normalize($state.snapshot(layout), data.tiles);
		tileSheet = null;
		persist();
	}

	// ---------- adding ----------
	function startAdd(kind) {
		addKind = kind;
		newName = '';
		newUrl = 'https://';
		newCat = layout.categories[0]?.id ?? '';
		addSheet = true;
	}
	let addError = $state('');
	function doAdd() {
		const name = newName.trim();
		addError = '';
		if (!name) return (addError = 'Zadej název.');
		if (addKind === 'category') {
			const id = uid('cat');
			layout.categories.push({ id, name, collapsed: false });
			layout.order[id] = [];
		} else if (addKind === 'list') {
			layout.lists.push({ id: uid('list'), name, tiles: [] });
		} else {
			if (!/^https?:\/\/[^\s]+\.[^\s]+/.test(newUrl.trim())) return (addError = 'Adresa musí začínat https:// a být úplná.');
			const id = uid('link');
			layout.custom.push({ id, name, url: newUrl.trim(), icon: `mono:${name.slice(0, 2)}:#868e96`, category: newCat });
			layout.order[newCat].push(id);
		}
		addSheet = false;
		persist();
	}
	function renameItem(item, name) {
		item.name = name;
		persist();
	}
	function deleteCategory(c) {
		const rest = layout.categories.filter((x) => x.id !== c.id);
		if (!rest.length) return;
		layout.order[rest[0].id].push(...layout.order[c.id]);
		delete layout.order[c.id];
		layout.categories = rest;
		catSheet = null;
		persist();
	}
	function deleteList(l) {
		layout.lists = layout.lists.filter((x) => x.id !== l.id);
		catSheet = null;
		persist();
	}

	// ---------- discovered services (admin) ----------
	async function confirmSuggestion() {
		const s = sugSheet;
		await post('/api/launcher/catalog', { id: s.id, name: s.name, url: s.url, icon: s.icon, category: s.category, family: sugFamily });
		sugSheet = null;
		await load();
	}
	async function dismiss(s) {
		await post('/api/launcher/dismiss', { url: s.url });
		data.suggestions = data.suggestions.filter((x) => x.url !== s.url);
	}

	// ---------- logout ----------
	// Authentik's logout ends the login session; its outposts then end the sessions of every app behind
	// forward auth too. "Všude" opens Authentik's own list of sessions, where the other devices can be ended.
	const AUTH = 'https://auth.<tailnet>.ts.net';
	let logoutSheet = $state(false);
	async function logoutHere() {
		// the offline copy of the home screen must not outlive the login
		try {
			for (const k of await caches.keys()) await caches.delete(k);
		} catch {}
		location.href = `${AUTH}/flows/-/default/invalidation/`;
	}
	const sessionsUrl = `${AUTH}/if/user/#/settings;${encodeURIComponent(JSON.stringify({ page: 'page-sessions' }))}`;

	const NICK = { jan: 'Jane', family-member: 'Áňo' };
	// "Dobrý večer, Jane" -> the time word set in italics
	let hello = $derived.by(() => {
		const g = greeting(NICK[data?.me.name] ?? data?.me.name ?? '');
		const [first, ...rest] = g.split(' ');
		const [part, name] = rest.join(' ').split(', ');
		return { first, part, name };
	});
	let running = $derived(Object.values(tiles).filter((t) => !t.hidden && !t.custom && t.status === 'ok').length);
	const plural = (n) => (n === 1 ? 'problém' : n < 5 ? 'problémy' : 'problémů');
</script>

<svelte:head><title>Homelab</title></svelte:head>
<svelte:window onpointermove={winMove} onpointerup={winUp} onpointercancel={winCancel} />

{#snippet tile(id, zone, removable = false)}
	{@const t = tiles[id]}
	<a
		href={t.url}
		target="_blank"
		rel="noopener"
		draggable="false"
		class="tile"
		class:hidden={t.hidden}
		class:edit
		class:ghosted={dragging?.id === id && dragging.zone === zone}
		class:peeked={peek?.id === id}
		data-tile={id}
		data-zone={zone}
		style="--d:{(id.length % 5) * 0.06}s"
		onpointerdown={(e) => tileDown(e, id, zone)}
		onclick={(e) => tileClick(e, id)}
		oncontextmenu={(e) => e.preventDefault()}
		aria-label={t.name}
	>
		<span class="plate">
			<ServiceIcon icon={t.icon} name={t.name} size={38} />
			{#if t.status === 'down' && !t.custom}<span class="dot down" title="Nefunguje"></span>{/if}
		</span>
		<span class="label">{t.name}</span>
		{#if edit && removable}
			<span
				class="minus"
				role="button"
				tabindex="-1"
				aria-label="Odebrat"
				onpointerdown={(e) => e.stopPropagation()}
				onpointerup={(e) => e.stopPropagation()}
				onclick={(e) => {
					e.preventDefault();
					e.stopPropagation();
					removeFrom(zone, id);
				}}>−</span
			>
		{/if}
		{#if edit && t.hidden}<span class="eye">skryté</span>{/if}
	</a>
{/snippet}

<header>
	<button class="logout" aria-label="Odhlásit se" onclick={() => (logoutSheet = true)}>
		<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.5v8M7.2 6.6a7.5 7.5 0 1 0 9.6 0" /></svg>
	</button>
	<p class="eyebrow date"><span class="tick">◢</span> Homelab · {new Date().toLocaleDateString('cs-CZ', { weekday: 'long', day: 'numeric', month: 'long' })}</p>
	<h1 class="hello">
		{#if data}<span class="g">{hello.first} {hello.part},</span><span class="who">{hello.name}</span>{:else}<span class="who">Homelab</span>{/if}
	</h1>
	{#if data}
		<div class="status">
			<span class="state-line {problems ? 'bad' : 'ok'}">
				<span class="pulse"></span>
				{#if problems}Pozor: {problems} {plural(problems)} – červené tečky{:else}Všechny systémy v pořádku{#if running}<span class="faint">&nbsp;· {running} služeb</span>{/if}{/if}
			</span>
			{#if data.offline}<span class="tag">offline</span>{/if}
			{#if saveState === 'error'}<span class="tag bad">neuloženo</span>{/if}
		</div>
		{#if vitals}
			<a class="vitals" href="/charts" aria-label="Stav serveru, otevřít grafy">
				{#each [['CPU', vitals.cpu, '%', 100], ['Paměť', vitals.ram, '%', 100], ['Teplota', vitals.temp, '°C', 100], ['Příkon', vitals.power, 'W', 60]] as [label, v, unit, full]}
					{#if v != null}
						<span class:hot={unit !== 'W' && v > 80}>
							<small>{label}</small>
							<b class="num">{Math.round(v)}<i>{unit}</i></b>
							<em class="bar"><u style="width:{Math.min(100, (v / full) * 100)}%"></u></em>
						</span>
					{/if}
				{/each}
			</a>
		{/if}
	{/if}
</header>

{#if error}<div class="error">{error}</div>{/if}

{#if data && layout}
	{#if !edit && data.suggestions.length}
		{#each data.suggestions as s (s.url)}
			<div class="suggest">
				<ServiceIcon icon={s.icon} name={s.name} size={34} />
				<div class="st"><small class="eyebrow">Nová služba</small><b>{s.name}</b><span>{s.url.replace('https://', '')}</span></div>
				<button
					class="pill primary"
					onclick={() => {
						sugSheet = { ...s, category: layout.categories[0]?.id ?? 'admin' };
						sugFamily = false;
					}}>Přidat</button
				>
				<button class="pill" onclick={() => dismiss(s)}>Teď ne</button>
			</div>
		{/each}
	{/if}

	{#if layout.favorites.length || edit}
		<section class="block">
			<div class="head red"><span class="h"><span class="star">✦</span> Oblíbené</span><span class="rule"></span><span class="count num">{String(shown(layout.favorites).length).padStart(2, '0')}</span><span class="chevbtn" aria-hidden="true"></span></div>
			<div class="grid fav" data-zone="fav">
				{#each shown(layout.favorites) as id (id)}<div class="cell" data-cell={id} animate:flip={{ duration: 220 }}>{@render tile(id, 'fav', true)}</div>{/each}
				{#if edit && !layout.favorites.length}<p class="hint">Přetáhni sem dlaždici, nebo ji podrž a dej „Do oblíbených“.</p>{/if}
			</div>
		</section>
	{/if}

	{#each layout.lists as l (l.id)}
		<section class="block">
			<div class="head">
				<button class="h link" onclick={() => (edit ? (catSheet = { list: l }) : toggleFold(l))}>
					<span class="listmark">◆</span>
					{l.name}
				</button>
				<span class="rule"></span>
				<span class="count num">{String(shown(l.tiles).length).padStart(2, '0')}</span>
				<button class="chevbtn" aria-label="Sbalit" onclick={() => !edit && toggleFold(l)}><span class="chev" class:shut={l.collapsed && !edit}>›</span></button>
			</div>
			<div class="fold" class:shut={l.collapsed && !edit}>
				<div class="grid" class:drop={!!dragging} data-zone="list:{l.id}">
					{#each shown(l.tiles) as id (id)}<div class="cell" data-cell={id} animate:flip={{ duration: 220 }}>{@render tile(id, `list:${l.id}`, true)}</div>{/each}
					{#if edit && !l.tiles.length}<p class="hint">Přetáhni sem dlaždice.</p>{/if}
				</div>
			</div>
		</section>
	{/each}

	{#each layout.categories as c (c.id)}
		{#if edit || shown(layout.order[c.id] ?? []).length}
			<section class="block" class:lifted={catDrag?.id === c.id} data-cat={c.id}>
				<div class="head">
					{#if edit}<span class="handle" role="button" tabindex="-1" aria-label="Přesunout kategorii" onpointerdown={(e) => catDown(e, c.id)}>⠿</span>{/if}
					<button class="h link" onclick={() => (edit ? (catSheet = { cat: c }) : toggleFold(c))}>
						<span class="listmark">▸</span>
						{c.name}
					</button>
					<span class="rule"></span>
					<span class="count num">{String(shown(layout.order[c.id] ?? []).length).padStart(2, '0')}</span>
					<button class="chevbtn" aria-label="Sbalit" onclick={() => !edit && toggleFold(c)}><span class="chev" class:shut={c.collapsed && !edit}>›</span></button>
				</div>
				<div class="fold" class:shut={c.collapsed && !edit}>
					<div class="grid" class:drop={!!dragging} data-zone="cat:{c.id}">
						{#each shown(layout.order[c.id] ?? []) as id (id)}<div class="cell" data-cell={id} animate:flip={{ duration: 220 }}>{@render tile(id, `cat:${c.id}`)}</div>{/each}
						{#if edit && !(layout.order[c.id] ?? []).length}<p class="hint">Prázdná kategorie.</p>{/if}
					</div>
				</div>
			</section>
		{/if}
	{/each}

	<div class="spacer"></div>
{:else if !error}
	<div class="skeleton">{#each Array(8) as _}<span></span>{/each}</div>
{/if}

{#if dragging}
	{@const t = tiles[dragging.id]}
	<div class="ghost" style="left:{dragging.x - dragging.ox}px;top:{dragging.y - dragging.oy}px;width:{dragging.w}px;height:{dragging.h}px">
		<span class="plate"><ServiceIcon icon={t.icon} name={t.name} size={38} /></span>
		<span class="label">{t.name}</span>
	</div>
{/if}

{#snippet chips(items, onpick)}
	<div class="deps">
		{#each items as d (d.id ?? d)}
			{#if d.id}
				<button class="dep" onclick={() => onpick(d.id)}><ServiceIcon icon={tiles[d.id]?.icon ?? d.icon} name={d.name} size={18} />{d.name}</button>
			{:else}
				<span class="dep plain">{d}</span>
			{/if}
		{/each}
	</div>
{/snippet}

{#if peek && peekTile}
	{@const t = peekTile}
	{@const info = t.info ?? {}}
	<div class="peek-back" role="presentation" onclick={closePeek}></div>
	<div class="peek" class:below={peek.below} bind:this={peekEl} style="left:{peek.left}px;top:{peek.top}px" role="dialog" aria-label={t.name}>
		<div class="peek-head">
			<span class="plate sm"><ServiceIcon icon={t.icon} name={t.name} size={30} /></span>
			<div class="peek-title">
				<b>{t.name}</b>
				<span class="state {t.status}">{t.custom ? 'vlastní odkaz' : t.status === 'ok' ? 'běží' : t.status === 'down' ? 'nefunguje' : 'stav neznámý'}</span>
			</div>
			{#if !t.custom}<button class="info-btn" aria-label="Detail: co {t.name} dělá" onclick={() => openDetail(t.id)}>i</button>{/if}
		</div>
		{#if info.short}<p class="peek-text">{info.short}</p>{/if}
		{#if info.needs?.length}<div class="peek-sec"><small>Potřebuje</small>{@render chips(info.needs, openDetail)}</div>{/if}
		{#if info.used_by?.length || info.also?.length}
			<div class="peek-sec"><small>Závisí na ní</small>{@render chips([...(info.used_by ?? []), ...(info.also ?? [])], openDetail)}</div>
		{/if}
		{#if t.restartable}
			{@const r = restart?.id === t.id ? restart : null}
			<button class="restart" class:urgent={t.status === 'down'} class:ask={r?.phase === 'ask'} disabled={r?.phase === 'busy'} onclick={() => restartTile(t)}>
				<svg class:spin={r?.phase === 'busy'} viewBox="0 0 24 24" aria-hidden="true"><path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4v4h-4" /></svg>
				{#if r?.phase === 'ask'}Opravdu restartovat? Klepni znovu
				{:else if r?.phase === 'busy'}Restartuji…
				{:else if t.status === 'down'}Nefunguje – restartovat
				{:else}Restartovat{/if}
			</button>
			{#if r?.phase === 'done' || r?.phase === 'error'}<p class="restart-msg" class:bad={r.phase === 'error' || t.status === 'down'}>{r.text}</p>{/if}
		{/if}
		<div class="peek-actions">
			<button class:on={layout.favorites.includes(t.id)} onclick={() => toggleFavorite(t.id)}>
				<span class="star">{layout.favorites.includes(t.id) ? '★' : '☆'}</span>{layout.favorites.includes(t.id) ? 'V oblíbených' : 'Do oblíbených'}
			</button>
			<button
				onclick={() => {
					peek = null;
					edit = true;
					query = '';
				}}>Upravit plochu</button
			>
		</div>
	</div>
{/if}

<!-- thumb zone -->
<div class="dock">
	{#if results.length}
		<div class="results">
			{#each results.slice(0, 6) as t (t.id)}
				<a class="res" href={t.url} target="_blank" rel="noopener" onclick={(e) => { if (t.android && isAndroid() && t.open !== 'web') { e.preventDefault(); openResult(t); } }}>
					<ServiceIcon icon={t.icon} name={t.name} size={30} /><span>{t.name}</span><small>{t.description ?? ''}</small>
				</a>
			{/each}
		</div>
	{:else if query.trim()}
		<div class="results"><p class="hint">Nic nenalezeno.</p></div>
	{/if}
	{#if edit}
		<div class="editbar">
			<button onclick={() => startAdd('category')}>+ Kategorie</button>
			<button onclick={() => startAdd('list')}>+ Seznam</button>
			<button onclick={() => startAdd('link')}>+ Odkaz</button>
			<button class="done" onclick={() => (edit = false)}>Hotovo</button>
		</div>
	{:else}
		<div class="searchbar">
			<svg class="mag" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="m16 16 4 4" /></svg>
			<input placeholder="Hledat službu" bind:value={query} onkeydown={(e) => e.key === 'Enter' && results[0] && openResult(results[0])} enterkeyhint="go" aria-label="Hledat službu" />
			{#if query}<button class="x" aria-label="Smazat hledání" onclick={() => (query = '')}>×</button>{/if}
			<button
				class="editbtn"
				onclick={() => {
					edit = true;
					query = '';
				}}>Upravit</button
			>
		</div>
	{/if}
</div>

<!-- detail: what the service does, step by step -->
<Sheet open={!!detailTile} title="" onclose={() => (detail = null)}>
	{#if detailTile}
		{@const t = detailTile}
		{@const info = t.info ?? {}}
		<div class="detail">
			<div class="d-hero">
				<span class="plate lg"><ServiceIcon icon={t.icon} name={t.name} size={52} /></span>
				<div>
					<h2>{t.name}</h2>
					<span class="state {t.status}">{t.status === 'ok' ? 'Běží' : t.status === 'down' ? 'Nefunguje' : 'Stav neznámý'}</span>
				</div>
			</div>
			{#if info.short}<p class="d-lead">{info.short}</p>{/if}
			{#if info.about}<p class="d-about">{info.about}</p>{/if}
			{#if info.steps?.length}
				<h3>Jak to funguje</h3>
				<ol class="steps">
					{#each info.steps as step, i}<li><span class="n">{i + 1}</span><span>{step}</span></li>{/each}
				</ol>
			{/if}
			{#if info.needs?.length}<h3>Potřebuje ke svému běhu</h3>{@render chips(info.needs, (id) => (detail = id))}{/if}
			{#if info.used_by?.length || info.also?.length}
				<h3>Závisí na ní</h3>
				{@render chips([...(info.used_by ?? []), ...(info.also ?? [])], (id) => (detail = id))}
				<p class="hint">Když {t.name} nepoběží, tyto služby budou mít problém.</p>
			{/if}
			<div class="actions">
				<button class:on-fav={layout.favorites.includes(t.id)} onclick={() => toggleFavorite(t.id)}>{layout.favorites.includes(t.id) ? '★ V oblíbených' : '☆ Do oblíbených'}</button>
				<a class="primary btn" href={t.url} target="_blank" rel="noopener" onclick={(e) => { if (t.android && isAndroid() && t.open !== 'web') { e.preventDefault(); openResult(t); } }}>Otevřít</a>
			</div>
		</div>
	{/if}
</Sheet>

<!-- logout -->
<Sheet open={logoutSheet} title="Odhlásit se" onclose={() => (logoutSheet = false)}>
	<div class="choices">
		<button class="choice red" onclick={logoutHere}>Odhlásit tady</button>
		<p class="hint">Odhlásí tento telefon / počítač ze všech služeb za přihlášením (Sonarr, Radarr, Jellyseerr, Grafana…). Znovu se přihlásíš otiskem nebo heslem.</p>
		<a class="choice" href={sessionsUrl} target="_blank" rel="noopener">Odhlásit i ostatní zařízení…</a>
		<p class="hint">Otevře seznam tvých přihlášení v Authentiku – u každého zařízení je tlačítko na ukončení. Hodí se při ztrátě telefonu.</p>
	</div>
</Sheet>

<!-- open in app? -->
<Sheet open={!!openSheet} title={openSheet ? `Otevřít ${openSheet.name}` : ''} onclose={() => (openSheet = null)}>
	{#if openSheet}
		<div class="choices">
			<button class="choice primary" onclick={() => choose('app')}>V aplikaci {APP_NAMES[openSheet.android] ?? ''}</button>
			<button class="choice" onclick={() => choose('web')}>V prohlížeči</button>
			<label class="check"><input type="checkbox" bind:checked={rememberChoice} /> Zapamatovat volbu</label>
		</div>
	{/if}
</Sheet>

<!-- tile settings -->
<Sheet open={!!sheetTile} title={sheetTile?.name ?? ''} onclose={() => (tileSheet = null)}>
	{#if sheetTile}
		{@const t = sheetTile}
		<div class="form">
			<label>Název<input value={t.name} onchange={(e) => override(t.id, { name: e.currentTarget.value.trim() })} /></label>
			{#if t.custom}
				<label
					>Adresa<input
						value={t.url}
						inputmode="url"
						onchange={(e) => {
							const c = layout.custom.find((x) => x.id === t.id);
							if (/^https?:\/\//.test(e.currentTarget.value)) {
								c.url = e.currentTarget.value.trim();
								persist();
							}
						}}
					/></label
				>
			{/if}
			<div class="row">
				<span class="lbl">Ikona</span>
				<ServiceIcon icon={t.icon} name={t.name} size={40} />
				<input class="grow" placeholder="Hledat ikonu (např. plex)" bind:value={iconQuery} oninput={findIcons} aria-label="Hledat ikonu" />
			</div>
			{#if iconHits.length}
				<div class="icons">
					{#each iconHits as n (n)}<button class="ic" title={n} onclick={() => override(t.id, { icon: n })}><ServiceIcon icon={n} name={n} size={34} /></button>{/each}
				</div>
			{/if}
			<div class="swatches">
				<span class="lbl">Monogram</span>
				{#each COLORS as col}<button class="sw" style="background:{col}" aria-label="Monogram v barvě {col}" onclick={() => setMono(t.id, col)}></button>{/each}
			</div>
			<label
				>Kategorie
				<select value={categoryOf(t.id)} onchange={(e) => moveToCategory(t.id, e.currentTarget.value)}>
					{#each layout.categories as c}<option value={c.id}>{c.name}</option>{/each}
				</select>
			</label>
			<div class="toggles">
				<button class="tog" class:on={layout.favorites.includes(t.id)} onclick={() => toggleIn(layout.favorites, t.id)}>★ Oblíbené</button>
				{#each layout.lists as l}<button class="tog" class:on={l.tiles.includes(t.id)} onclick={() => toggleIn(l.tiles, t.id)}>≡ {l.name}</button>{/each}
				<button class="tog" class:on={t.hidden} onclick={() => override(t.id, { hidden: !t.hidden })}>{t.hidden ? 'Skryté' : 'Skrýt'}</button>
			</div>
			{#if t.android}
				<label
					>Otevírat
					<select value={layout.tiles[t.id]?.open ?? 'ask'} onchange={(e) => override(t.id, { open: e.currentTarget.value === 'ask' ? undefined : e.currentTarget.value })}>
						<option value="ask">Zeptat se</option><option value="app">V aplikaci</option><option value="web">V prohlížeči</option>
					</select>
				</label>
			{/if}
			<div class="actions">
				{#if t.custom}<button class="danger" onclick={() => deleteCustom(t.id)}>Smazat odkaz</button>{/if}
				{#if layout.tiles[t.id] && !t.custom}<button onclick={() => resetTile(t.id)}>Obnovit výchozí</button>{/if}
				<button class="primary" onclick={() => (tileSheet = null)}>Hotovo</button>
			</div>
		</div>
	{/if}
</Sheet>

<!-- add -->
<Sheet open={addSheet} onclose={() => (addSheet = false)} title={addKind === 'category' ? 'Nová kategorie' : addKind === 'list' ? 'Nový seznam' : 'Vlastní odkaz'}>
	<div class="form">
		<label>Název<input bind:value={newName} placeholder={addKind === 'list' ? 'Večer' : addKind === 'category' ? 'Domácnost' : 'Nákupní seznam'} oninput={() => (addError = '')} /></label>
		{#if addKind === 'link'}
			<label>Adresa<input bind:value={newUrl} inputmode="url" oninput={() => (addError = '')} /></label>
			<label>Kategorie<select bind:value={newCat}>{#each layout?.categories ?? [] as c}<option value={c.id}>{c.name}</option>{/each}</select></label>
		{/if}
		{#if addError}<p class="err">{addError}</p>{/if}
		<div class="actions"><button onclick={() => (addSheet = false)}>Zrušit</button><button class="primary" onclick={doAdd}>Přidat</button></div>
	</div>
</Sheet>

<!-- category / list settings -->
<Sheet open={!!catSheet} title={catSheet?.cat ? 'Kategorie' : 'Seznam'} onclose={() => (catSheet = null)}>
	{#if catSheet}
		{@const item = catSheet.cat ?? catSheet.list}
		<div class="form">
			<label>Název<input value={item.name} onchange={(e) => renameItem(item, e.currentTarget.value.trim() || item.name)} /></label>
			<div class="actions">
				{#if catSheet.cat}<button class="danger" onclick={() => deleteCategory(item)}>Smazat kategorii</button>{:else}<button class="danger" onclick={() => deleteList(item)}>Smazat seznam</button>{/if}
				<button class="primary" onclick={() => (catSheet = null)}>Hotovo</button>
			</div>
			{#if catSheet.cat}<p class="hint">Dlaždice ze smazané kategorie se přesunou do první kategorie.</p>{/if}
		</div>
	{/if}
</Sheet>

<!-- new service found in the homelab -->
<Sheet open={!!sugSheet} title={sugSheet ? `Přidat ${sugSheet.name}` : ''} onclose={() => (sugSheet = null)}>
	{#if sugSheet}
		<div class="form">
			<label>Název<input bind:value={sugSheet.name} /></label>
			<label>Kategorie<select bind:value={sugSheet.category}>{#each layout.categories as c}<option value={c.id}>{c.name}</option>{/each}</select></label>
			<div class="toggles"><button class="tog" class:on={sugFamily} onclick={() => (sugFamily = !sugFamily)}>Uvidí i rodina</button></div>
			<p class="hint">Přístup do samotné služby dál hlídá Authentik.</p>
			<div class="actions"><button onclick={() => (sugSheet = null)}>Zrušit</button><button class="primary" onclick={confirmSuggestion}>Přidat pro všechny</button></div>
		</div>
	{/if}
</Sheet>

<style>
	/* ----- header ----- */
	header {
		position: relative;
		padding: 6px 2px 18px;
	}
	.logout {
		position: absolute;
		top: 0;
		right: 0;
		width: 40px;
		height: 40px;
		display: flex;
		align-items: center;
		justify-content: center;
		border-radius: var(--r);
		border: 1px solid var(--glass-border);
		background: var(--glass);
		color: var(--muted);
		backdrop-filter: blur(10px);
		-webkit-backdrop-filter: blur(10px);
		transition: color 0.2s, box-shadow 0.2s, border-color 0.2s;
	}
	.logout:active,
	.logout:hover {
		color: var(--red);
		border-color: color-mix(in srgb, var(--red) 60%, transparent);
		box-shadow: var(--glow-red);
	}
	.logout svg {
		width: 19px;
		height: 19px;
		fill: none;
		stroke: currentColor;
		stroke-width: 1.9;
		stroke-linecap: round;
	}
	.date {
		margin: 0 0 12px;
		color: var(--accent);
		text-shadow: 0 0 8px rgb(80 170 255 / 0.6);
	}
	.tick {
		margin-right: 4px;
	}
	.hello {
		display: flex;
		flex-direction: column;
		gap: 4px;
		margin: 0 0 14px;
		text-transform: uppercase;
	}
	.hello .g {
		font-family: var(--display);
		font-size: 14px;
		font-weight: 600;
		letter-spacing: 0.32em;
		color: #ffb3a8;
		text-shadow: 0 0 10px rgb(255 50 40 / 0.7);
	}
	.who {
		font-family: var(--display);
		font-size: clamp(42px, 13vw, 60px);
		font-weight: 700;
		letter-spacing: 0.06em;
		line-height: 0.95;
		color: var(--text);
		text-shadow: var(--glow);
	}
	.status {
		display: flex;
		align-items: center;
		gap: 8px;
		flex-wrap: wrap;
	}
	.state-line {
		display: inline-flex;
		align-items: center;
		gap: 9px;
		font-family: var(--display);
		font-size: 12px;
		font-weight: 600;
		letter-spacing: 0.12em;
		text-transform: uppercase;
	}
	.state-line.ok {
		color: var(--ok);
	}
	.state-line.bad {
		color: var(--bad);
		text-shadow: 0 0 10px color-mix(in srgb, var(--bad) 60%, transparent);
	}
	.faint {
		color: var(--muted);
		font-weight: 450;
	}
	.tag {
		font-family: var(--display);
		font-size: 10px;
		font-weight: 650;
		letter-spacing: 0.14em;
		text-transform: uppercase;
		padding: 3px 8px;
		border-radius: 3px;
		border: 1px solid var(--hair);
		color: var(--muted);
	}
	.tag.bad {
		color: var(--bad);
		border-color: color-mix(in srgb, var(--bad) 40%, transparent);
	}
	.pulse {
		width: 7px;
		height: 7px;
		border-radius: 50%;
		background: currentColor;
		box-shadow: 0 0 8px currentColor;
		animation: ping 2.4s infinite;
	}
	@keyframes ping {
		0% {
			box-shadow: 0 0 0 0 color-mix(in srgb, currentColor 55%, transparent);
		}
		70%,
		100% {
			box-shadow: 0 0 0 8px transparent;
		}
	}
	/* instrument strip: readout + segmented bar per gauge */
	.vitals {
		display: grid;
		grid-auto-flow: column;
		grid-auto-columns: 1fr;
		gap: 6px;
		margin-top: 16px;
		text-decoration: none;
		color: var(--text);
	}
	.vitals > span {
		display: flex;
		flex-direction: column;
		gap: 3px;
		padding: 9px 10px 10px;
		border-radius: var(--r);
		background: var(--brackets), var(--glass);
		--bk: 7px;
		border: 1px solid var(--hair);
		backdrop-filter: blur(10px);
		-webkit-backdrop-filter: blur(10px);
	}
	.vitals small {
		font-family: var(--display);
		font-size: 9.5px;
		font-weight: 600;
		letter-spacing: 0.18em;
		text-transform: uppercase;
		color: var(--muted);
	}
	.vitals b {
		font-family: var(--display);
		font-weight: 600;
		font-size: 22px;
		letter-spacing: 0.02em;
		line-height: 1.1;
	}
	.vitals i {
		font-style: normal;
		font-size: 11px;
		font-weight: 500;
		color: var(--muted);
		margin-left: 2px;
	}
	.bar {
		display: block;
		height: 4px;
		background: var(--hair);
		/* cut into segments like an LED gauge */
		-webkit-mask: repeating-linear-gradient(90deg, #000 0 5px, transparent 5px 7px);
		mask: repeating-linear-gradient(90deg, #000 0 5px, transparent 5px 7px);
	}
	.bar u {
		display: block;
		height: 100%;
		background: var(--accent);
		box-shadow: var(--glow);
	}
	.vitals .hot b,
	.vitals .hot small {
		color: var(--bad);
	}
	.vitals .hot .bar u {
		background: var(--red);
		box-shadow: var(--glow-red);
	}
	.vitals .hot {
		border-color: color-mix(in srgb, var(--red) 50%, transparent);
	}
	.error {
		background: color-mix(in srgb, var(--bad) 15%, transparent);
		border: 1px solid var(--bad);
		border-radius: var(--r);
		padding: 12px;
		margin-bottom: 12px;
	}

	/* ----- discovered services ----- */
	.suggest {
		display: flex;
		align-items: center;
		gap: 12px;
		padding: 12px 12px 12px 14px;
		margin-bottom: 20px;
		border-radius: var(--r);
		background: var(--brackets), var(--glass);
		border: 1px solid var(--glass-border);
		box-shadow: var(--shadow-card);
		backdrop-filter: blur(20px);
		-webkit-backdrop-filter: blur(20px);
		animation: pop 0.4s cubic-bezier(0.3, 1.4, 0.5, 1);
	}
	@keyframes pop {
		from {
			transform: scale(0.94);
			opacity: 0;
		}
	}
	.st {
		flex: 1;
		min-width: 0;
		display: flex;
		flex-direction: column;
	}
	.st b {
		font-family: var(--display);
		font-weight: 650;
		font-size: 16px;
		letter-spacing: 0.06em;
		text-transform: uppercase;
	}
	.st .eyebrow {
		font-size: 9.5px;
	}
	.st span {
		font-size: 12px;
		color: var(--muted);
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	/* ----- blocks ----- */
	.block {
		margin-bottom: 26px;
		transition: transform 0.15s, opacity 0.15s;
	}
	.block.lifted {
		transform: scale(0.98);
		opacity: 0.7;
	}
	.head {
		display: flex;
		align-items: center;
		gap: 6px;
		margin: 0 4px 8px;
	}
	.h {
		display: inline-flex;
		align-items: center;
		gap: 7px;
		font-family: var(--display);
		font-size: 12px;
		font-weight: 600;
		letter-spacing: 0.22em;
		text-transform: uppercase;
		color: var(--muted);
		white-space: nowrap;
	}
	/* each section rule is a blade: white-hot core, coloured halo, fading out */
	.rule {
		flex: 1;
		height: 2px;
		margin-left: 6px;
		border-radius: 2px;
		background: linear-gradient(90deg, #f4faff 0%, #cfe8ff 35%, color-mix(in srgb, var(--accent) 70%, transparent) 70%, transparent 100%);
		filter: drop-shadow(0 0 3px var(--accent)) drop-shadow(0 0 8px rgb(40 120 255 / 0.6));
		opacity: 0.85;
	}
	.head.red .rule {
		background: linear-gradient(90deg, #fff4f2 0%, #ffd0c8 35%, color-mix(in srgb, var(--red) 75%, transparent) 70%, transparent 100%);
		filter: drop-shadow(0 0 3px var(--red)) drop-shadow(0 0 8px rgb(255 30 20 / 0.6));
	}
	.head.red .count {
		color: var(--red);
		text-shadow: var(--glow-red);
	}
	.chevbtn {
		display: inline-block;
		background: none;
		border: 0;
		padding: 6px 4px;
		color: var(--muted);
		min-width: 30px;
		min-height: 34px;
	}
	.link {
		background: none;
		border: 0;
		padding: 6px 0;
		min-height: 36px;
		cursor: pointer;
		font-family: inherit;
	}
	.star {
		color: #ffd0c8;
		font-size: 12px;
		text-shadow: var(--glow-red);
	}
	.listmark {
		font-size: 10px;
		color: var(--accent);
		text-shadow: var(--glow);
	}
	.count {
		font-family: var(--display);
		font-size: 12px;
		font-weight: 600;
		letter-spacing: 0.1em;
		color: var(--accent);
		opacity: 0.8;
	}
	.chev {
		display: inline-block;
		transform: rotate(90deg);
		transition: transform 0.25s;
		font-size: 16px;
	}
	.chev.shut {
		transform: rotate(0);
	}
	.handle {
		touch-action: none;
		cursor: grab;
		font-size: 20px;
		padding: 6px 8px;
		color: var(--muted);
	}
	.fold {
		display: grid;
		grid-template-rows: 1fr;
		transition: grid-template-rows 0.3s cubic-bezier(0.3, 0.8, 0.3, 1);
	}
	.fold.shut {
		grid-template-rows: 0fr;
	}
	.fold.shut > .grid {
		min-height: 0;
		padding-top: 0;
		padding-bottom: 0;
		outline: 0;
	}
	.fold > .grid {
		overflow: hidden;
	}

	.grid {
		position: relative;
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 14px 6px;
		min-height: 24px;
		padding: 2px;
		border-radius: var(--r);
		transition: background 0.2s, outline-color 0.2s;
		outline: 1.5px dashed transparent;
		outline-offset: 2px;
	}
	/* while dragging: show where a tile can go */
	.grid.drop {
		outline-color: color-mix(in srgb, var(--accent) 35%, transparent);
		background: color-mix(in srgb, var(--accent) 5%, transparent);
		min-height: 84px;
	}
	/* favorites sit on their own glass shelf */
	.grid.fav {
		padding: 12px 6px 8px;
		background: var(--brackets), var(--glass);
		border: 1px solid var(--glass-border);
		backdrop-filter: blur(18px) saturate(1.4);
		-webkit-backdrop-filter: blur(18px) saturate(1.4);
		box-shadow: var(--shadow-card);
		border-radius: var(--r);
		min-height: 96px;
	}
	.grid.fav.drop {
		outline-color: color-mix(in srgb, #ffc94d 70%, transparent);
	}
	@media (min-width: 560px) {
		.grid {
			grid-template-columns: repeat(6, minmax(0, 1fr));
		}
	}

	/* ----- tiles: phone-like icons (squircle plate + label below) ----- */
	.tile,
	.ghost {
		position: relative;
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 6px;
		padding: 6px 2px 4px;
		border-radius: var(--r);
		color: var(--text);
		font: inherit;
		text-decoration: none;
		cursor: pointer;
		user-select: none;
		-webkit-user-select: none;
		-webkit-touch-callout: none;
		-webkit-tap-highlight-color: transparent;
		touch-action: manipulation;
		transition: transform 0.18s cubic-bezier(0.3, 1.4, 0.5, 1), opacity 0.2s;
	}
	.tile:active .plate {
		transform: scale(0.92);
		border-color: var(--accent);
		box-shadow: inset 0 0 14px var(--accent-soft), var(--glow);
	}
	@media (hover: hover) {
		.tile:hover .plate {
			transform: translateY(-2px);
			border-color: var(--accent);
			box-shadow: inset 0 0 14px var(--accent-soft), var(--glow);
		}
	}
	.tile.edit {
		animation: jiggle 0.32s ease-in-out infinite alternate;
		animation-delay: var(--d);
	}
	@keyframes jiggle {
		from {
			transform: rotate(-1.3deg);
		}
		to {
			transform: rotate(1.3deg);
		}
	}
	.tile.ghosted {
		opacity: 0.25;
		animation: none;
	}
	.tile.peeked {
		z-index: 35;
		transform: scale(1.06);
		box-shadow: 0 10px 30px rgb(0 0 0 / 0.25);
	}
	.tile.hidden {
		opacity: 0.45;
	}
	.plate {
		position: relative;
		width: 60px;
		height: 60px;
		display: flex;
		align-items: center;
		justify-content: center;
		border-radius: 12px;
		background: var(--plate);
		border: 1px solid var(--glass-border);
		backdrop-filter: blur(18px) saturate(1.4);
		-webkit-backdrop-filter: blur(18px) saturate(1.4);
		box-shadow: inset 0 1px 0 var(--plate-hi), var(--plate-shadow);
		transition: transform 0.18s cubic-bezier(0.3, 1.4, 0.5, 1), box-shadow 0.2s;
	}
	.label {
		font-size: 11.5px;
		font-weight: 520;
		letter-spacing: 0.01em;
		line-height: 1.2;
		max-width: 100%;
		text-align: center;
		overflow: hidden;
		display: -webkit-box;
		-webkit-line-clamp: 2;
		line-clamp: 2;
		-webkit-box-orient: vertical;
		overflow-wrap: anywhere;
		padding: 0 2px;
	}
	/* only problems get a dot: a calm screen makes a red one stand out */
	.dot {
		position: absolute;
		top: -3px;
		right: -3px;
		width: 14px;
		height: 14px;
		border-radius: 50%;
		border: 2.5px solid var(--dot-ring);
	}
	.dot.down {
		background: #fff;
		box-shadow: var(--glow-red);
		animation: alarm 1.4s infinite;
	}
	@keyframes alarm {
		50% {
			box-shadow: 0 0 0 5px color-mix(in srgb, var(--bad) 30%, transparent);
		}
	}
	.minus {
		position: absolute;
		z-index: 2;
		top: -2px;
		left: calc(50% - 41px);
		width: 24px;
		height: 24px;
		border-radius: 50%;
		background: var(--bad);
		color: white;
		font-weight: 800;
		display: flex;
		align-items: center;
		justify-content: center;
		box-shadow: 0 2px 6px rgb(0 0 0 / 0.3);
	}
	.eye {
		position: absolute;
		bottom: 3px;
		font-size: 10px;
		color: var(--muted);
	}
	.ghost {
		position: fixed;
		z-index: 30;
		pointer-events: none;
		transform: scale(1.12) rotate(-3deg);
	}
	.ghost .plate {
		box-shadow: inset 0 1px 0 var(--plate-hi), 0 18px 40px rgb(0 0 0 / 0.35);
		background: var(--sheet);
	}
	.hint {
		grid-column: 1 / -1;
		color: var(--muted);
		font-size: 13px;
		margin: 4px;
	}
	.err {
		color: var(--bad);
		font-size: 13px;
		margin: 0;
	}

	/* ----- dock (thumb zone) ----- */
	.spacer {
		height: 90px;
	}
	.dock {
		position: fixed;
		left: 0;
		right: 0;
		bottom: calc(var(--nav-h) + env(safe-area-inset-bottom));
		z-index: 20;
		padding: 0 12px 8px;
		max-width: 640px;
		margin: 0 auto;
	}
	.searchbar,
	.editbar,
	.results {
		background: var(--brackets), var(--glass-strong);
		border: 1px solid var(--glass-border);
		backdrop-filter: blur(24px) saturate(1.5);
		-webkit-backdrop-filter: blur(24px) saturate(1.5);
		box-shadow: 0 1px 0 var(--plate-hi) inset, 0 20px 44px -18px rgb(0 0 0 / 0.38);
	}
	.searchbar {
		display: flex;
		align-items: center;
		gap: 6px;
		border-radius: var(--r);
		padding: 5px 5px 5px 14px;
	}
	.mag {
		width: 19px;
		height: 19px;
		flex: none;
		color: var(--muted);
	}
	.searchbar input {
		flex: 1;
		min-width: 0;
		background: none;
		border: 0;
		outline: 0;
		color: var(--text);
		font-size: 16px;
		font-family: inherit;
		height: 40px;
	}
	.searchbar input::placeholder {
		color: var(--faint);
	}
	.x {
		background: none;
		border: 0;
		color: var(--muted);
		font-size: 24px;
		width: 40px;
		height: 44px;
	}
	.editbtn {
		border: 0;
		border-radius: var(--r);
		font-family: inherit;
		background: var(--accent-soft);
		color: var(--accent);
		font-weight: 650;
		font-size: 14px;
		padding: 0 16px;
		height: 40px;
	}
	.results {
		border-radius: var(--r);
		padding: 6px;
		margin-bottom: 8px;
		display: flex;
		flex-direction: column;
		animation: pop 0.2s ease-out;
	}
	.res {
		text-decoration: none;
		display: flex;
		align-items: center;
		gap: 12px;
		padding: 9px 10px;
		border: 0;
		background: none;
		color: var(--text);
		font: inherit;
		font-size: 16px;
		border-radius: var(--r);
		text-align: left;
		min-height: 48px;
	}
	.res small {
		margin-left: auto;
		color: var(--muted);
		font-size: 12px;
	}
	.editbar {
		display: flex;
		gap: 6px;
		border-radius: var(--r);
		padding: 6px;
	}
	.editbar button {
		flex: 1;
		min-width: 0;
		white-space: nowrap;
		padding: 0 6px;
		height: 46px;
		border: 0;
		border-radius: var(--r);
		background: var(--glass);
		color: var(--text);
		font: inherit;
		font-size: 13px;
		font-weight: 600;
	}
	.editbar .done {
		background: var(--accent);
		color: var(--on-accent);
		box-shadow: var(--glow);
	}
	.editbar button,
	.editbtn,
	.actions button,
	.peek-actions button,
	.restart,
	.btn {
		font-family: var(--display);
		letter-spacing: 0.08em;
		text-transform: uppercase;
	}
	.peek-actions button {
		font-size: 11.5px;
		letter-spacing: 0.05em;
		white-space: nowrap;
	}

	/* ----- forms in sheets ----- */
	.form {
		display: flex;
		flex-direction: column;
		gap: 14px;
		padding-bottom: 6px;
	}
	.form label {
		display: flex;
		flex-direction: column;
		gap: 6px;
		font-size: 13px;
		color: var(--muted);
		font-weight: 600;
	}
	.form input,
	.form select {
		width: 100%;
		min-width: 0;
		height: 48px;
		border-radius: var(--r);
		border: 1px solid var(--glass-border);
		background: var(--field);
		color: var(--text);
		font-size: 16px;
		padding: 0 14px;
	}
	.row {
		display: flex;
		align-items: center;
		gap: 10px;
	}
	.grow {
		flex: 1;
		min-width: 0;
	}
	.lbl {
		font-size: 13px;
		color: var(--muted);
		font-weight: 600;
		min-width: 70px;
	}
	.icons {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(52px, 1fr));
		gap: 6px;
		max-height: 180px;
		overflow-y: auto;
	}
	.ic {
		height: 52px;
		border-radius: var(--r);
		border: 1px solid var(--glass-border);
		background: var(--glass);
		display: flex;
		align-items: center;
		justify-content: center;
	}
	.swatches {
		display: flex;
		align-items: center;
		gap: 8px;
		flex-wrap: wrap;
	}
	.sw {
		width: 32px;
		height: 32px;
		border-radius: 50%;
		border: 2px solid var(--glass-border);
	}
	.toggles {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
	}
	.tog,
	.pill {
		height: 42px;
		padding: 0 16px;
		border-radius: var(--r);
		border: 1px solid var(--glass-border);
		background: var(--glass);
		color: var(--text);
		font: inherit;
		font-size: 14px;
		font-weight: 600;
	}
	.pill {
		height: 36px;
		padding: 0 13px;
		font-size: 13px;
		flex: none;
	}
	.tog.on,
	.pill.primary {
		background: var(--accent);
		color: var(--on-accent);
		border-color: transparent;
	}
	.actions {
		display: flex;
		gap: 8px;
		justify-content: flex-end;
		flex-wrap: wrap;
		margin-top: 4px;
	}
	.actions button,
	.choice {
		height: 50px;
		padding: 0 20px;
		border-radius: var(--r);
		border: 1px solid var(--glass-border);
		background: var(--glass);
		color: var(--text);
		font: inherit;
		font-weight: 700;
		font-size: 15px;
	}
	.actions .primary,
	.choice.primary {
		background: var(--accent);
		color: var(--on-accent);
		border-color: transparent;
	}
	.actions .danger {
		color: var(--bad);
		margin-right: auto;
	}
	.choice.red {
		background: var(--red);
		color: #fff;
		border-color: transparent;
		box-shadow: var(--glow-red);
	}
	.choice {
		font-family: var(--display);
		letter-spacing: 0.08em;
		text-transform: uppercase;
	}
	a.choice {
		display: flex;
		align-items: center;
		justify-content: center;
		text-decoration: none;
	}
	.choices .hint {
		margin: -4px 2px 6px;
	}
	.choices {
		display: flex;
		flex-direction: column;
		gap: 10px;
		padding-bottom: 6px;
	}
	.check {
		display: flex;
		align-items: center;
		gap: 10px;
		color: var(--muted);
		font-size: 15px;
		padding: 6px 2px;
	}
	.check input {
		width: 20px;
		height: 20px;
	}

	/* ----- cells (animated slots) ----- */
	.cell {
		display: flex;
		min-width: 0;
	}
	.cell > .tile {
		flex: 1;
		min-width: 0;
	}

	/* ----- long-press bubble ----- */
	.peek-back {
		position: fixed;
		inset: 0;
		z-index: 34;
		background: rgb(0 0 0 / 0.18);
		animation: fadein 0.15s ease-out;
	}
	.peek {
		position: fixed;
		z-index: 36;
		width: min(310px, calc(100vw - 24px));
		max-height: calc(100vh - 24px);
		overflow-y: auto;
		padding: 14px;
		border-radius: var(--r);
		background: var(--brackets), var(--glass-strong);
		border: 1px solid var(--glass-border);
		backdrop-filter: blur(24px) saturate(1.5);
		-webkit-backdrop-filter: blur(24px) saturate(1.5);
		box-shadow: 0 18px 50px rgb(0 0 0 / 0.3);
		animation: peekin 0.22s cubic-bezier(0.2, 1.2, 0.4, 1);
		transform-origin: 50% 100%;
	}
	.peek.below {
		transform-origin: 50% 0;
	}
	@keyframes peekin {
		from {
			opacity: 0;
			scale: 0.9;
		}
	}
	@keyframes fadein {
		from {
			opacity: 0;
		}
	}
	.peek-head {
		display: flex;
		align-items: center;
		gap: 10px;
	}
	.plate.sm {
		width: 42px;
		height: 42px;
		border-radius: var(--r);
		flex: none;
	}
	.plate.lg {
		width: 72px;
		height: 72px;
		border-radius: var(--r);
		flex: none;
	}
	.peek-title {
		flex: 1;
		min-width: 0;
		display: flex;
		flex-direction: column;
	}
	.peek-title b {
		font-family: var(--display);
		font-weight: 650;
		font-size: 17px;
		letter-spacing: 0.08em;
		text-transform: uppercase;
	}
	.state {
		font-size: 12px;
		font-weight: 600;
		color: var(--muted);
	}
	.state.ok {
		color: var(--ok);
	}
	.state.down {
		color: var(--bad);
	}
	.info-btn {
		flex: none;
		width: 30px;
		height: 30px;
		border-radius: 50%;
		border: 1.5px solid var(--accent);
		background: var(--accent-soft);
		color: var(--accent);
		font: 700 14px var(--display);
		box-shadow: var(--glow);
		display: flex;
		align-items: center;
		justify-content: center;
		cursor: pointer;
		/* bigger touch target than it looks */
		box-shadow: 0 0 0 7px transparent;
	}
	.peek-text {
		margin: 10px 0 0;
		font-size: 14px;
		line-height: 1.4;
	}
	.peek-sec {
		margin-top: 10px;
	}
	.peek-sec small,
	.detail h3 {
		display: block;
		font-size: 11px;
		font-weight: 700;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		color: var(--muted);
		margin: 0 0 6px;
	}
	.deps {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.dep {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		height: 30px;
		padding: 0 10px 0 6px;
		border-radius: var(--r);
		border: 1px solid var(--glass-border);
		background: var(--glass);
		color: var(--text);
		font: inherit;
		font-size: 13px;
		font-weight: 600;
		cursor: pointer;
	}
	.dep.plain {
		padding: 0 10px;
		cursor: default;
		font-weight: 500;
		color: var(--muted);
	}
	.peek-actions {
		display: flex;
		gap: 8px;
		margin-top: 12px;
	}
	.peek-actions button {
		flex: 1;
		height: 40px;
		border-radius: var(--r);
		border: 0;
		background: var(--glass);
		color: var(--text);
		font: inherit;
		font-size: 13px;
		font-weight: 650;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		gap: 6px;
		cursor: pointer;
	}
	.peek-actions button.on {
		background: color-mix(in srgb, #ffc94d 22%, transparent);
	}

	.restart {
		width: 100%;
		margin-top: 12px;
		height: 42px;
		border-radius: var(--r);
		border: 1px solid var(--hair);
		background: none;
		color: var(--text);
		font: inherit;
		font-size: 13.5px;
		font-weight: 600;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		gap: 8px;
		transition: background 0.25s, color 0.25s, border-color 0.25s;
	}
	.restart svg {
		width: 17px;
		height: 17px;
		fill: none;
		stroke: currentColor;
		stroke-width: 1.9;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.restart.urgent {
		color: var(--bad);
		border-color: color-mix(in srgb, var(--bad) 40%, transparent);
		background: color-mix(in srgb, var(--bad) 8%, transparent);
	}
	.restart.ask {
		background: var(--red);
		border-color: transparent;
		color: white;
		box-shadow: var(--glow-red);
	}
	.restart:disabled {
		opacity: 0.75;
	}
	.spin {
		animation: spin 0.9s linear infinite;
	}
	@keyframes spin {
		to {
			rotate: 360deg;
		}
	}
	.restart-msg {
		margin: 8px 2px 0;
		font-size: 13px;
		color: var(--ok);
	}
	.restart-msg.bad {
		color: var(--bad);
	}

	/* ----- detail sheet ----- */
	.detail {
		display: flex;
		flex-direction: column;
		gap: 4px;
		padding-bottom: 6px;
	}
	.d-hero {
		display: flex;
		align-items: center;
		gap: 14px;
		margin-bottom: 8px;
	}
	.d-hero h2 {
		margin: 0;
		font-family: var(--display);
		font-weight: 650;
		font-size: 26px;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		line-height: 1.05;
		text-shadow: var(--glow);
	}
	.d-lead {
		font-family: var(--sans);
		font-size: 17px;
		font-weight: 600;
		line-height: 1.4;
		margin: 0 0 6px;
	}
	.d-about {
		font-size: 14.5px;
		line-height: 1.55;
		color: var(--text);
		opacity: 0.85;
		margin: 0 0 10px;
	}
	.detail h3 {
		margin-top: 12px;
	}
	.steps {
		list-style: none;
		padding: 0;
		margin: 0;
		display: flex;
		flex-direction: column;
		gap: 0;
	}
	.steps li {
		display: flex;
		gap: 12px;
		position: relative;
		padding-bottom: 12px;
		font-size: 14.5px;
		line-height: 1.45;
	}
	/* thin line connecting the step numbers */
	.steps li:not(:last-child)::before {
		content: '';
		position: absolute;
		left: 12px;
		top: 26px;
		bottom: 2px;
		width: 2px;
		background: var(--accent-soft);
	}
	.steps .n {
		flex: none;
		width: 26px;
		height: 26px;
		border-radius: 50%;
		background: var(--accent-soft);
		color: var(--accent);
		font-family: var(--display);
		font-weight: 700;
		font-size: 13px;
		display: flex;
		align-items: center;
		justify-content: center;
	}
	.btn {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		text-decoration: none;
		height: 50px;
		padding: 0 24px;
		border-radius: var(--r);
		background: var(--accent);
		color: var(--on-accent);
		font-weight: 700;
		font-size: 15px;
	}
	.actions .on-fav {
		background: color-mix(in srgb, #ffc94d 22%, transparent);
	}

	.skeleton {
		display: grid;
		grid-template-columns: repeat(4, 1fr);
		gap: 10px;
		margin-top: 30px;
	}
	.skeleton span {
		width: 60px;
		height: 60px;
		margin: 6px auto 30px;
		border-radius: var(--r);
		background: var(--glass);
		animation: shimmer 1.2s infinite alternate;
	}
	@keyframes shimmer {
		to {
			opacity: 0.4;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.tile.edit,
		.dot.down,
		.pulse {
			animation: none;
		}
	}
</style>
