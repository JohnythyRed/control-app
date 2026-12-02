// Minimal, safe Markdown -> HTML for agent answers: everything is escaped first, then only a small set of
// constructs is turned into tags (headings, lists, tables, code, bold/italic, http(s) links).
const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function inline(s) {
	const code = [];
	s = s.replace(/`([^`]+)`/g, (_, c) => `\u0000${code.push(c) - 1}\u0000`);
	s = s
		.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
		.replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>')
		.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
		.replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>');
	return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${code[+i]}</code>`);
}

export function markdown(src) {
	const lines = esc(src || '').split('\n');
	const out = [];
	let i = 0;
	while (i < lines.length) {
		const line = lines[i];
		if (line.startsWith('```')) {
			const body = [];
			i++;
			while (i < lines.length && !lines[i].startsWith('```')) body.push(lines[i++]);
			i++;
			out.push(`<pre><code>${body.join('\n')}</code></pre>`);
			continue;
		}
		const h = line.match(/^(#{1,4})\s+(.*)$/);
		if (h) {
			const level = Math.min(h[1].length + 2, 6);
			out.push(`<h${level}>${inline(h[2])}</h${level}>`);
			i++;
			continue;
		}
		if (/^\s*\|/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
			const cells = (l) => l.trim().replace(/^\||\|$/g, '').split('|').map((c) => inline(c.trim()));
			const head = cells(line);
			i += 2;
			const rows = [];
			while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(cells(lines[i++]));
			out.push(
				`<div class="table"><table><thead><tr>${head.map((c) => `<th>${c}</th>`).join('')}</tr></thead><tbody>` +
					rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('') +
					'</tbody></table></div>'
			);
			continue;
		}
		if (/^\s*([-*]|\d+\.)\s+/.test(line)) {
			const ordered = /^\s*\d+\./.test(line);
			const items = [];
			while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i])) {
				items.push(`<li>${inline(lines[i].replace(/^\s*([-*]|\d+\.)\s+/, ''))}</li>`);
				i++;
			}
			out.push(ordered ? `<ol>${items.join('')}</ol>` : `<ul>${items.join('')}</ul>`);
			continue;
		}
		if (!line.trim()) {
			i++;
			continue;
		}
		const para = [];
		while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|```|\s*([-*]|\d+\.)\s|\s*\|)/.test(lines[i])) {
			para.push(inline(lines[i++]));
		}
		if (para.length) out.push(`<p>${para.join('<br>')}</p>`);
		else i++;
	}
	return out.join('');
}
