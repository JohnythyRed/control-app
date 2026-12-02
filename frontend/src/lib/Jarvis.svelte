<script>
	// Jarvis pop-up: floating button on every screen (admins only) -> panel with chat, microphone and spoken answers.
	// Text goes through the normal chat API (building "jarvis", room "Jarvis"), so the same conversation is also
	// in the Chat tab and in Agent Studio. Audio: /api/jarvis/stt and /api/jarvis/tts (voice bridge, OpenAI via LiteLLM).
	//
	// Player: ONE audio at a time. An answer is split into sentences; the first one plays as soon as it is ready while
	// the rest is prepared. Speaker button of a message: 1st click play, 2nd stop, 3rd play again from the start.
	// Conversation mode: the microphone is switched on once; speech is cut by silence, sent, answered, and listening
	// resumes. The mic is muted while Jarvis thinks or speaks (so it does not hear itself). Auto-off after 3 min of silence.
	import { onDestroy, tick } from 'svelte';
	import { api } from '#lib/api.js';
	import { markdown } from '#lib/markdown.js';

	const B = 'jarvis';
	const POLL_MS = 900;
	const IDLE_OFF_MS = 3 * 60 * 1000;
	const today = () => new Date().toISOString().slice(0, 10);
	const store = {
		get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
		set: (k, v) => { try { localStorage.setItem(k, v); } catch {} }
	};

	let open = $state(false);
	let roomId = $state(null);
	let conv = $state(null);
	let messages = $state([]);
	let text = $state('');
	let busy = $state(false);
	let status = $state('');
	let error = $state('');
	let pending = $state([]); // approvals waiting in the running run
	let runId = $state(null);
	let speakOn = $state(store.get('jarvis.speak', '1') === '1');
	let listEl = $state(null);
	let timer = null;

	// ------------------------------------------------------------------ init / chat
	async function init() {
		error = '';
		try {
			if (!roomId) {
				const r = await api.chatRooms();
				const room = (r.rooms || []).find((x) => x.building === B && x.name === 'Jarvis');
				if (!room) throw new Error('Pokoj Jarvis v Agent Studiu nenalezen');
				roomId = room.id;
			}
			const saved = JSON.parse(store.get('jarvis.conv', '{}'));
			if (saved.day === today() && saved.id) conv = saved.id;
			else {
				conv = (await api.chatNew(B, roomId)).id;
				store.set('jarvis.conv', JSON.stringify({ day: today(), id: conv }));
			}
			await load();
		} catch (e) {
			error = e.message;
		}
	}

	async function load() {
		const d = await api.chatConversation(B, conv);
		messages = (d.messages || []).filter((m) => m.role === 'user' || m.role === 'assistant');
		const active = (d.runs || []).find((r) => r.active);
		if (active && !runId) watch(active.id);
		await scrollDown();
	}

	async function scrollDown() {
		await tick();
		if (listEl) listEl.scrollTo({ top: listEl.scrollHeight, behavior: 'smooth' });
	}

	function toggle() {
		unlock();
		open = !open;
		if (open && !conv) init();
		if (open) scrollDown();
		if (!open) { stopTalk(); stopAudio(); }
	}

	async function send(t = text) {
		t = t.trim();
		if (!t || busy) return;
		text = '';
		busy = true;
		error = '';
		stopAudio();
		messages = [...messages, { id: 'local-' + Date.now(), role: 'user', content: t }];
		await scrollDown();
		try {
			const { run_id } = await api.chatSend(B, conv, t);
			watch(run_id);
		} catch (e) {
			error = e.message;
			busy = false;
			afterAnswer();
		}
	}

	function watch(id) {
		runId = id;
		busy = true;
		status = 'Přemýšlím…';
		const poll = async () => {
			try {
				const d = await api.chatRun(B, id);
				const ev = d.events || [];
				const done = new Set(ev.filter((e) => e.type === 'approval_resolved').map((e) => e.data.approval_id));
				pending = ev.filter((e) => e.type === 'approval_required' && !done.has(e.data.approval_id));
				const last = [...ev].reverse().find((e) => e.type === 'tool_call');
				status = pending.length ? 'Čekám na tvoje schválení' : last ? `Pracuji: ${toolLabel(last.data.tool)}` : 'Přemýšlím…';
				if (d.active || ['queued', 'running'].includes(d.run.status)) {
					timer = setTimeout(poll, POLL_MS);
					return;
				}
				busy = false;
				status = '';
				pending = [];
				runId = null;
				await load();
				const answer = [...messages].reverse().find((m) => m.role === 'assistant' && m.run_id === id);
				if (d.run.status !== 'completed') error = d.run.error || `Úloha skončila: ${d.run.status}`;
				if (answer && speakOn && d.run.status === 'completed') play(answer, true);
				else afterAnswer();
			} catch (e) {
				timer = setTimeout(poll, POLL_MS * 3);
			}
		};
		poll();
	}

	function toolLabel(t = '') {
		if (t.startsWith('mcp_homelab_admin_')) return 'správa homelabu';
		if (t.startsWith('mcp_homelab_media') || t.startsWith('mcp_homelab_downloads') || t.includes('jellyfin')) return 'filmy a seriály';
		if (t.startsWith('mcp_homelab_')) return 'homelab';
		if (t.startsWith('mcp_pc_') || t.startsWith('api_pc_agent')) return 'herní PC';
		if (t.startsWith('api_belmondo')) return 'Belmondo';
		if (t === 'web_search' || t === 'fetch_url') return 'hledám na webu';
		if (t === 'delegate' || t === 'delegate_to_room') return 'předávám úkol týmu';
		if (t.startsWith('memory')) return 'paměť';
		return t;
	}

	async function decide(p, ok) {
		try {
			await api.chatApprove(B, runId, p.data.approval_id, ok);
			pending = pending.filter((x) => x !== p);
		} catch (e) {
			error = e.message;
		}
	}

	// ------------------------------------------------------------------ player (one sound at a time)
	// player.msg = id of the message, state: idle | loading | playing | stopped
	let player = $state({ msg: null, state: 'idle' });
	const cache = new Map(); // message id -> Promise<Blob>[] (one per sentence), reused for "play again"
	// one <audio> for everything, unlocked by the tap that opens the panel (phones block sound not started by a tap)
	let audioEl = null;
	const SILENCE = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=';
	function unlock() {
		if (audioEl) return;
		audioEl = new Audio();
		audioEl.src = SILENCE;
		audioEl.play().catch(() => {});
	}
	let session = 0; // bumps on every stop/start: late audio of an old session is ignored

	function sentences(md) {
		const plain = md.replace(/```[\s\S]*?```/g, ' ').replace(/[*_#>`|]+/g, '').replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
			.replace(/\s+/g, ' ').trim().slice(0, 1400);
		const parts = plain.match(/[^.!?…]+[.!?…]+["“”)]*\s*|[^.!?…]+$/g) || [plain];
		// first chunk short (fast start), the rest grouped to ~240 chars
		const out = [];
		for (const s of parts.map((p) => p.trim()).filter(Boolean)) {
			const lastC = out[out.length - 1];
			if (out.length > 1 && lastC.length + s.length < 240) out[out.length - 1] = lastC + ' ' + s;
			else out.push(s);
		}
		return out;
	}

	function tts(chunk) {
		return fetch('/api/jarvis/tts', {
			method: 'POST', credentials: 'same-origin',
			headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: chunk })
		}).then((r) => (r.ok ? r.blob() : Promise.reject(new Error(`Hlas: chyba ${r.status}`))));
	}

	function onSpeaker(m) {
		unlock();
		if (player.msg === m.id && (player.state === 'playing' || player.state === 'loading')) return stopAudio();
		play(m, false); // not playing (stopped / other message): start from the beginning
	}

	async function play(m, auto) {
		stopAudio();
		const my = ++session;
		player = { msg: m.id, state: 'loading' };
		if (!cache.has(m.id)) {
			const chunks = sentences(m.content);
			// start all requests now, in order: the first sentence is ready first and plays while the rest arrives
			cache.set(m.id, chunks.map((c) => tts(c)));
		}
		const parts = cache.get(m.id);
		try {
			for (const p of parts) {
				const blob = await p;
				if (my !== session) return;
				const url = URL.createObjectURL(blob);
				unlock();
				audioEl.src = url;
				player = { msg: m.id, state: 'playing' };
				await new Promise((resolve, reject) => {
					audioEl.onended = resolve;
					audioEl.onerror = () => reject(new Error('Zvuk nejde přehrát'));
					audioEl.play().catch(reject);
				});
				audioEl.onended = audioEl.onerror = null;
				URL.revokeObjectURL(url);
				if (my !== session) return;
			}
			player = { msg: m.id, state: 'stopped' };
		} catch (e) {
			cache.delete(m.id);
			if (my === session) { player = { msg: m.id, state: 'stopped' }; error = e.message; }
		}
		if (my === session && auto) afterAnswer();
	}

	function stopAudio() {
		session++;
		if (audioEl) { audioEl.onended = audioEl.onerror = null; audioEl.pause(); }
		if (player.state === 'playing' || player.state === 'loading') player = { msg: player.msg, state: 'stopped' };
	}

	function setSpeak(v) {
		speakOn = v;
		store.set('jarvis.speak', v ? '1' : '0');
		if (!v) stopAudio();
	}

	// ------------------------------------------------------------------ conversation mode
	let talk = $state(false); // conversation mode on
	let hearing = $state(false); // somebody is speaking right now
	let level = $state(0);
	let mic = null; // { stream, ctx, an, buf, rec, chunks, meter }
	let lastSpeech = 0;

	async function toggleTalk() {
		if (talk) return stopTalk();
		error = '';
		stopAudio();
		try {
			const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
			const ctx = new AudioContext();
			const an = ctx.createAnalyser();
			an.fftSize = 1024;
			ctx.createMediaStreamSource(stream).connect(an);
			mic = { stream, ctx, an, buf: new Uint8Array(an.fftSize), rec: null, chunks: [], started: 0, speechAt: 0, silentAt: 0 };
			talk = true;
			lastSpeech = Date.now();
			mic.meter = setInterval(tickMic, 80);
			newRecorder();
		} catch (e) {
			error = 'Mikrofon: ' + e.message;
		}
	}

	function newRecorder() {
		if (!mic) return;
		const type = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg'].find((t) => MediaRecorder.isTypeSupported?.(t)) || '';
		const rec = new MediaRecorder(mic.stream, type ? { mimeType: type } : undefined);
		mic.rec = rec;
		mic.chunks = [];
		mic.started = Date.now();
		mic.speechAt = 0;
		mic.silentAt = 0;
		rec.ondataavailable = (e) => e.data.size && mic?.chunks.push(e.data);
		rec.start(250);
	}

	// Muted while Jarvis thinks or speaks; otherwise: speech -> keep recording, 1.2 s of silence after speech -> send.
	function tickMic() {
		if (!mic) return;
		mic.an.getByteTimeDomainData(mic.buf);
		let peak = 0;
		for (const v of mic.buf) peak = Math.max(peak, Math.abs(v - 128));
		level = Math.min(1, peak / 50);
		const now = Date.now();
		const jarvisBusy = busy || player.state === 'playing' || player.state === 'loading' || status === 'Přepisuji řeč…';
		if (jarvisBusy) {
			// never record while Jarvis thinks or speaks (a recording is cut and restarted, never trimmed:
			// a webm file without its first chunk cannot be decoded)
			hearing = false;
			if (mic.rec?.state === 'recording' && !mic.speechAt) { mic.rec.onstop = null; mic.rec.stop(); }
			return;
		}
		if (!mic.rec || mic.rec.state === 'inactive') newRecorder(); // listening again after an answer
		const loud = peak > 9;
		if (loud) {
			if (!mic.speechAt) mic.speechAt = now;
			mic.silentAt = 0;
			hearing = true;
			lastSpeech = now;
		} else if (mic.speechAt) {
			mic.silentAt ||= now;
			if (now - mic.silentAt > 1200 && now - mic.speechAt > 500) return finishUtterance();
		}
		// nobody spoke for 15 s: start a fresh recording so the file stays small
		if (!mic.speechAt && now - mic.started > 15000) { mic.rec.onstop = null; mic.rec.stop(); newRecorder(); }
		if (now - lastSpeech > IDLE_OFF_MS) { stopTalk(); status = 'Rozhovor ukončen (3 min ticha)'; }
	}

	function finishUtterance() {
		const rec = mic.rec;
		hearing = false;
		rec.onstop = async () => {
			const blob = new Blob(mic?.chunks || [], { type: rec.mimeType || 'audio/webm' });
			if (blob.size < 3000) return; // too short – tickMic starts a new recording
			status = 'Přepisuji řeč…';
			try {
				const r = await fetch('/api/jarvis/stt', {
					method: 'POST', credentials: 'same-origin',
					headers: { 'Content-Type': blob.type.split(';')[0] }, body: blob
				});
				const d = await r.json();
				if (!r.ok) throw new Error(d.detail || `Přepis: chyba ${r.status}`);
				status = '';
				const said = (d.text || '').trim();
				if (said.length > 1) send(said);
			} catch (e) {
				status = '';
				error = e.message;
			}
		};
		rec.stop();
	}

	function afterAnswer() {
		lastSpeech = Date.now(); // tickMic restarts the recording once Jarvis is quiet
	}

	function stopTalk() {
		talk = false;
		hearing = false;
		level = 0;
		if (!mic) return;
		clearInterval(mic.meter);
		if (mic.rec && mic.rec.state !== 'inactive') { mic.rec.onstop = null; mic.rec.stop(); }
		mic.stream.getTracks().forEach((t) => t.stop());
		mic.ctx.close();
		mic = null;
	}

	// ------------------------------------------------------------------ opening animation: grows out of the button
	function reveal(node, { duration = 360 } = {}) {
		const r = node.getBoundingClientRect();
		const cx = innerWidth - 44 - r.left, cy = r.height + 70;
		const max = Math.hypot(Math.max(cx, r.width - cx), Math.max(cy, r.height)) + 40;
		return {
			duration,
			css: (t) => {
				const e = 1 - Math.pow(1 - t, 3);
				return `clip-path: circle(${e * max}px at ${cx}px ${cy}px); opacity: ${Math.min(1, t * 2.2)}; transform: translateY(${(1 - e) * 14}px);`;
			}
		};
	}

	let talkLabel = $derived(!talk ? '' : busy ? 'Jarvis přemýšlí…' : player.state === 'playing' || player.state === 'loading' ? 'Jarvis mluví…' : hearing ? 'Slyším tě…' : 'Poslouchám…');

	onDestroy(() => {
		clearTimeout(timer);
		stopAudio();
		stopTalk();
	});
</script>

<button class="fab" class:open class:busy class:talk onclick={toggle} aria-label={open ? 'Zavřít Jarvise' : 'Otevřít Jarvise'}>
	<span class="core"></span>
</button>

{#if open}
	<section class="panel" role="dialog" aria-label="Jarvis" transition:reveal>
		<header>
			<span class="dot" class:busy class:talk></span>
			<b>Jarvis</b>
			<span class="st">{talkLabel || status || (busy ? 'Pracuji…' : 'Připraven')}</span>
			<button class="icon" title={speakOn ? 'Odpovědi nahlas: zapnuto' : 'Odpovědi nahlas: vypnuto'} onclick={() => setSpeak(!speakOn)}>
				<svg viewBox="0 0 24 24"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" />{#if speakOn}<path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11" />{:else}<path d="M16 9.5l5 5M21 9.5l-5 5" />{/if}</svg>
			</button>
			<button class="icon" title="Nový rozhovor" onclick={async () => { stopAudio(); store.set('jarvis.conv', '{}'); conv = null; messages = []; cache.clear(); await init(); }}>
				<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" /></svg>
			</button>
			<button class="icon" title="Zavřít" onclick={toggle}><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18" /></svg></button>
		</header>

		<div class="msgs" bind:this={listEl}>
			{#if !messages.length && !error}
				<p class="hint">Napiš, nebo zapni rozhovor mikrofonem a mluv – Jarvis pozná, kdy domluvíš. Např. „Běží všechny služby?“,
					„Jaký je stav herního PC?“, „Najdi cenu sluchátek na Alze“.</p>
			{/if}
			{#each messages as m (m.id)}
				<div class="msg {m.role}">
					{#if m.role === 'assistant'}
						<div class="md">{@html markdown(m.content)}</div>
						<button class="say" class:on={player.msg === m.id && player.state !== 'stopped' && player.state !== 'idle'}
							title={player.msg === m.id && player.state === 'playing' ? 'Zastavit' : 'Přečíst nahlas'} onclick={() => onSpeaker(m)}>
							{#if player.msg === m.id && player.state === 'loading'}
								<span class="spin"></span>
							{:else if player.msg === m.id && player.state === 'playing'}
								<svg viewBox="0 0 24 24"><rect x="7" y="7" width="10" height="10" rx="1.5" /></svg>
							{:else}
								<svg viewBox="0 0 24 24"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4zM15.5 9a4 4 0 0 1 0 6" /></svg>
							{/if}
						</button>
					{:else}
						{m.content}
					{/if}
				</div>
			{/each}
			{#each pending as p}
				<div class="approval">
					<b>Jarvis chce provést rizikovou akci</b>
					<code>{p.data.tool}</code>
					<pre>{JSON.stringify(p.data.arguments ?? p.data.args ?? {}, null, 1).slice(0, 400)}</pre>
					<div class="row">
						<button class="ok" onclick={() => decide(p, true)}>Schválit</button>
						<button class="no" onclick={() => decide(p, false)}>Zamítnout</button>
					</div>
				</div>
			{/each}
			{#if busy}<div class="typing"><i></i><i></i><i></i></div>{/if}
			{#if error}<p class="err">{error}</p>{/if}
		</div>

		<form onsubmit={(e) => { e.preventDefault(); send(); }}>
			<button type="button" class="mic" class:on={talk} class:hearing style="--lv:{level}" onclick={toggleTalk}
				aria-label={talk ? 'Ukončit rozhovor' : 'Zapnout rozhovor (mikrofon)'} title={talk ? 'Ukončit rozhovor' : 'Zapnout rozhovor'}>
				<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" /></svg>
			</button>
			<input bind:value={text} placeholder={talk ? 'Rozhovor běží – mluv, nebo piš' : 'Napiš Jarvisovi…'} />
			<button type="submit" class="send" disabled={!text.trim() || busy} aria-label="Odeslat">
				<svg viewBox="0 0 24 24"><path d="M4 12l15-7-5 15-2.5-6.5z" /></svg>
			</button>
		</form>
	</section>
{/if}

<style>
	.fab {
		position: fixed; right: 16px; bottom: calc(var(--nav-h, 0px) + 18px + env(safe-area-inset-bottom)); z-index: 61;
		width: 56px; height: 56px; border-radius: 50%; border: 0; cursor: pointer; display: grid; place-items: center;
		background: conic-gradient(from 30deg, #2a2f3b, #9aa2b3, #2a2f3b 30%, #5c6475, #1a1e27 55%, #9aa2b3, #2a2f3b 80%);
		box-shadow: 0 0 0 1px rgb(255 255 255 / 0.1), 0 6px 24px rgb(0 0 0 / 0.5), 0 0 26px rgb(255 43 63 / 0.25);
		transition: transform 0.25s var(--spring, ease), box-shadow 0.3s;
	}
	.fab:active { transform: scale(0.92); }
	.fab.open { transform: rotate(90deg); }
	.core {
		width: 24px; height: 24px; border-radius: 50%; transition: background 0.3s, box-shadow 0.3s;
		background: radial-gradient(circle, #fff 0 14%, #ff8a95 30%, #ff2b3f 60%, #8f0614);
		box-shadow: 0 0 14px 4px rgb(255 43 63 / 0.55);
	}
	.fab.busy .core { animation: hum 1.1s ease-in-out infinite; }
	.fab.open .core { background: radial-gradient(circle, #fff 0 14%, #9fdcff 30%, #39b9ff 60%, #0b4a7a); box-shadow: 0 0 14px 4px rgb(57 185 255 / 0.55); }
	.fab.talk .core { background: radial-gradient(circle, #fff 0 14%, #b6ffd2 30%, #46ff8c 60%, #0b6a33); box-shadow: 0 0 16px 5px rgb(70 255 140 / 0.5); }
	@keyframes hum { 50% { box-shadow: 0 0 22px 8px rgb(255 43 63 / 0.75); transform: scale(1.08); } }

	.panel {
		position: fixed; z-index: 60; right: 16px; bottom: calc(var(--nav-h, 0px) + 86px + env(safe-area-inset-bottom));
		width: min(440px, calc(100vw - 32px)); height: min(640px, calc(100dvh - var(--nav-h, 0px) - 120px));
		display: flex; flex-direction: column; overflow: hidden;
		background: var(--glass-strong, rgb(8 8 20 / 0.95)); border: 1px solid var(--glass-border, rgb(90 170 255 / 0.22));
		border-radius: 14px; box-shadow: 0 24px 70px rgb(0 0 0 / 0.65), 0 0 0 1px rgb(255 43 63 / 0.08);
		backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px);
	}
	@media (max-width: 560px) {
		.panel { left: 8px; right: 8px; width: auto; height: calc(100dvh - var(--nav-h, 0px) - 104px - env(safe-area-inset-top)); bottom: calc(var(--nav-h, 0px) + 84px + env(safe-area-inset-bottom)); }
	}
	header { display: flex; align-items: center; gap: 8px; padding: 12px 10px 12px 16px; position: relative; }
	header::after {
		content: ''; position: absolute; left: 14px; right: 14px; bottom: 0; height: 2px; border-radius: 2px; background: #fff;
		box-shadow: 0 0 6px 1px #ff2b3f, 0 0 14px 3px rgb(255 43 63 / 0.5); animation: ignite 0.6s var(--ease, ease) both 0.15s;
	}
	@keyframes ignite { from { transform: scaleX(0); } }
	header b { font: 700 16px var(--display, sans-serif); letter-spacing: 0.24em; text-transform: uppercase; }
	.st { flex: 1; font-size: 12px; color: var(--muted, #8d97b5); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.dot { width: 8px; height: 8px; border-radius: 50%; background: #39b9ff; box-shadow: 0 0 8px #39b9ff; }
	.dot.talk { background: #46ff8c; box-shadow: 0 0 8px #46ff8c; }
	.dot.busy { background: #ff2b3f; box-shadow: 0 0 8px #ff2b3f; animation: blink 1s infinite; }
	@keyframes blink { 50% { opacity: 0.3; } }
	.icon { background: none; border: 0; color: var(--muted, #8d97b5); padding: 6px; cursor: pointer; border-radius: 6px; }
	.icon:hover { color: var(--text, #fff); background: rgb(255 255 255 / 0.05); }
	svg { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }

	.msgs { flex: 1; overflow-y: auto; padding: 16px 14px; display: flex; flex-direction: column; gap: 10px; overscroll-behavior: contain; }
	.hint { color: var(--muted, #8d97b5); font-size: 14px; line-height: 1.5; }
	.msg { max-width: 88%; padding: 10px 12px; border-radius: 12px; font-size: 15px; line-height: 1.5; position: relative; word-wrap: break-word; animation: rise 0.28s var(--ease, ease); }
	@keyframes rise { from { opacity: 0; transform: translateY(6px); } }
	.msg.user { align-self: flex-end; background: var(--accent-soft, rgb(92 184 255 / 0.13)); border: 1px solid rgb(92 184 255 / 0.3); white-space: pre-wrap; border-bottom-right-radius: 4px; }
	.msg.assistant { align-self: flex-start; background: rgb(255 255 255 / 0.04); border: 1px solid var(--glass-border, #234); padding-right: 38px; border-bottom-left-radius: 4px; }
	.md :global(p) { margin: 0 0 6px; }
	.md :global(p:last-child) { margin: 0; }
	.say { position: absolute; right: 5px; top: 5px; width: 28px; height: 28px; display: grid; place-items: center; background: none; border: 0; color: var(--muted, #888); cursor: pointer; border-radius: 50%; }
	.say.on { color: #fff; background: rgb(255 43 63 / 0.25); box-shadow: 0 0 10px rgb(255 43 63 / 0.4); }
	.say svg { width: 15px; height: 15px; }
	.spin { width: 13px; height: 13px; border-radius: 50%; border: 2px solid currentColor; border-right-color: transparent; animation: rot 0.7s linear infinite; }
	@keyframes rot { to { transform: rotate(360deg); } }
	.typing { align-self: flex-start; display: flex; gap: 5px; padding: 12px 14px; border-radius: 12px; background: rgb(255 255 255 / 0.04); border: 1px solid var(--glass-border, #234); }
	.typing i { width: 6px; height: 6px; border-radius: 50%; background: #ff2b3f; box-shadow: 0 0 6px #ff2b3f; animation: dots 1.1s infinite; }
	.typing i:nth-child(2) { animation-delay: 0.15s; } .typing i:nth-child(3) { animation-delay: 0.3s; }
	@keyframes dots { 0%, 60%, 100% { opacity: 0.25; transform: translateY(0); } 30% { opacity: 1; transform: translateY(-3px); } }
	.approval { border: 1px solid rgb(255 181 71 / 0.6); background: rgb(255 181 71 / 0.08); border-radius: 10px; padding: 10px 12px; font-size: 14px; }
	.approval code { display: block; margin: 4px 0; color: #ffb547; }
	.approval pre { margin: 0 0 8px; font-size: 12px; white-space: pre-wrap; color: var(--muted, #aaa); max-height: 120px; overflow: auto; }
	.row { display: flex; gap: 8px; }
	.row button { flex: 1; padding: 9px; border-radius: 8px; border: 0; cursor: pointer; font-weight: 700; }
	.ok { background: #46ff8c; color: #07140c; }
	.no { background: rgb(255 255 255 / 0.08); color: var(--text, #fff); }
	.err { color: #ff6b7a; font-size: 14px; }

	form { display: flex; gap: 8px; padding: 10px; border-top: 1px solid var(--glass-border, #234); }
	input {
		flex: 1; min-width: 0; background: rgb(0 0 0 / 0.35); border: 1px solid var(--glass-border, #234); border-radius: 10px;
		color: var(--text, #fff); padding: 10px 12px; font: inherit; font-size: 16px; outline: none;
	}
	input:focus { border-color: var(--accent, #5cb8ff); }
	.mic, .send { width: 46px; height: 46px; flex: none; border-radius: 10px; border: 1px solid var(--glass-border, #234); display: grid; place-items: center; cursor: pointer; color: var(--text, #fff); background: rgb(255 255 255 / 0.05); transition: box-shadow 0.12s, background 0.2s; }
	.mic.on { border-color: #46ff8c; background: rgb(70 255 140 / 0.14); box-shadow: 0 0 calc(4px + var(--lv) * 18px) rgb(70 255 140 / 0.55); }
	.mic.on.hearing { border-color: #fff; background: rgb(70 255 140 / 0.3); }
	.send { background: var(--accent, #5cb8ff); color: #04101f; border: 0; }
	button:disabled { opacity: 0.45; cursor: default; }
	@media (prefers-reduced-motion: reduce) { .fab.busy .core, .dot.busy, .typing i, .msg, header::after { animation: none; } }
</style>
