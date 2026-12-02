<script>
	import { onMount } from 'svelte';
	import { api, bytes, STATE_TEXT } from '#lib/api.js';

	let services = $state([]);
	let error = $state('');
	let loading = $state(true);
	let filter = $state('problems-first');

	async function load() {
		try {
			services = (await api.services()).services;
			error = '';
		} catch (e) {
			error = e.message;
		} finally {
			loading = false;
		}
	}

	onMount(() => {
		load();
		const t = setInterval(load, 15000);
		return () => clearInterval(t);
	});

	const bad = (s) => s.state !== 'running' || s.health === 'unhealthy';

	let stacks = $derived.by(() => {
		const groups = {};
		for (const s of services) (groups[s.stack || 'ostatní'] ??= []).push(s);
		return Object.entries(groups).sort(([a, x], [b, y]) => {
			if (filter === 'problems-first') {
				const d = Number(y.some(bad)) - Number(x.some(bad));
				if (d) return d;
			}
			return a.localeCompare(b);
		});
	});
	let problems = $derived(services.filter(bad).length);
</script>

<p class="eyebrow top">Kontejnery</p>
<h1>Služby <em>a stav</em></h1>

{#if error}<div class="error">{error}</div>{/if}

{#if !loading}
	<div class="summary card">
		<div><b>{services.length - problems}</b><span class="muted">běží</span></div>
		<div class:alert={problems}><b>{problems}</b><span class="muted">problém</span></div>
	</div>
{/if}

{#each stacks as [stack, items]}
	<section>
		<h2>{stack} <span class="n num">{items.length}</span></h2>
		<div class="card group">
		{#each items as s (s.name)}
			<a class="svc" href="/service/{encodeURIComponent(s.name)}">
				<span class="dot {bad(s) ? 'red' : s.health === 'starting' ? 'yellow' : 'green'}"></span>
				<div class="info">
					<div class="name">{s.service || s.name}</div>
					<div class="muted small">
						{STATE_TEXT[s.state] ?? s.state}{s.health ? ` · ${s.health === 'healthy' ? 'zdravé' : s.health === 'unhealthy' ? 'NEZDRAVÉ' : 'startuje'}` : ''}
						{#if s.memory_bytes} · {bytes(s.memory_bytes)}{/if}
					</div>
				</div>
				<span class="chev">›</span>
			</a>
		{/each}
		</div>
	</section>
{/each}

{#if loading}<p class="muted">Načítám…</p>{/if}

<style>
	.summary { display: flex; gap: 12px; }
	.summary div { flex: 1; display: flex; flex-direction: column; align-items: center; }
	.summary b { font-family: var(--display); font-weight: 600; font-size: 38px; letter-spacing: 0.02em; text-shadow: var(--glow); color: var(--ok); }
	.top { margin: 6px 2px 0; }
	h1 { font-size: 40px; margin-top: 6px; }
	h1 em { color: var(--accent); }
	.summary .alert b { color: var(--bad); }
	h2 { font-size: 11px; font-weight: 650; text-transform: uppercase; letter-spacing: 0.16em; color: var(--muted); margin: 26px 4px 10px; }
	.group { padding: 0 0 0 16px; overflow: hidden; }
	.svc { display: flex; align-items: center; gap: 14px; color: inherit; text-decoration: none; min-height: 60px; padding: 10px 16px 10px 0; }
	.svc + .svc { border-top: 1px solid var(--hair); }
	.svc:active { opacity: 0.6; }
	.n { font-family: var(--serif); font-style: normal; letter-spacing: 0; text-transform: none; font-size: 13px; color: var(--faint); margin-left: 4px; }
	.dot { width: 9px; height: 9px; border-radius: 50%; flex: none; }
	.green { box-shadow: 0 0 0 4px color-mix(in srgb, var(--ok) 14%, transparent); }
	.green { background: var(--ok); }
	.yellow { background: #f0b04c; }
	.red { background: var(--bad); box-shadow: 0 0 0 4px color-mix(in srgb, var(--bad) 22%, transparent); }
	.info { flex: 1; min-width: 0; }
	.name { font-size: 16px; font-weight: 600; letter-spacing: -0.01em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.small { font-size: 13px; margin-top: 2px; }
	.chev { font-size: 22px; color: var(--faint); }
</style>
