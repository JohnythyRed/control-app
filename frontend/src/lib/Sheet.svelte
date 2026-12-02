<script>
	// Bottom sheet: slides up from the bottom (thumb zone), closes on backdrop tap, Escape or swipe down.
	let { open = false, title = '', onclose = () => {}, children } = $props();
	let startY = 0;
	let dy = $state(0);
	let openedAt = 0;
	$effect(() => {
		if (open) openedAt = Date.now();
	});
	// The tap that opened the sheet can deliver its click to the backdrop a moment later on phones.
	const backdropClick = () => Date.now() - openedAt > 400 && onclose();

	function down(e) {
		startY = e.clientY;
		dy = 0;
		e.currentTarget.setPointerCapture(e.pointerId);
	}
	function move(e) {
		if (e.buttons) dy = Math.max(0, e.clientY - startY);
	}
	function up() {
		if (dy > 90) onclose();
		dy = 0;
	}
</script>

<svelte:window onkeydown={(e) => open && e.key === 'Escape' && onclose()} />

{#if open}
	<div class="backdrop" role="presentation" onclick={backdropClick}></div>
	<div class="sheet" role="dialog" aria-modal="true" aria-label={title} style="transform: translateY({dy}px)">
		<div class="grab" role="presentation" onpointerdown={down} onpointermove={move} onpointerup={up}><span></span></div>
		{#if title}<h2>{title}</h2>{/if}
		<div class="body">{@render children()}</div>
	</div>
{/if}

<style>
	.backdrop {
		position: fixed;
		inset: 0;
		background: rgb(10 8 5 / 0.32);
		backdrop-filter: blur(6px) saturate(0.9);
		-webkit-backdrop-filter: blur(6px) saturate(0.9);
		z-index: 40;
		animation: fade 0.18s ease-out;
	}
	.sheet {
		position: fixed;
		left: 0;
		right: 0;
		bottom: 0;
		z-index: 41;
		max-height: 86vh;
		max-width: 640px;
		margin: 0 auto;
		display: flex;
		flex-direction: column;
		background: var(--sheet);
		border: 1px solid var(--glass-border);
		border-bottom: 0;
		border-radius: var(--r) var(--r) 0 0;
		border-top: 1px solid var(--accent);
		padding: 0 20px calc(20px + env(safe-area-inset-bottom));
		box-shadow: 0 1px 0 var(--plate-hi) inset, 0 -24px 70px rgb(0 0 0 / 0.28);
		animation: rise 0.42s var(--ease);
		transition: transform 0.12s;
	}
	.grab {
		display: flex;
		justify-content: center;
		padding: 10px 0 6px;
		touch-action: none;
		cursor: grab;
	}
	.grab span {
		width: 38px;
		height: 4px;
		border-radius: 3px;
		background: var(--muted);
		opacity: 0.35;
	}
	h2 {
		font-family: var(--display);
		font-weight: 650;
		font-size: 20px;
		letter-spacing: 0.1em;
		text-transform: uppercase;
		text-shadow: var(--glow);
		margin: 4px 2px 14px;
	}
	.body {
		overflow-y: auto;
		overflow-x: hidden;
		overscroll-behavior: contain;
	}
	@keyframes rise {
		from {
			transform: translateY(100%);
		}
	}
	@keyframes fade {
		from {
			opacity: 0;
		}
	}
</style>
