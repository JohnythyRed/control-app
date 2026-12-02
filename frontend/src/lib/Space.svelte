<script>
	// Background scene: a starry night sky over a volcanic world. Stars drift and twinkle (canvas); the
	// horizon glows with lava, black ridges stand against it, lava rivers pulse and embers rise into the
	// sky. On the first open of a session the stars streak past like a jump to lightspeed.
	// Respects reduced motion and stops drawing while the app is in the background.
	import { onMount } from 'svelte';

	let canvas = $state();

	onMount(() => {
		const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
		const ctx = canvas.getContext('2d');
		let W = 0;
		let H = 0;
		let stars = [];
		let embers = [];
		let raf = 0;
		let jumpStart = 0;
		const dpr = Math.min(2, devicePixelRatio || 1);

		const ember = (anywhere) => ({
			x: Math.random() * W,
			y: anywhere ? H * (0.45 + Math.random() * 0.55) : H + 4,
			v: 0.25 + Math.random() * 0.7,
			w: Math.random() * Math.PI * 2,
			r: 0.6 + Math.random() * 1.6,
			life: 0.55 + Math.random() * 0.45
		});

		function size() {
			W = innerWidth;
			H = innerHeight;
			canvas.width = W * dpr;
			canvas.height = H * dpr;
			ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
			const n = Math.round((W * H) / 2400);
			stars = Array.from({ length: n }, () => {
				const y = Math.random() ** 1.4 * H * 0.85; // denser high in the sky, none in the lava
				return {
					x: Math.random() * W,
					y,
					z: Math.random() ** 2.2,
					t: Math.random() * Math.PI * 2,
					hue: Math.random() < 0.15 ? 20 : Math.random() < 0.35 ? 210 : 0,
					fade: 1 - (y / (H * 0.85)) ** 3 // stars fade out towards the glowing horizon
				};
			});
			embers = Array.from({ length: Math.round(W / 9) }, () => ember(true));
		}

		function frame(now) {
			ctx.clearRect(0, 0, W, H);
			const jump = jumpStart ? Math.max(0, 1 - (now - jumpStart) / 1400) : 0;
			const cx = W / 2;
			const cy = H * 0.35;
			for (const s of stars) {
				if (!still) {
					s.x -= 0.015 + s.z * 0.1;
					if (s.x < -2) s.x = W + 2;
					s.t += 0.02 + s.z * 0.03;
				}
				const r = 0.35 + s.z * 1.35;
				const a = (0.35 + s.z * 0.55 + Math.sin(s.t) * 0.18) * s.fade;
				const col = s.hue ? `hsla(${s.hue} 100% 84% / ${a})` : `rgb(238 244 255 / ${a})`;
				if (jump > 0) {
					const e = jump ** 2;
					const len = (0.05 + s.z) * 0.9 * e;
					ctx.strokeStyle = col;
					ctx.lineWidth = r;
					ctx.beginPath();
					ctx.moveTo(s.x - (s.x - cx) * len, s.y - (s.y - cy) * len);
					ctx.lineTo(s.x, s.y);
					ctx.stroke();
				} else {
					ctx.fillStyle = col;
					ctx.beginPath();
					ctx.arc(s.x, s.y, r, 0, Math.PI * 2);
					ctx.fill();
					if (s.z > 0.86) {
						ctx.fillStyle = `rgb(210 230 255 / ${a * 0.25})`;
						ctx.fillRect(s.x - r * 4, s.y - 0.4, r * 8, 0.8);
						ctx.fillRect(s.x - 0.4, s.y - r * 4, 0.8, r * 8);
					}
				}
			}
			// embers: rise from the lava, sway, cool from yellow to deep red and die out
			if (!jump) {
				for (const e of embers) {
					if (!still) {
						e.y -= e.v;
						e.w += 0.03;
						e.x += Math.sin(e.w) * 0.35 + 0.08;
					}
					const h = 1 - e.y / H; // 0 at the bottom, 1 at the top
					const a = Math.max(0, e.life - h * 1.3);
					if (a <= 0 || e.x > W + 4) Object.assign(e, ember(false));
					const hue = 45 - Math.min(40, h * 70);
					ctx.fillStyle = `hsla(${hue} 100% 60% / ${a})`;
					ctx.shadowColor = `hsla(${hue} 100% 55% / ${a})`;
					ctx.shadowBlur = 6;
					ctx.beginPath();
					ctx.arc(e.x, e.y, e.r * (0.6 + a * 0.5), 0, Math.PI * 2);
					ctx.fill();
				}
				ctx.shadowBlur = 0;
			}
			raf = still && !jump ? 0 : requestAnimationFrame(frame);
		}
		function start() {
			cancelAnimationFrame(raf);
			raf = requestAnimationFrame(frame);
		}

		size();
		try {
			if (!still && !sessionStorage.getItem('jumped')) {
				jumpStart = performance.now();
				sessionStorage.setItem('jumped', '1');
			}
		} catch {}
		start();
		const onResize = () => {
			size();
			start();
		};
		const onVis = () => (document.hidden ? cancelAnimationFrame(raf) : start());
		addEventListener('resize', onResize);
		document.addEventListener('visibilitychange', onVis);
		return () => {
			cancelAnimationFrame(raf);
			removeEventListener('resize', onResize);
			document.removeEventListener('visibilitychange', onVis);
		};
	});
</script>

<div class="scene" aria-hidden="true">
	<i class="nebula"></i>
	<i class="horizon"></i>
	<svg class="land" viewBox="0 0 400 220" preserveAspectRatio="none">
		<defs>
			<linearGradient id="lava" x1="0" y1="0" x2="0" y2="1">
				<stop offset="0" stop-color="#ffd27a" />
				<stop offset="0.35" stop-color="#ff7a1a" />
				<stop offset="1" stop-color="#b3200a" />
			</linearGradient>
			<linearGradient id="rock" x1="0" y1="0" x2="0" y2="1">
				<stop offset="0" stop-color="#1a0c10" />
				<stop offset="1" stop-color="#050307" />
			</linearGradient>
		</defs>
		<!-- far ridge, lit from behind -->
		<path class="far" d="M0 92 L22 80 L40 86 L62 64 L78 74 L96 58 L118 76 L140 70 L156 50 L170 62 L190 56 L214 72 L236 60 L252 44 L268 58 L290 66 L312 52 L330 64 L352 58 L376 70 L400 62 V220 H0Z" />
		<!-- lava falls and rivers between the ridges -->
		<path class="river r1" d="M156 52 C150 70 166 84 150 100 C136 114 158 128 140 150" />
		<path class="river r2" d="M252 46 C260 64 244 80 258 96 C270 112 250 128 262 150" />
		<path class="lake" d="M0 150 C80 142 150 156 220 148 S340 140 400 152 V220 H0Z" />
		<!-- near ridges, black -->
		<path class="near" d="M0 130 L30 112 L52 122 L78 100 L104 118 L126 108 L146 126 L170 120 L188 134 L0 170Z" />
		<path class="near" d="M400 120 L372 106 L350 116 L324 96 L300 112 L280 104 L262 122 L240 116 L222 132 L400 168Z" />
		<path class="ground" d="M0 176 C90 166 170 180 240 172 S350 164 400 174 V220 H0Z" />
	</svg>
	<canvas bind:this={canvas}></canvas>
	<i class="scan"></i>
</div>

<style>
	.scene {
		position: fixed;
		inset: 0;
		z-index: -1;
		overflow: hidden;
		/* deep space at the top, warming to an ash-red sky above the lava */
		background: linear-gradient(180deg, #020208 0%, #05040f 38%, #140812 62%, #3a0d0c 78%, #6e1a0c 90%);
	}
	canvas {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
	}
	.nebula {
		position: absolute;
		inset: -10% -20% 30%;
		background:
			radial-gradient(ellipse 40% 30% at 22% 28%, rgb(60 110 255 / 0.13), transparent 70%),
			radial-gradient(ellipse 35% 28% at 78% 18%, rgb(150 40 120 / 0.12), transparent 70%),
			radial-gradient(ellipse 50% 25% at 55% 55%, rgb(255 60 30 / 0.07), transparent 70%);
		filter: blur(18px);
	}
	/* the glow of the lava on the sky, breathing slowly */
	.horizon {
		position: absolute;
		left: -20%;
		right: -20%;
		bottom: 6vh;
		height: 46vh;
		background: radial-gradient(ellipse 60% 55% at 50% 100%, rgb(255 110 30 / 0.55), rgb(220 40 10 / 0.25) 45%, transparent 75%);
		animation: breathe 6s ease-in-out infinite alternate;
	}
	@keyframes breathe {
		to {
			opacity: 0.7;
		}
	}
	.land {
		position: absolute;
		left: 0;
		right: 0;
		bottom: 0;
		width: 100%;
		height: 40vh;
	}
	.far {
		fill: #12070b;
		filter: drop-shadow(0 -1px 3px rgb(255 120 40 / 0.75));
	}
	.near {
		fill: url(#rock);
		filter: drop-shadow(0 -1px 2px rgb(255 90 30 / 0.55));
	}
	.ground {
		fill: #040205;
	}
	.lake {
		fill: url(#lava);
		opacity: 0.9;
		animation: pulse 3.2s ease-in-out infinite alternate;
	}
	.river {
		fill: none;
		stroke: #ff8a2a;
		stroke-width: 3px;
		vector-effect: non-scaling-stroke;
		stroke-linecap: round;
		filter: drop-shadow(0 0 3px rgb(255 160 60 / 0.95)) drop-shadow(0 0 10px rgb(255 70 20 / 0.7));
		animation: pulse 2.8s ease-in-out infinite alternate;
	}
	.r2 {
		stroke-width: 2px;
		animation-duration: 3.4s;
	}
	@keyframes pulse {
		to {
			opacity: 0.72;
		}
	}
	.scan {
		position: absolute;
		inset: 0;
		pointer-events: none;
		background: repeating-linear-gradient(180deg, rgb(255 255 255 / var(--scan-o)) 0 1px, transparent 1px 4px);
	}
	@media (prefers-reduced-motion: reduce) {
		.horizon,
		.lake,
		.river {
			animation: none;
		}
	}
</style>
