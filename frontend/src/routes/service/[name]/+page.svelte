<script>
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { api, bytes, STATE_TEXT, ACTION_TEXT } from '#lib/api.js';

	let name = $derived(page.params.name);
	let info = $state(null);
	let lines = $state([]);
	let error = $state('');
	let busy = $state('');
	let confirming = $state(null);
	let message = $state('');
	let logBox = $state();

	async function load() {
		try {
			info = await api.service(name);
			error = '';
		} catch (e) {
			error = e.message;
		}
	}

	async function loadLogs() {
		try {
			lines = (await api.logs(name, 100)).lines;
			queueMicrotask(() => logBox && (logBox.scrollTop = logBox.scrollHeight));
		} catch (e) {
			error = e.message;
		}
	}

	async function run(action) {
		confirming = null;
		busy = action;
		message = '';
		try {
			const r = await api.action(name, action);
			message = `${ACTION_TEXT[action]}: hotovo (stav: ${STATE_TEXT[r.state] ?? r.state})`;
			await load();
			await loadLogs();
		} catch (e) {
			error = e.message;
		} finally {
			busy = '';
		}
	}

	onMount(() => {
		load();
		loadLogs();
		const t = setInterval(load, 10000);
		return () => clearInterval(t);
	});

	const fmt = (iso) => (iso ? new Date(iso).toLocaleString('cs-CZ') : '–');
	let running = $derived(info?.state === 'running');
</script>

<a href="/services" class="back">‹ Služby</a>
<h1>{info?.service || name}</h1>

{#if error}<div class="error">{error}</div>{/if}
{#if message}<div class="ok">{message}</div>{/if}

{#if info}
	<div class="card grid">
		<div><span class="muted">Stav</span><b class:red={!running}>{STATE_TEXT[info.state] ?? info.state}</b></div>
		<div><span class="muted">Zdraví</span><b>{info.health ?? '–'}</b></div>
		<div><span class="muted">RAM</span><b>{bytes(info.memory_bytes)}{info.memory_limit_bytes ? ` / ${bytes(info.memory_limit_bytes)}` : ''}</b></div>
		<div><span class="muted">CPU</span><b>{info.cpu_percent != null ? `${info.cpu_percent} %` : '–'}</b></div>
		<div><span class="muted">Spuštěno</span><b>{fmt(info.started_at)}</b></div>
		<div><span class="muted">Restarty</span><b>{info.restart_count}</b></div>
		<div class="wide"><span class="muted">Container</span><b class="mono">{info.name}</b></div>
	</div>

	<div class="actions">
		{#if running}
			<button class="btn" disabled={!!busy} onclick={() => (confirming = 'restart')}>{busy === 'restart' ? 'Restartuji…' : 'Restartovat'}</button>
			<button class="btn danger" disabled={!!busy || info.protected} onclick={() => (confirming = 'stop')}>{busy === 'stop' ? 'Zastavuji…' : 'Zastavit'}</button>
		{:else}
			<button class="btn" disabled={!!busy} onclick={() => run('start')}>{busy === 'start' ? 'Spouštím…' : 'Spustit'}</button>
		{/if}
	</div>
	{#if info.protected}<p class="muted small">Tenhle container drží ovládací appku v chodu, proto ho odsud nejde zastavit.</p>{/if}
{/if}

<div class="loghead">
	<h2>Posledních 100 řádků logu</h2>
	<button class="btn ghost small-btn" onclick={loadLogs}>Obnovit</button>
</div>
<pre class="logs" bind:this={logBox}>{lines.length ? lines.join('\n') : 'Žádné logy.'}</pre>

{#if confirming}
	<div class="overlay" role="presentation" onclick={() => (confirming = null)}>
		<div class="dialog card" role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.key === 'Escape' && (confirming = null)}>
			<p><b>{ACTION_TEXT[confirming]}</b> {info?.service || name}?</p>
			{#if confirming === 'stop'}<p class="muted">Služba bude nedostupná, dokud ji znovu nespustíš.</p>{/if}
			<div class="actions">
				<button class="btn ghost" onclick={() => (confirming = null)}>Zrušit</button>
				<button class="btn" class:danger={confirming === 'stop'} onclick={() => run(confirming)}>{ACTION_TEXT[confirming]}</button>
			</div>
		</div>
	</div>
{/if}

<style>
	.back { color: var(--accent); text-decoration: none; font-size: 17px; display: inline-block; padding: 8px 0; min-height: 44px; }
	.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
	.grid div { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
	.grid .wide { grid-column: span 2; }
	.grid b { font-size: 16px; overflow-wrap: anywhere; }
	.red { color: var(--bad); }
	.mono { font-family: ui-monospace, monospace; font-size: 14px !important; }
	.actions { display: flex; gap: 10px; margin: 12px 0; }
	.actions .btn { flex: 1; }
	.ok { background: #1f3d2a; border: 1px solid var(--ok); color: #b7f5c0; border-radius: var(--r); padding: 12px; margin-bottom: 12px; }
	.small { font-size: 14px; }
	.loghead { display: flex; align-items: center; justify-content: space-between; margin-top: 20px; }
	.loghead h2 { font-size: 16px; margin: 0; }
	.small-btn { min-height: 44px; font-size: 15px; }
	.logs {
		background: #010409; border: 1px solid var(--card-border); border-radius: var(--r); padding: 12px;
		font-size: 11.5px; line-height: 1.45; max-height: 60vh; overflow: auto; white-space: pre-wrap; word-break: break-all;
	}
	.overlay { position: fixed; inset: 0; background: #000a; display: flex; align-items: flex-end; padding: 16px; z-index: 10; }
	.dialog { width: 100%; max-width: 640px; margin: 0 auto calc(env(safe-area-inset-bottom) + 8px); font-size: 18px; }
</style>
