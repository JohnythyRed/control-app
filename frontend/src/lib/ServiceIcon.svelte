<script>
	// Icon from the dashboard-icons set (cached by our server), our own drawn icon ("own:<id>" = /icons/<id>.svg)
	// or a colored monogram: "mono:Ab:#hex".
	let { icon = '', name = '', size = 46 } = $props();
	let failed = $state(false);
	let mono = $derived.by(() => {
		if (icon?.startsWith('mono:')) {
			const [, text, color] = icon.split(':');
			return { text, color: color || '#4c6ef5' };
		}
		if (!icon || failed) return { text: (name || '?').slice(0, 2), color: '#5c7cfa' };
		return null;
	});
</script>

{#if mono}
	<span class="mono" style="--c:{mono.color};width:{size}px;height:{size}px;font-size:{size * 0.38}px">{mono.text}</span>
{:else}
	<img src={icon.startsWith('own:') ? `/icons/${icon.slice(4)}.svg` : `/api/launcher/icon/${icon}`} alt="" width={size} height={size} loading="lazy" draggable="false" onerror={() => (failed = true)} />
{/if}

<style>
	img {
		object-fit: contain;
		display: block;
		filter: drop-shadow(0 2px 6px rgb(0 0 0 / 0.18));
	}
	.mono {
		display: flex;
		align-items: center;
		justify-content: center;
		border-radius: 30%;
		font-weight: 700;
		letter-spacing: -0.02em;
		color: white;
		background: linear-gradient(140deg, color-mix(in srgb, var(--c) 70%, white) 0%, var(--c) 55%, color-mix(in srgb, var(--c) 70%, black) 100%);
		box-shadow: inset 0 1px 0 rgb(255 255 255 / 0.35), 0 4px 10px color-mix(in srgb, var(--c) 35%, transparent);
	}
</style>
