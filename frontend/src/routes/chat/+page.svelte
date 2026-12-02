<script>
	import { onDestroy, onMount, tick } from 'svelte';
	import { page } from '$app/state';
	import { replaceState } from '$app/navigation';
	import { api } from '#lib/api.js';
	import { markdown } from '#lib/markdown.js';

	const POLL_MS = 2000;
	let rooms = $state([]);
	let roomErrors = $state([]);
	let configured = $state(true);
	let loading = $state(true);
	let error = $state('');

	let chats = $state([]); // all chats across organizations (home screen)
	let picker = $state(false); // "Nový chat": room picker
	let query = $state('');
	let org = $state(''); // organization filter in the picker
	let sel = $state(null); // { building, id, name, building_name, strategy }
	let conv = $state(''); // conversation id
	let messages = $state([]);
	let runs = $state([]);
	let text = $state('');
	let sending = $state(false);

	let activeRun = $state(null); // { id, status, events, cost }
	let dev = $state(false);
	let steps = $state({}); // run id -> events (developer view of finished runs)
	let openSteps = $state({});
	let answers = $state({});
	let list = $state();
	let timer;
	onDestroy(() => clearTimeout(timer));

	const groupBy = (items) =>
		Object.entries(
			items.reduce((acc, x) => {
				(acc[x.building_name] ||= []).push(x);
				return acc;
			}, {})
		);
	const chatGroups = $derived(groupBy(chats));
	const orgs = $derived([...new Set(rooms.map((r) => r.building_name))]);
	const norm = (t) => (t || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
	const found = $derived(
		groupBy(
			rooms.filter(
				(r) => (!org || r.building_name === org) && (!query.trim() || norm(`${r.name} ${r.description}`).includes(norm(query.trim())))
			)
		)
	);
	const when = (iso) =>
		iso ? new Date(iso).toLocaleString('cs-CZ', { day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';

	function setUrl() {
		const u = new URL(location.href);
		u.search = '';
		if (sel && conv) u.searchParams.set('b', sel.building), u.searchParams.set('c', conv);
		try {
			replaceState(u, {});
		} catch {}
	}

	async function scrollDown() {
		await tick();
		list?.scrollTo({ top: list.scrollHeight, behavior: 'smooth' });
	}

	function reset(room) {
		clearTimeout(timer);
		sel = room;
		conv = '';
		messages = [];
		runs = [];
		activeRun = null;
		steps = {};
		openSteps = {};
		error = '';
	}

	// "Nový chat": a new conversation with the chosen room.
	async function startChat(r) {
		picker = false;
		reset(r);
		try {
			conv = (await api.chatNew(r.building, r.id)).id;
			setUrl();
		} catch (e) {
			error = e.message;
		}
	}

	async function openChat(c) {
		const r = rooms.find((x) => x.building === c.building && x.id === c.room_id) || {
			building: c.building, id: c.room_id, name: c.room_name, building_name: c.building_name
		};
		reset(r);
		try {
			await openConv(c.id);
		} catch (e) {
			error = e.message;
		}
	}

	async function home() {
		reset(null);
		setUrl();
		await loadChats();
	}

	async function loadChats() {
		try {
			const d = await api.chatAll();
			chats = d.conversations;
			roomErrors = [...new Set([...roomErrors, ...d.errors])];
		} catch (e) {
			error = e.message;
		}
	}

	async function openConv(id) {
		conv = id;
		setUrl();
		await loadConv();
		const running = runs.find((r) => r.active);
		if (running) watch(running.id);
	}

	async function loadConv() {
		const data = await api.chatConversation(sel.building, conv);
		messages = data.messages.filter((m) => m.role === 'user' || m.role === 'assistant');
		runs = data.runs;
		if (dev) for (const r of runs) if (!steps[r.id] && !r.active) loadSteps(r.id);
		scrollDown();
	}

	async function send() {
		const t = text.trim();
		if (!t || sending || activeRun) return;
		sending = true;
		error = '';
		try {
			if (!conv) conv = (await api.chatNew(sel.building, sel.id)).id;
			messages = [...messages, { id: 'local', role: 'user', content: t, run_id: null }];
			text = '';
			scrollDown();
			const { run_id } = await api.chatSend(sel.building, conv, t);
			watch(run_id);
		} catch (e) {
			error = e.message;
		} finally {
			sending = false;
		}
	}

	function watch(runId) {
		clearTimeout(timer);
		activeRun = { id: runId, status: 'running', events: [] };
		const poll = async () => {
			try {
				const d = await api.chatRun(sel.building, runId);
				activeRun = { id: runId, status: d.run.status, events: d.events, cost: d.run.cost_usd, active: d.active };
				if (d.active || d.run.status === 'running' || d.run.status === 'queued') {
					timer = setTimeout(poll, POLL_MS);
					return;
				}
				steps = { ...steps, [runId]: d.events };
				activeRun = null;
				await loadConv();
			} catch (e) {
				error = e.message;
				timer = setTimeout(poll, POLL_MS * 3);
			}
		};
		poll();
	}

	async function loadSteps(runId) {
		try {
			const d = await api.chatRun(sel.building, runId);
			steps = { ...steps, [runId]: d.events };
		} catch {}
	}

	function toggleDev() {
		dev = !dev;
		try {
			localStorage.setItem('chat-dev', dev ? '1' : '');
		} catch {}
		if (dev) for (const r of runs) if (!steps[r.id] && !r.active) loadSteps(r.id);
	}

	// Pending approvals and questions of the running run.
	const pending = $derived.by(() => {
		const ev = activeRun?.events || [];
		const done = new Set(ev.filter((e) => e.type === 'approval_resolved' || e.type === 'question_answered')
			.map((e) => e.data.approval_id || e.data.question_id));
		const tools = Object.fromEntries(ev.filter((e) => e.type === 'tool_call').map((e) => [e.data.call_id, e]));
		return ev
			.filter((e) => (e.type === 'approval_required' || e.type === 'question_asked') && !done.has(e.data.approval_id || e.data.question_id))
			.map((e) => ({ ...e, tool: tools[e.data.call_id] }));
	});

	async function approve(p, ok) {
		try {
			await api.chatApprove(sel.building, activeRun.id, p.data.approval_id, ok);
		} catch (e) {
			error = e.message;
		}
	}
	async function answer(p, value) {
		try {
			await api.chatAnswer(sel.building, activeRun.id, p.data.question_id, value);
			answers = { ...answers, [p.data.question_id]: '' };
		} catch (e) {
			error = e.message;
		}
	}

	// The latest step of a running run, for the plain view ("Lovec leadů: company_leads").
	const progress = $derived.by(() => {
		const ev = activeRun?.events || [];
		for (let i = ev.length - 1; i >= 0; i--) {
			const e = ev[i];
			if (e.type === 'tool_call') return `${e.agent_name || 'Agent'}: ${toolLabel(e.data.tool)}`;
			if (e.type === 'agent_started') return `${e.agent_name || 'Agent'} začal pracovat`;
		}
		return 'Přemýšlí…';
	});
	const toolLabel = (t) => (t === 'delegate' ? 'předává úkol' : t);

	// Developer view: nesting by the span tree (who delegated to whom).
	function rows(events) {
		const depth = {};
		const out = [];
		for (const e of events || []) {
			const d = e.data || {};
			if (e.type === 'agent_started') depth[d.span] = d.parent_span && d.parent_span !== 'None' ? (depth[d.parent_span] ?? 0) + 1 : 0;
			const lvl = depth[d.span] ?? 0;
			const who = e.agent_name || '';
			switch (e.type) {
				case 'run_started':
					out.push({ lvl: 0, kind: 'meta', head: `Start · strategie ${d.strategy}` });
					break;
				case 'agent_started':
					out.push({ lvl, kind: 'agent', head: `▶ ${who}`, sub: d.model, body: lvl ? d.task : '' });
					break;
				case 'llm_call':
					out.push({ lvl, kind: 'meta', head: `${who} · krok ${d.step}`, sub: `${d.input_tokens}+${d.output_tokens} tokenů · $${(+d.cost_usd || 0).toFixed(4)}` });
					break;
				case 'agent_message':
					if (d.text) out.push({ lvl, kind: 'text', head: who, body: d.text });
					break;
				case 'tool_call':
					out.push({ lvl, kind: 'tool', head: `🔧 ${who} → ${d.tool}`, body: typeof d.arguments === 'string' ? d.arguments : JSON.stringify(d.arguments, null, 1) });
					break;
				case 'tool_result':
					out.push({ lvl, kind: d.is_error ? 'err' : 'result', head: `↳ ${d.tool}${d.is_error ? ' – chyba' : ''}`, body: d.content });
					break;
				case 'approval_required':
					out.push({ lvl, kind: 'meta', head: `⏸ ${who} čeká na schválení` });
					break;
				case 'approval_resolved':
					out.push({ lvl, kind: 'meta', head: d.approved ? '✓ schváleno' : '✗ zamítnuto' });
					break;
				case 'question_asked':
					out.push({ lvl, kind: 'meta', head: `? ${who} se ptá`, body: d.question });
					break;
				case 'agent_finished':
					out.push({ lvl, kind: 'agent', head: `■ ${who} hotovo` });
					break;
				case 'notice':
					out.push({ lvl, kind: 'meta', head: 'Upozornění', body: d.text || d.message });
					break;
				case 'run_finished':
					out.push({ lvl: 0, kind: 'meta', head: `Konec · ${d.status}`, sub: `${(+d.input_tokens || 0) + (+d.output_tokens || 0)} tokenů · $${(+d.cost_usd || 0).toFixed(4)}` });
					break;
			}
		}
		return out;
	}

	onMount(async () => {
		try {
			dev = localStorage.getItem('chat-dev') === '1';
		} catch {}
		try {
			const d = await api.chatRooms();
			rooms = d.rooms;
			roomErrors = d.errors;
			configured = d.configured;
			if (configured) await loadChats();
			const q = page.url.searchParams;
			const c = chats.find((x) => x.building === q.get('b') && x.id === q.get('c'));
			if (c) await openChat(c);
		} catch (e) {
			error = e.message;
		} finally {
			loading = false;
		}
	});
</script>

{#if !sel}
	<div class="top">
		<h1>Chat</h1>
		{#if configured && rooms.length}<button class="pill on" onclick={() => { picker = true; query = ''; }}>+ Nový chat</button>{/if}
	</div>
	{#if error}<div class="error">{error}</div>{/if}
	{#if loading}
		<p class="muted">Načítám…</p>
	{:else if !configured}
		<div class="card">Chat není nastavený: v <code>stacks/control/.env</code> chybí <code>AGENT_STUDIO_TOKENS</code>.</div>
	{:else}
		{#each roomErrors as e}<div class="error">{e}</div>{/each}
		{#if !chats.length}
			<p class="muted empty">Zatím žádný chat. Klepni na <strong>+ Nový chat</strong> a vyber pokoj.</p>
		{/if}
		{#each chatGroups as [building, items]}
			<h2 class="group">{building}</h2>
			{#each items as c (c.building + c.id)}
				<button class="card room" onclick={() => openChat(c)}>
					<span class="line"><strong>{c.title || c.room_name}</strong><small class="muted">{when(c.updated_at)}</small></span>
					{#if c.title}<span class="muted">{c.room_name}</span>{/if}
				</button>
			{/each}
		{/each}
	{/if}

	{#if picker}
		<div class="overlay" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) picker = false; }}>
			<div class="sheet" role="dialog" aria-label="Nový chat">
				<div class="line"><strong>Nový chat – vyber pokoj</strong><button class="icon" aria-label="Zavřít" onclick={() => (picker = false)}>×</button></div>
				<!-- svelte-ignore a11y_autofocus -->
				<input class="search" type="search" bind:value={query} placeholder="Hledat pokoj…" autofocus />
				{#if orgs.length > 1}
					<div class="chips">
						<button class="pill" class:on={!org} onclick={() => (org = '')}>Vše</button>
						{#each orgs as o}<button class="pill" class:on={org === o} onclick={() => (org = o)}>{o}</button>{/each}
					</div>
				{/if}
				<div class="results">
					{#each found as [building, list]}
						<h2 class="group">{building}</h2>
						{#each list as r (r.building + r.id)}
							<button class="card room" onclick={() => startChat(r)}>
								<strong>{r.name}</strong>
								{#if r.description}<span class="muted">{r.description}</span>{/if}
								{#if r.strategy === 'manager'}<span class="badge">tým · {r.agents} agentů</span>{/if}
							</button>
						{/each}
					{:else}
						<p class="muted">Nic nenalezeno.</p>
					{/each}
				</div>
			</div>
		</div>
	{/if}
{:else}
	<div class="chat">
		<header>
			<button class="icon" aria-label="Zpět na chaty" onclick={home}>‹</button>
			<div class="title">
				<strong>{sel.name}</strong>
				<span class="muted">{sel.building_name}</span>
			</div>
			<button class="pill" class:on={dev} onclick={toggleDev} title="Zobrazit jednotlivé kroky agentů">Vývojář</button>
		</header>
		<div class="messages" bind:this={list}>
			{#if !messages.length && !activeRun}
				<p class="muted empty">Napiš agentovi, co potřebuješ.{#if sel.strategy === 'manager'} Úkol převezme manažer a rozdělí ho týmu.{/if}</p>
			{/if}
			{#each messages as m (m.id)}
				<div class="msg {m.role}">
					{#if m.role === 'user'}{m.content}{:else}{@html markdown(m.content)}{/if}
				</div>
				{#if dev && m.role === 'assistant' && m.run_id}
					<button class="steps-toggle" onclick={() => { openSteps = { ...openSteps, [m.run_id]: !openSteps[m.run_id] }; if (!steps[m.run_id]) loadSteps(m.run_id); }}>
						{openSteps[m.run_id] ? '▾' : '▸'} Kroky ({rows(steps[m.run_id]).length})
					</button>
					{#if openSteps[m.run_id]}
						<div class="steps">
							{#each rows(steps[m.run_id]) as s}
								<div class="step {s.kind}" style="--lvl:{s.lvl}">
									<div class="head">{s.head}{#if s.sub}<small> · {s.sub}</small>{/if}</div>
									{#if s.body}<pre>{s.body}</pre>{/if}
								</div>
							{/each}
						</div>
					{/if}
				{/if}
			{/each}

			{#if activeRun}
				<div class="msg assistant working">
					<span class="dot"></span>{progress}
					{#if activeRun.cost}<small class="muted"> · ${(+activeRun.cost).toFixed(4)}</small>{/if}
					<button class="link" onclick={() => api.chatCancel(sel.building, activeRun.id)}>Zastavit</button>
				</div>
				{#each pending as p}
					<div class="card ask">
						{#if p.type === 'approval_required'}
							<div><strong>{p.agent_name}</strong> chce použít <code>{p.tool?.data.tool}</code> – schválit?</div>
							{#if p.tool}<pre>{typeof p.tool.data.arguments === 'string' ? p.tool.data.arguments : JSON.stringify(p.tool.data.arguments, null, 1)}</pre>{/if}
							<div class="row">
								<button class="btn" onclick={() => approve(p, true)}>Schválit</button>
								<button class="btn ghost" onclick={() => approve(p, false)}>Zamítnout</button>
							</div>
						{:else}
							<div><strong>{p.agent_name}</strong> se ptá: {p.data.question}</div>
							{#if p.data.options?.length}
								<div class="row">{#each p.data.options as o}<button class="btn ghost" onclick={() => answer(p, o)}>{o}</button>{/each}</div>
							{:else}
								<div class="row">
									<input bind:value={answers[p.data.question_id]} placeholder="Odpověď" />
									<button class="btn" onclick={() => answer(p, answers[p.data.question_id] || '')}>Odeslat</button>
								</div>
							{/if}
						{/if}
					</div>
				{/each}
				{#if dev}
					<div class="steps live">
						{#each rows(activeRun.events) as s}
							<div class="step {s.kind}" style="--lvl:{s.lvl}">
								<div class="head">{s.head}{#if s.sub}<small> · {s.sub}</small>{/if}</div>
								{#if s.body}<pre>{s.body}</pre>{/if}
							</div>
						{/each}
					</div>
				{/if}
			{/if}
			{#if error}<div class="error">{error}</div>{/if}
		</div>

		<form class="composer" onsubmit={(e) => { e.preventDefault(); send(); }}>
			<textarea
				bind:value={text}
				rows="1"
				placeholder={activeRun ? 'Agent pracuje…' : 'Napiš zprávu'}
				disabled={!!activeRun}
				onkeydown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !matchMedia('(pointer: coarse)').matches) { e.preventDefault(); send(); } }}
			></textarea>
			<button class="send" disabled={!text.trim() || sending || !!activeRun} aria-label="Odeslat">➤</button>
		</form>
	</div>
{/if}

<style>
	.muted { color: var(--muted); }
	.top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
	.line { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
	.line small { flex-shrink: 0; }
	.overlay { position: fixed; inset: 0; z-index: 50; background: rgb(0 0 0 / 0.35); display: flex; align-items: flex-end; justify-content: center; }
	.sheet { width: 100%; max-width: 640px; max-height: 88dvh; display: flex; flex-direction: column; gap: 10px; background: var(--sheet); border-radius: 22px 22px 0 0; padding: 16px 16px calc(16px + env(safe-area-inset-bottom)); }
	.search { border-radius: var(--r); border: 1px solid var(--glass-border); background: var(--field); color: var(--text); padding: 12px 14px; font: inherit; font-size: 16px; }
	.chips { display: flex; gap: 6px; overflow-x: auto; padding-bottom: 2px; }
	.chips .pill { white-space: nowrap; }
	.results { overflow-y: auto; }
	.error { background: rgb(229 72 77 / 0.12); color: var(--bad); border-radius: var(--r); padding: 10px 12px; margin: 8px 0; }
	h2.group { font-size: 13px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); margin: 18px 4px 8px; }
	.room { display: flex; flex-direction: column; gap: 4px; width: 100%; text-align: left; font: inherit; }
	.room .muted { font-size: 13px; line-height: 1.35; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
	.badge { align-self: flex-start; font-size: 12px; padding: 2px 8px; border-radius: var(--r); background: var(--accent-soft); color: var(--accent); }

	.chat { display: flex; flex-direction: column; height: calc(100dvh - var(--nav-h, 0px) - 24px); }
	header { display: flex; align-items: center; gap: 8px; padding: 4px 0 8px; }
	header .title { flex: 1; display: flex; flex-direction: column; min-width: 0; }
	header .title strong { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
	header .title .muted { font-size: 12px; }
	.icon { width: 40px; height: 40px; border-radius: var(--r); border: 0; background: var(--plate); color: var(--text); font-size: 26px; line-height: 1; }
	.pill { border: 1px solid var(--glass-border); background: var(--plate); color: var(--text); border-radius: var(--r); padding: 8px 14px; font: inherit; font-size: 14px; }
	.pill.on { background: var(--accent); color: var(--on-accent); border-color: var(--accent); }
	.pill:disabled { opacity: 0.5; }

	.messages { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; padding: 4px 2px 12px; }
	.empty { text-align: center; margin-top: 30%; padding: 0 20px; }
	.msg { max-width: 92%; padding: 10px 14px; border-radius: var(--r); line-height: 1.45; overflow-wrap: anywhere; }
	.msg.user { align-self: flex-end; background: var(--accent); color: var(--on-accent); border-bottom-right-radius: 6px; white-space: pre-wrap; }
	.msg.assistant { align-self: flex-start; background: var(--glass); border: 1px solid var(--glass-border); border-bottom-left-radius: 6px; backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); }
	.msg :global(p) { margin: 0 0 8px; }
	.msg :global(p:last-child) { margin-bottom: 0; }
	.msg :global(h3), .msg :global(h4), .msg :global(h5), .msg :global(h6) { margin: 6px 0; font-size: 16px; }
	.msg :global(ul), .msg :global(ol) { margin: 4px 0 8px; padding-left: 20px; }
	.msg :global(a) { color: var(--accent); }
	.msg :global(code) { font-size: 13px; background: var(--plate); padding: 1px 5px; border-radius: 6px; }
	.msg :global(pre) { overflow-x: auto; background: var(--plate); padding: 8px; border-radius: 10px; }
	.msg :global(.table) { overflow-x: auto; margin: 6px 0; }
	.msg :global(table) { border-collapse: collapse; font-size: 13px; }
	.msg :global(th), .msg :global(td) { border: 1px solid var(--glass-border); padding: 4px 6px; text-align: left; vertical-align: top; }
	.working { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
	.dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent); animation: pulse 1s infinite alternate; }
	@keyframes pulse { from { opacity: 0.3; } to { opacity: 1; } }
	.link { border: 0; background: none; color: var(--bad); font: inherit; font-size: 13px; padding: 0 0 0 6px; }
	.ask .row { display: flex; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
	.ask .btn { min-height: 42px; font-size: 15px; }
	.ask input { flex: 1; min-width: 0; border-radius: var(--r); border: 1px solid var(--glass-border); background: var(--field); color: var(--text); padding: 8px 10px; font: inherit; }
	.ask pre { font-size: 12px; white-space: pre-wrap; max-height: 160px; overflow: auto; background: var(--plate); padding: 8px; border-radius: 10px; }
	:global(.btn.ghost) { background: var(--plate); color: var(--text); }

	.steps-toggle { align-self: flex-start; border: 0; background: none; color: var(--muted); font: inherit; font-size: 13px; padding: 0 4px; margin-top: -4px; }
	.steps { display: flex; flex-direction: column; gap: 4px; font-size: 12px; }
	.step { margin-left: calc(var(--lvl) * 14px); border-left: 2px solid var(--glass-border); padding: 4px 8px; border-radius: 0 8px 8px 0; background: var(--plate); }
	.step.agent { border-left-color: var(--accent); font-weight: 600; }
	.step.tool { border-left-color: #a78bfa; }
	.step.result { border-left-color: var(--ok); }
	.step.err { border-left-color: var(--bad); }
	.step.text { border-left-color: var(--muted); }
	.step .head small { color: var(--muted); font-weight: 400; }
	.step pre { margin: 4px 0 0; white-space: pre-wrap; overflow-wrap: anywhere; max-height: 140px; overflow-y: auto; font-size: 11.5px; color: var(--muted); }

	.composer { display: flex; gap: 8px; align-items: flex-end; padding-top: 8px; }
	.composer textarea { flex: 1; resize: none; max-height: 140px; min-height: 46px; border-radius: var(--r); border: 1px solid var(--glass-border); background: var(--field); color: var(--text); padding: 12px 14px; font: inherit; font-size: 16px; field-sizing: content; }
	.send { width: 46px; height: 46px; border-radius: 50%; border: 0; background: var(--accent); color: var(--on-accent); font-size: 18px; }
	.send:disabled { opacity: 0.4; }
</style>
