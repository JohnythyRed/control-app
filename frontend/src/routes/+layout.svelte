<script>
	import '@fontsource-variable/oxanium';
	import '@fontsource-variable/inter-tight';
	import { page } from '$app/state';
	import { onMount } from 'svelte';
	import Space from '#lib/Space.svelte';
	import Jarvis from '#lib/Jarvis.svelte';

	let { children } = $props();
	let isAdmin = $state(false);

	const tabs = [
		{ href: '/', label: 'Domů', icon: 'M4.5 10.5 12 4l7.5 6.5V19a1 1 0 0 1-1 1h-4v-5.5h-5V20h-4a1 1 0 0 1-1-1z' },
		{ href: '/services', label: 'Služby', icon: 'M5 5.5h14M5 12h14M5 18.5h14M8 3.5v4M14 10v4M10 16.5v4' },
		{ href: '/charts', label: 'Grafy', icon: 'M4 19.5h16M6 15.5l4-5 3.5 3L19 6' },
		{ href: '/chat', label: 'Chat', icon: 'M5 5.5h14a1 1 0 0 1 1 1V15a1 1 0 0 1-1 1H10l-4.5 3.5V16H5a1 1 0 0 1-1-1V6.5a1 1 0 0 1 1-1z' }
	];
	const active = (href) =>
		href === '/' ? page.url.pathname === '/' : page.url.pathname.startsWith(href) || (href === '/services' && page.url.pathname.startsWith('/service/'));
	let activeIndex = $derived(Math.max(0, tabs.findIndex((t) => active(t.href))));

	onMount(async () => {
		if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
		try {
			const me = await fetch('/api/me', { credentials: 'same-origin' }).then((r) => (r.ok ? r.json() : null));
			isAdmin = me?.scope === 'control';
			// Family members only have the home screen.
			if (!isAdmin && page.url.pathname !== '/') location.replace('/');
		} catch {}
	});
</script>

<Space />

<main class:with-nav={isAdmin}>
	{@render children()}
</main>

{#if isAdmin}
	<Jarvis />
{/if}

{#if isAdmin}
	<nav style="--i:{activeIndex}">
		<span class="pill" aria-hidden="true"></span>
		{#each tabs as t}
			<a href={t.href} class:active={active(t.href)} aria-current={active(t.href) ? 'page' : undefined}>
				<svg viewBox="0 0 24 24" aria-hidden="true"><path d={t.icon} /></svg>
				<span>{t.label}</span>
			</a>
		{/each}
	</nav>
{/if}

<style>
	:global(:root) {
		color-scheme: dark;
		--nav-h: 0px;
		/* display face for headings and readouts (technical, wide); body text stays humanist */
		--serif: 'Oxanium Variable', 'Rajdhani', 'Segoe UI', sans-serif;
		--display: var(--serif);
		--sans: 'Inter Tight Variable', 'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
		--ease: cubic-bezier(0.22, 1, 0.36, 1);
		--spring: cubic-bezier(0.3, 1.35, 0.5, 1);
		--r: 6px; /* panels are sharp-cornered instruments, not soft cards */

		/* always night: space above a lava world, lit by a blue and a red blade */
		--bg: #04030a;
		--scan-o: 0.016;
		--text: #e9f3ff;
		--muted: #8d97b5;
		--faint: #545c78;
		--hair: rgb(90 170 255 / 0.16);
		--glass: rgb(10 12 30 / 0.55);
		--glass-strong: rgb(8 8 20 / 0.92);
		--glass-border: rgb(90 170 255 / 0.22);
		--plate: linear-gradient(160deg, rgb(30 42 80 / 0.55), rgb(10 8 22 / 0.8));
		--plate-hi: rgb(160 210 255 / 0.2);
		--plate-shadow: 0 0 0 1px rgb(90 170 255 / 0.06), 0 10px 24px -10px rgb(255 90 30 / 0.25);
		--sheet: #090814;
		--field: rgb(90 170 255 / 0.06);
		/* blue blade: white core, blue halo */
		--accent: #5cb8ff;
		--accent-soft: rgb(92 184 255 / 0.13);
		--on-accent: #020814;
		--glow: 0 0 1px #fff, 0 0 8px rgb(80 170 255 / 0.9), 0 0 22px rgb(40 120 255 / 0.55);
		/* red blade */
		--red: #ff3030;
		--red-soft: rgb(255 48 48 / 0.14);
		--glow-red: 0 0 1px #fff, 0 0 8px rgb(255 50 40 / 0.95), 0 0 22px rgb(255 30 20 / 0.55);
		/* lava */
		--lava: #ff7a1a;
		--ok: #5df0a0;
		--warn: #ff9a2e;
		--bad: #ff3030;
		--dot-ring: #070612;
		--card: rgb(10 10 26 / 0.58);
		--card-border: rgb(90 170 255 / 0.2);
		--shadow-card: 0 0 0 1px rgb(90 170 255 / 0.04) inset, 0 18px 40px -24px rgb(255 80 20 / 0.35);
		--bracket: rgb(110 190 255 / 0.95);
	}
	/* HUD corner brackets, layered over a panel's own background: background: var(--brackets), <color> */
	:global(:root) {
		--bk: 12px;
		--bw: 1.5px;
		--brackets: linear-gradient(var(--bracket), var(--bracket)) top left / var(--bk) var(--bw) no-repeat,
			linear-gradient(var(--bracket), var(--bracket)) top left / var(--bw) var(--bk) no-repeat,
			linear-gradient(var(--bracket), var(--bracket)) top right / var(--bk) var(--bw) no-repeat,
			linear-gradient(var(--bracket), var(--bracket)) top right / var(--bw) var(--bk) no-repeat,
			linear-gradient(var(--bracket), var(--bracket)) bottom left / var(--bk) var(--bw) no-repeat,
			linear-gradient(var(--bracket), var(--bracket)) bottom left / var(--bw) var(--bk) no-repeat,
			linear-gradient(var(--bracket), var(--bracket)) bottom right / var(--bk) var(--bw) no-repeat,
			linear-gradient(var(--bracket), var(--bracket)) bottom right / var(--bw) var(--bk) no-repeat;
	}
	:global(*) {
		box-sizing: border-box;
	}
	:global(html) {
		background: var(--bg);
	}
	/* body stays transparent: its background would cover the sky (z-index -1) */
	:global(html, body) {
		margin: 0;
		min-height: 100%;
		color: var(--text);
		font-family: var(--sans);
		font-size: 15px;
		font-feature-settings: 'ss01', 'cv11';
		-webkit-tap-highlight-color: transparent;
		-webkit-font-smoothing: antialiased;
		text-rendering: optimizeLegibility;
	}
	:global(button) {
		cursor: pointer;
		font-family: inherit;
		-webkit-tap-highlight-color: transparent;
	}
	:global(h1) {
		font-family: var(--display);
		font-weight: 600;
		font-size: 30px;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		line-height: 1.05;
		margin: 10px 2px 18px;
	}
	:global(h1 em) {
		font-style: normal;
		font-weight: 400;
		color: var(--accent);
		text-shadow: var(--glow);
	}
	:global(.eyebrow) {
		font-family: var(--display);
		font-size: 11px;
		font-weight: 600;
		letter-spacing: 0.2em;
		text-transform: uppercase;
		color: var(--muted);
	}
	:global(.num) {
		font-variant-numeric: tabular-nums;
	}
	/* shared styles used by the Služby / Grafy / Chat pages */
	:global(.card) {
		background: var(--brackets), var(--card);
		border: 1px solid var(--card-border);
		border-radius: var(--r);
		padding: 18px;
		margin-bottom: 12px;
		backdrop-filter: blur(20px) saturate(1.3);
		-webkit-backdrop-filter: blur(20px) saturate(1.3);
		box-shadow: var(--shadow-card);
		color: var(--text);
	}
	:global(.btn) {
		min-height: 50px;
		border: 0;
		border-radius: var(--r);
		font-family: var(--display);
		font-size: 15px;
		font-weight: 650;
		letter-spacing: 0.1em;
		text-transform: uppercase;
		box-shadow: var(--glow);
		padding: 0 18px;
		color: var(--on-accent);
		background: var(--accent);
		transition: transform 0.15s var(--spring), opacity 0.2s;
	}
	:global(.btn:active) {
		transform: scale(0.97);
	}
	:global(.btn:disabled) {
		opacity: 0.4;
	}
	:global(.btn.danger) {
		background: var(--bad);
		color: white;
	}
	:global(.btn.ghost) {
		background: var(--glass);
		color: var(--text);
		border: 1px solid var(--glass-border);
	}
	:global(.muted) {
		color: var(--muted);
	}
	:global(.error) {
		background: color-mix(in srgb, var(--bad) 10%, transparent);
		border: 1px solid color-mix(in srgb, var(--bad) 45%, transparent);
		color: var(--text);
		border-radius: var(--r);
		padding: 12px 14px;
		margin-bottom: 12px;
	}
	:global(body:has(main.with-nav)) {
		--nav-h: 84px;
	}
	:global(::selection) {
		background: var(--accent-soft);
	}

	main {
		max-width: 640px;
		margin: 0 auto;
		padding: calc(18px + env(safe-area-inset-top)) 16px calc(24px + var(--nav-h) + env(safe-area-inset-bottom));
	}

	/* ----- floating tab bar ----- */
	nav {
		position: fixed;
		left: 50%;
		bottom: calc(12px + env(safe-area-inset-bottom));
		translate: -50% 0;
		z-index: 25;
		width: min(420px, calc(100vw - 24px));
		height: 62px;
		display: grid;
		grid-template-columns: repeat(4, 1fr);
		padding: 5px;
		border-radius: var(--r);
		background: var(--brackets), var(--glass-strong);
		border: 1px solid var(--glass-border);
		backdrop-filter: blur(28px) saturate(1.6);
		-webkit-backdrop-filter: blur(28px) saturate(1.6);
		box-shadow: 0 1px 0 var(--plate-hi) inset, 0 20px 44px -18px rgb(0 0 0 / 0.38);
	}
	.pill {
		position: absolute;
		top: 5px;
		bottom: 5px;
		left: 5px;
		width: calc((100% - 10px) / 4);
		border-radius: 3px;
		background: linear-gradient(180deg, var(--accent-soft), transparent 70%);
		border-top: 2px solid #eaf6ff;
		box-shadow: 0 -2px 6px rgb(80 170 255 / 0.95), 0 -8px 22px -4px rgb(40 120 255 / 0.7);
		transform: translateX(calc(var(--i) * 100%));
		transition: transform 0.45s var(--ease);
	}
	nav a {
		position: relative;
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: 2px;
		color: var(--muted);
		text-decoration: none;
		font-family: var(--display);
		font-size: 10.5px;
		font-weight: 600;
		letter-spacing: 0.14em;
		text-transform: uppercase;
		transition: color 0.3s, text-shadow 0.3s;
	}
	nav a.active {
		color: var(--accent);
		text-shadow: var(--glow);
	}
	nav a.active svg {
		filter: drop-shadow(0 0 6px var(--accent));
	}
	nav svg {
		width: 23px;
		height: 23px;
		fill: none;
		stroke: currentColor;
		stroke-width: 1.7;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
</style>
