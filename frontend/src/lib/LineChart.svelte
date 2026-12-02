<script>
	// SVG line chart, no library. series = [{label, points: [[unixTime, value], ...]}]
	// Smooth (monotone) curves, soft area under a single line, gaps where data is missing,
	// touch / hover to read the exact value.
	let { series = [], unit = '', max = null, start = null, end = null, step = 60 } = $props();

	let W = $state(340);
	const H = 168;
	const PAD = { l: 2, r: 2, t: 26, b: 22 };
	const COLORS = ['var(--accent)', 'var(--warn)', 'var(--ok)', 'var(--bad)', '#9b7bd8'];
	const uid = Math.random().toString(36).slice(2, 8);

	let all = $derived(series.flatMap((s) => s.points));
	let t0 = $derived(start ?? (all.length ? Math.min(...all.map((p) => p[0])) : 0));
	let t1 = $derived(end ?? (all.length ? Math.max(...all.map((p) => p[0])) : 1));
	let top = $derived.by(() => {
		if (max) return max;
		const m = Math.max(0, ...all.map((p) => p[1])) * 1.15 || 1;
		const mag = 10 ** Math.floor(Math.log10(m));
		return [1, 2, 2.5, 5, 10].map((f) => f * mag).find((v) => v >= m);
	});

	const x = (t) => PAD.l + ((t - t0) / Math.max(1, t1 - t0)) * (W - PAD.l - PAD.r);
	const y = (v) => H - PAD.b - (v / top) * (H - PAD.t - PAD.b);

	/** Split at gaps longer than 3 steps (the server or Prometheus was down). */
	function runs(points) {
		const out = [];
		let cur = [];
		for (const p of points) {
			if (cur.length && p[0] - cur[cur.length - 1][0] > step * 3) {
				out.push(cur);
				cur = [];
			}
			cur.push(p);
		}
		if (cur.length) out.push(cur);
		return out;
	}
	/** Monotone cubic curve (no overshoot above the real values). */
	function curve(pts) {
		const P = pts.map((p) => [x(p[0]), y(p[1])]);
		if (P.length < 3) return P.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join('');
		const n = P.length;
		const d = [];
		const m = [];
		for (let i = 0; i < n - 1; i++) d.push((P[i + 1][1] - P[i][1]) / (P[i + 1][0] - P[i][0] || 1));
		m[0] = d[0];
		m[n - 1] = d[n - 2];
		for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
		let s = `M${P[0][0].toFixed(1)},${P[0][1].toFixed(1)}`;
		for (let i = 0; i < n - 1; i++) {
			const h = (P[i + 1][0] - P[i][0]) / 3;
			s += `C${(P[i][0] + h).toFixed(1)},${(P[i][1] + m[i] * h).toFixed(1)} ${(P[i + 1][0] - h).toFixed(1)},${(P[i + 1][1] - m[i + 1] * h).toFixed(1)} ${P[i + 1][0].toFixed(1)},${P[i + 1][1].toFixed(1)}`;
		}
		return s;
	}
	const area = (pts) => `${curve(pts)}L${x(pts[pts.length - 1][0]).toFixed(1)},${H - PAD.b}L${x(pts[0][0]).toFixed(1)},${H - PAD.b}Z`;

	let span = $derived(t1 - t0);
	const fmt = (t) => {
		const d = new Date(t * 1000);
		if (span <= 36 * 3600) return d.toLocaleTimeString('cs-CZ', { hour: '2-digit', minute: '2-digit' });
		if (span <= 8 * 86400) return d.toLocaleDateString('cs-CZ', { weekday: 'short', day: 'numeric' });
		return d.toLocaleDateString('cs-CZ', { day: 'numeric', month: 'numeric' });
	};
	const full = (t) =>
		new Date(t * 1000).toLocaleString('cs-CZ', { weekday: 'short', day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit' });
	let ticks = $derived([0.08, 0.37, 0.66, 0.94].map((f) => t0 + f * span));
	const num = (v) => (Math.abs(v) >= 100 ? Math.round(v) : Math.round(v * 10) / 10).toLocaleString('cs-CZ');

	// reading under the finger / mouse
	let hoverT = $state(null);
	function pointer(e) {
		const r = e.currentTarget.getBoundingClientRect();
		const px = ((e.clientX - r.left) / r.width) * W;
		hoverT = t0 + ((px - PAD.l) / (W - PAD.l - PAD.r)) * span;
	}
	let readings = $derived.by(() => {
		if (hoverT == null) return null;
		const out = [];
		let at = null;
		series.forEach((s, i) => {
			let best = null;
			for (const p of s.points) if (!best || Math.abs(p[0] - hoverT) < Math.abs(best[0] - hoverT)) best = p;
			if (best && Math.abs(best[0] - hoverT) <= step * 2) {
				out.push({ label: s.label, value: best[1], color: COLORS[i % COLORS.length], x: x(best[0]), y: y(best[1]) });
				at ??= best[0];
			}
		});
		return out.length ? { at, items: out } : null;
	});
</script>

<div class="chart" bind:clientWidth={W}>
	<svg
		viewBox="0 0 {W} {H}"
		width={W}
		height={H}
		role="img"
		aria-label="graf"
		onpointermove={pointer}
		onpointerdown={pointer}
		onpointerleave={() => (hoverT = null)}
	>
		<defs>
			{#each series as _, i}
				<linearGradient id="fill-{uid}-{i}" x1="0" y1="0" x2="0" y2="1">
					<stop offset="0" stop-color={COLORS[i % COLORS.length]} stop-opacity="0.28" />
					<stop offset="1" stop-color={COLORS[i % COLORS.length]} stop-opacity="0" />
				</linearGradient>
			{/each}
		</defs>
		{#each [0.5, 1] as f}
			<line x1={PAD.l} x2={W - PAD.r} y1={y(top * f)} y2={y(top * f)} class="grid" />
			<text x={PAD.l + 2} y={y(top * f) - 5} class="axis">{num(top * f)} {unit}</text>
		{/each}
		<line x1={PAD.l} x2={W - PAD.r} y1={H - PAD.b} y2={H - PAD.b} class="base" />
		{#if all.length}
			{#each ticks as t, i}
				<text x={x(t)} y={H - 6} class="axis" text-anchor={i === 0 ? 'start' : i === ticks.length - 1 ? 'end' : 'middle'}>{fmt(t)}</text>
			{/each}
		{/if}
		{#each series as s, i}
			{#each runs(s.points) as r}
				{#if series.length === 1}<path d={area(r)} fill="url(#fill-{uid}-{i})" />{/if}
				<path d={curve(r)} class="line" stroke={COLORS[i % COLORS.length]} />
			{/each}
		{/each}
		{#if readings}
			<line x1={readings.items[0].x} x2={readings.items[0].x} y1={PAD.t - 6} y2={H - PAD.b} class="cross" />
			{#each readings.items as r}<circle cx={r.x} cy={r.y} r="4.5" fill="var(--sheet)" stroke={r.color} stroke-width="2.5" />{/each}
		{/if}
		{#if !all.length}<text x={W / 2} y={H / 2} class="axis" text-anchor="middle">Za toto období nejsou data</text>{/if}
	</svg>
	{#if readings}
		<div class="tip" style="left:{Math.min(Math.max(readings.items[0].x, 70), W - 70)}px">
			<small>{full(readings.at)}</small>
			{#each readings.items as r}<b class="num" style="--c:{r.color}">{#if readings.items.length > 1}<i></i>{/if}{num(r.value)} {unit}</b>{/each}
		</div>
	{/if}
</div>
{#if series.length > 1}
	<div class="legend">
		{#each series as s, i}
			<span><i style="background:{COLORS[i % COLORS.length]}"></i>{s.label}</span>
		{/each}
	</div>
{/if}

<style>
	.chart {
		position: relative;
		width: 100%;
	}
	svg {
		display: block;
		overflow: visible;
		touch-action: pan-y;
		user-select: none;
		-webkit-user-select: none;
	}
	.grid {
		stroke: var(--hair);
		stroke-width: 1;
		stroke-dasharray: 2 4;
	}
	.base {
		stroke: var(--hair);
		stroke-width: 1;
	}
	.axis {
		fill: var(--muted);
		font-size: 10.5px;
		font-variant-numeric: tabular-nums;
		letter-spacing: 0.02em;
	}
	.line {
		fill: none;
		filter: drop-shadow(0 0 4px color-mix(in srgb, currentColor 0%, var(--accent)));
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.cross {
		stroke: var(--muted);
		stroke-width: 1;
		stroke-dasharray: 3 3;
	}
	.tip {
		position: absolute;
		top: -8px;
		translate: -50% -100%;
		pointer-events: none;
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 1px;
		padding: 7px 11px;
		border-radius: var(--r);
		background: var(--glass-strong);
		border: 1px solid var(--glass-border);
		box-shadow: 0 10px 24px -10px rgb(0 0 0 / 0.35);
		white-space: nowrap;
		backdrop-filter: blur(16px);
		-webkit-backdrop-filter: blur(16px);
	}
	.tip small {
		font-size: 10.5px;
		color: var(--muted);
	}
	.tip b {
		font-family: var(--display);
		font-weight: 600;
		font-size: 15px;
		display: inline-flex;
		align-items: center;
		gap: 6px;
	}
	.tip b i {
		width: 7px;
		height: 7px;
		border-radius: 50%;
		background: var(--c);
	}
	.legend {
		display: flex;
		gap: 14px;
		flex-wrap: wrap;
		font-size: 12.5px;
		color: var(--muted);
		margin-top: 8px;
	}
	.legend i {
		display: inline-block;
		width: 14px;
		height: 3px;
		border-radius: 2px;
		margin-right: 6px;
		vertical-align: middle;
	}
</style>
