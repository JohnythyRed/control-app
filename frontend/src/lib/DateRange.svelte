<script>
	// Calendar for picking a date range: first tap = start, second tap = end (any order).
	// Only days between `min` and today can be picked (Prometheus keeps 30 days).
	let { start = null, end = null, minDays = 30, onapply = () => {} } = $props();

	const day0 = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
	const today = day0(new Date());
	const min = new Date(today.getFullYear(), today.getMonth(), today.getDate() - minDays);

	let a = $state(start ? day0(start) : null);
	let b = $state(end ? day0(end) : null);
	let month = $state(new Date((b ?? today).getFullYear(), (b ?? today).getMonth(), 1));

	const MONTHS = ['leden', 'únor', 'březen', 'duben', 'květen', 'červen', 'červenec', 'srpen', 'září', 'říjen', 'listopad', 'prosinec'];
	const DAYS = ['Po', 'Út', 'St', 'Čt', 'Pá', 'So', 'Ne'];

	let cells = $derived.by(() => {
		const first = new Date(month);
		const lead = (first.getDay() + 6) % 7; // Monday first
		const count = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
		return [...Array(lead).fill(null), ...Array.from({ length: count }, (_, i) => new Date(month.getFullYear(), month.getMonth(), i + 1))];
	});
	const same = (x, y) => x && y && x.getTime() === y.getTime();
	const off = (d) => d < min || d > today;
	let lo = $derived(a && b ? (a < b ? a : b) : a);
	let hi = $derived(a && b ? (a < b ? b : a) : a);

	function pick(d) {
		if (off(d)) return;
		if (!a || b) {
			a = d;
			b = null;
		} else b = d;
		navigator.vibrate?.(5);
	}
	function preset(fromDaysAgo, toDaysAgo) {
		a = new Date(today.getFullYear(), today.getMonth(), today.getDate() - fromDaysAgo);
		b = new Date(today.getFullYear(), today.getMonth(), today.getDate() - toDaysAgo);
		month = new Date(b.getFullYear(), b.getMonth(), 1);
	}
	const canPrev = $derived(month > new Date(min.getFullYear(), min.getMonth(), 1));
	const canNext = $derived(month < new Date(today.getFullYear(), today.getMonth(), 1));
	const fmt = (d) => d.toLocaleDateString('cs-CZ', { day: 'numeric', month: 'long' });
	let nights = $derived(lo && hi ? Math.round((hi - lo) / 86400000) + 1 : 0);
</script>

<div class="cal">
	<div class="presets">
		<button onclick={() => preset(0, 0)}>Dnes</button>
		<button onclick={() => preset(1, 1)}>Včera</button>
		<button onclick={() => preset(6, 0)}>7 dní</button>
		<button onclick={() => preset(13, 0)}>14 dní</button>
		<button onclick={() => preset(minDays, 0)}>30 dní</button>
	</div>

	<div class="month">
		<button class="nav" aria-label="Předchozí měsíc" disabled={!canPrev} onclick={() => (month = new Date(month.getFullYear(), month.getMonth() - 1, 1))}>‹</button>
		<b><em>{MONTHS[month.getMonth()]}</em> {month.getFullYear()}</b>
		<button class="nav" aria-label="Další měsíc" disabled={!canNext} onclick={() => (month = new Date(month.getFullYear(), month.getMonth() + 1, 1))}>›</button>
	</div>

	<div class="grid">
		{#each DAYS as d}<span class="dow">{d}</span>{/each}
		{#each cells as d}
			{#if d}
				<button
					class="day num"
					class:off={off(d)}
					class:today={same(d, today)}
					class:edge={same(d, lo) || same(d, hi)}
					class:lo={same(d, lo) && hi && !same(lo, hi)}
					class:hi={same(d, hi) && lo && !same(lo, hi)}
					class:mid={lo && hi && d > lo && d < hi}
					disabled={off(d)}
					onclick={() => pick(d)}>{d.getDate()}</button
				>
			{:else}<span></span>{/if}
		{/each}
	</div>

	<div class="foot">
		<p>
			{#if lo && hi}<b>{fmt(lo)}</b>{#if !same(lo, hi)}&nbsp;– <b>{fmt(hi)}</b>{/if} <span class="muted">· {nights} {nights === 1 ? 'den' : nights < 5 ? 'dny' : 'dní'}</span>
			{:else if lo}Teď vyber konec{:else}Klepni na počáteční den{/if}
		</p>
		<button class="btn" disabled={!lo} onclick={() => onapply(lo, hi ?? lo)}>Zobrazit</button>
	</div>
	<p class="note">Server si pamatuje posledních {minDays} dní.</p>
</div>

<style>
	.cal {
		display: flex;
		flex-direction: column;
		gap: 14px;
		padding-bottom: 4px;
	}
	.presets {
		display: flex;
		gap: 6px;
		overflow-x: auto;
		scrollbar-width: none;
	}
	.presets button {
		flex: none;
		height: 34px;
		padding: 0 14px;
		border-radius: var(--r);
		border: 1px solid var(--hair);
		background: var(--glass);
		color: var(--text);
		font-size: 13px;
		font-weight: 550;
	}
	.month {
		display: flex;
		align-items: center;
		justify-content: space-between;
	}
	.month b {
		font-family: var(--display);
		font-weight: 600;
		font-size: 19px;
		letter-spacing: 0.1em;
		text-transform: uppercase;
	}
	.month em {
		font-style: normal;
		font-weight: 340;
	}
	.month b::first-letter {
		text-transform: uppercase;
	}
	.nav {
		width: 40px;
		height: 40px;
		border-radius: 50%;
		border: 1px solid var(--hair);
		background: var(--glass);
		color: var(--text);
		font-size: 22px;
		line-height: 1;
	}
	.nav:disabled {
		opacity: 0.3;
	}
	.grid {
		display: grid;
		grid-template-columns: repeat(7, 1fr);
		row-gap: 4px;
	}
	.dow {
		text-align: center;
		font-size: 10.5px;
		font-weight: 650;
		letter-spacing: 0.1em;
		text-transform: uppercase;
		color: var(--muted);
		padding-bottom: 6px;
	}
	.day {
		height: 42px;
		border: 0;
		background: none;
		color: var(--text);
		font-size: 15px;
		font-weight: 500;
		position: relative;
		border-radius: 0;
	}
	.day.today::after {
		content: '';
		position: absolute;
		bottom: 5px;
		left: 50%;
		width: 4px;
		height: 4px;
		margin-left: -2px;
		border-radius: 50%;
		background: var(--accent);
	}
	.day.off {
		color: var(--faint);
		opacity: 0.45;
	}
	.day.mid {
		background: var(--accent-soft);
	}
	.day.lo {
		background: linear-gradient(90deg, transparent 50%, var(--accent-soft) 50%);
	}
	.day.hi {
		background: linear-gradient(90deg, var(--accent-soft) 50%, transparent 50%);
	}
	/* the chosen edge days: a full disc */
	.day.edge {
		color: var(--on-accent);
		z-index: 0;
	}
	.day.edge::before {
		content: '';
		position: absolute;
		inset: 1px calc(50% - 20px);
		border-radius: var(--r);
		background: var(--accent);
		z-index: -1;
		box-shadow: 0 6px 14px -6px var(--accent);
	}
	.day.edge.today::after {
		background: var(--on-accent);
	}
	.foot {
		display: flex;
		align-items: center;
		gap: 12px;
		border-top: 1px solid var(--hair);
		padding-top: 14px;
	}
	.foot p {
		flex: 1;
		margin: 0;
		font-size: 14px;
	}
	.foot .btn {
		min-height: 46px;
	}
	.note {
		margin: 0;
		font-size: 12px;
		color: var(--muted);
	}
</style>
