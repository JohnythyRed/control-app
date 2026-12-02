import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

export default defineConfig({
	plugins: [
		sveltekit({
			// Single page app: every route renders in the browser, index.html is the fallback.
			adapter: adapter({ pages: 'build', assets: 'build', fallback: 'index.html' })
		})
	],
	// `npm run dev`: forward API calls to a running backend.
	server: { proxy: { '/api': 'http://localhost:8000' } }
});
