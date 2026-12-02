<script>
	import { onMount } from 'svelte';
	import { api } from '#lib/api.js';
	import LineChart from '#lib/LineChart.svelte';
	import Sheet from '#lib/Sheet.svelte';
	import DateRange from '#lib/DateRange.svelte';

	const KEYS = ['cpu', 'ram', 'temp', 'power', 'cost', 'disk', 'net'];
	const RANGES = { '1h': '1 h', '6h': '6 h', '24h': '24 h' };
	const RANGE_TEXT = { '1h': 'Poslední hodina', '6h': 'Posledních 6 hodin', '24h': 'Posledních 24 hodin' };
	const PERCENT = ['cpu', 'ram', 'disk'];
	const NOTE = {
		cpu: 'Vytížení procesoru',
		ram: 'Obsazená paměť',
		temp: 'Nejteplejší jádro procesoru',
		power: 'Procesor a paměť měřené, zbytek PC odhad',
		cost: 'Kolik by stál měsíc při tomto příkonu',
		disk: 'Zaplnění disků',
		net: 'Příchozí a odchozí provoz dohromady'
	};

	let range = $state('6h'); // preset, or null when an own window is chosen
	let own = $state(null); // {from: Date, to: Date}
	let calendar = $state(false);
	let overview = $state(null);
	let charts = $state({});
	let failed = $state({});
	let loading = $state(true);
	let error = $state('');

	function window_() {
		if (!own) return null;
		const from = new Date(own.from.getFullYear(), own.from.getMonth(), own.from.getDate()).getTime() / 1000;
		const to = new Date(own.to.getFullYear(), own.to.getMonth(), own.to.getDate() + 1).getTime() / 1000;
		return [from, Math.min(to, Date.now() / 1000)];
	}

	async function load() {
		loading = true;
		const w = window_();
		const [ov, ...res] = await Promise.allSettled([api.overview(), ...KEYS.map((k) => (w ? api.seriesBetween(k, ...w) : api.series(k, range)))]);
		if (ov.status === 'fulfilled') overview = ov.value;
		// One broken chart must not hide the others.
		const c = {};
		const f = {};
		res.forEach((r, i) => (r.status === 'fulfilled' ? (c[KEYS[i]] = r.value) : (f[KEYS[i]] = r.reason?.message ?? 'Chyba')));
		charts = c;
		failed = f;
		error = res.every((r) => r.status === 'rejected') ? res[0].reason?.message ?? 'Grafy se nepodařilo načíst' : '';
		loading = false;
	}

	onMount(() => {
		load();
		// Live ranges refresh every minute; an own window in the past stays as it is.
		const t = setInterval(() => !own && load(), 60000);
		return () => clearInterval(t);
	});

	function setRange(k) {
		range = k;
		own = null;
		load();
	}
	function applyOwn(from, to) {
		own = { from, to };
		range = null;
		calendar = false;
		load();
	}

	const short = (d) => d.toLocaleDateString('cs-CZ', { day: 'numeric', month: 'numeric' });
	const long = (d) => d.toLocaleDateString('cs-CZ', { day: 'numeric', month: 'long' });
	let subtitle = $derived(
		own ? (own.from.getTime() === own.to.getTime() ? long(own.from) : `${long(own.from)} – ${long(own.to)}`) : RANGE_TEXT[range]
	);
	let ownLabel = $derived(own ? (own.from.getTime() === own.to.getTime() ? short(own.from) : `${short(own.from)}–${short(own.to)}`) : '');

	const now = (k) => overview?.[k]?.values ?? [];
	const level = (k, v) => (k === 'temp' ? (v > 85 ? 'bad' : v > 70 ? 'warn' : '') : PERCENT.includes(k) ? (v > 85 ? 'bad' : v > 70 ? 'warn' : '') : '');
	const fmt = (v) => (v == null ? '–' : (Math.abs(v) >= 100 ? Math.round(v) : Math.round(v * 10) / 10).toLocaleString('cs-CZ'));
	/** Average and peak over the shown period (single-line charts). */
	function stats(c) {
		if (!c || c.series.length !== 1) return null;
		const v = c.series[0].points.map((p) => p[1]);
		if (!v.length) return null;
		return { avg: v.reduce((a, b) => a + b, 0) / v.length, max: Math.max(...v) };
	}
</script>

<svelte:head><title>Grafy · Homelab</title></svelte:head>

<header>
	<p class="eyebrow">Server</p>
	<h1>Grafy <em>a měření</em></h1>
	<p class="sub">{subtitle}</p>
</header>

<div class="ranges" role="group" aria-label="Období">
	{#each Object.entries(RANGES) as [k, label]}
		<button class:sel={range === k} onclick={() => setRange(k)}>{label}</button>
	{/each}
	<button class="cal" class:sel={!!own} onclick={() => (calendar = true)} aria-label="Vybrat období v kalendáři">
		<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="5.5" width="16" height="14.5" rx="3" /><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4" /></svg>
		{#if own}<span class="num">{ownLabel}</span>{/if}
	</button>
</div>

{#if error}<div class="error">{error}</div>{/if}

<div class="list" class:loading>
	{#each KEYS as k, i}
		{@const c = charts[k]}
		{#if c || failed[k]}
			{@const st = stats(c)}
			<section class="card metric" style="--d:{i * 40}ms">
				<div class="head">
					<div>
						<p class="eyebrow">{c?.title ?? overview?.[k]?.title ?? k}</p>
						<p class="note">{NOTE[k]}</p>
					</div>
					{#if now(k).length === 1}
						{@const v = now(k)[0].value}
						<p class="big num {level(k, v)}"><small>teď</small>{fmt(v)}<span>{c?.unit ?? overview?.[k]?.unit}</span></p>
					{/if}
				</div>
				{#if now(k).length > 1}
					<div class="many">
						{#each now(k) as v}<span><small>{v.label}</small><b class="num {level(k, v.value)}">{fmt(v.value)}<i>{c?.unit ?? ''}</i></b></span>{/each}
					</div>
				{/if}
				{#if c}
					<LineChart series={c.series} unit={c.unit} max={PERCENT.includes(k) ? 100 : null} start={c.start} end={c.end} step={c.step} />
					{#if st}
						<p class="stats num"><span>průměr <b>{fmt(st.avg)} {c.unit}</b></span><span>nejvíc <b>{fmt(st.max)} {c.unit}</b></span></p>
					{/if}
				{:else}
					<p class="muted small">Graf se nepodařilo načíst: {failed[k]}</p>
				{/if}
			</section>
		{/if}
	{/each}
	{#if loading && !Object.keys(charts).length}
		{#each Array(3) as _}<div class="card ghost"></div>{/each}
	{/if}
</div>

<Sheet open={calendar} title="Vyber období" onclose={() => (calendar = false)}>
	<DateRange start={own?.from} end={own?.to} onapply={applyOwn} />
</Sheet>

<style>
	header {
		padding: 6px 2px 4px;
	}
	header h1 {
		font-size: 28px;
		margin: 6px 0 4px;
	}
	header h1 em {
		color: var(--accent);
	}
	.sub {
		margin: 0 0 18px;
		color: var(--muted);
		font-size: 14px;
	}
	.sub::first-letter {
		text-transform: uppercase;
	}
	.ranges {
		display: grid;
		grid-template-columns: 1fr 1fr 1fr auto;
		gap: 4px;
		padding: 4px;
		margin-bottom: 18px;
		border-radius: var(--r);
		background: var(--brackets), var(--glass);
		border: 1px solid var(--glass-border);
		backdrop-filter: blur(20px);
		-webkit-backdrop-filter: blur(20px);
	}
	.ranges button {
		height: 42px;
		border: 0;
		border-radius: var(--r);
		background: none;
		color: var(--muted);
		font-size: 14px;
		font-weight: 600;
		transition: background 0.3s var(--ease), color 0.3s;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		gap: 6px;
	}
	.ranges button.sel {
		background: var(--accent-soft);
		color: var(--accent);
		box-shadow: inset 0 0 0 1px var(--accent), var(--glow);
	}
	.ranges button {
		font-family: var(--display);
		letter-spacing: 0.08em;
	}
	.ranges .cal {
		padding: 0 14px;
		min-width: 50px;
	}
	.ranges .cal.sel {
		color: var(--accent);
	}
	.cal svg {
		width: 20px;
		height: 20px;
		fill: none;
		stroke: currentColor;
		stroke-width: 1.7;
		stroke-linecap: round;
	}
	.list {
		transition: opacity 0.3s;
	}
	.list.loading {
		opacity: 0.6;
	}
	.metric {
		padding: 18px 18px 14px;
		animation: rise 0.6s var(--ease) both;
		animation-delay: var(--d);
	}
	@keyframes rise {
		from {
			opacity: 0;
			transform: translateY(10px);
		}
	}
	.head {
		display: flex;
		justify-content: space-between;
		align-items: flex-start;
		gap: 10px;
		margin-bottom: 4px;
	}
	.head .eyebrow {
		margin: 0;
	}
	.note {
		margin: 3px 0 0;
		font-size: 12.5px;
		color: var(--muted);
	}
	.big {
		margin: -4px 0 0;
		font-family: var(--display);
		font-weight: 600;
		font-size: 36px;
		letter-spacing: 0.02em;
		text-shadow: var(--glow);
		line-height: 1;
		white-space: nowrap;
	}
	.big small {
		display: block;
		text-align: right;
		font-family: var(--sans);
		font-size: 10px;
		font-weight: 650;
		letter-spacing: 0.16em;
		text-transform: uppercase;
		color: var(--muted);
		margin-bottom: 2px;
	}
	.big span {
		font-family: var(--sans);
		font-size: 14px;
		font-weight: 500;
		color: var(--muted);
		letter-spacing: 0;
		margin-left: 3px;
	}
	.many {
		display: flex;
		flex-wrap: wrap;
		gap: 4px 18px;
		margin: 6px 0 4px;
	}
	.many span {
		display: flex;
		flex-direction: column;
	}
	.many small {
		font-size: 11px;
		color: var(--muted);
	}
	.many b {
		font-family: var(--serif);
		font-weight: 380;
		font-size: 24px;
	}
	.many i {
		font-style: normal;
		font-family: var(--sans);
		font-size: 12px;
		color: var(--muted);
		margin-left: 2px;
	}
	.warn {
		color: var(--warn);
	}
	.bad {
		color: var(--bad);
	}
	.stats {
		display: flex;
		gap: 18px;
		margin: 8px 0 0;
		padding-top: 10px;
		border-top: 1px solid var(--hair);
		font-size: 12.5px;
		color: var(--muted);
	}
	.stats b {
		color: var(--text);
		font-weight: 600;
	}
	.small {
		font-size: 13px;
	}
	.ghost {
		height: 240px;
		animation: shimmer 1.2s infinite alternate;
	}
	@keyframes shimmer {
		to {
			opacity: 0.45;
		}
	}
</style>
