// Small wrapper around the REST API. The browser is logged in through Authentik (cookie),
// so no token is needed here.
export class ApiError extends Error {
	constructor(status, message) {
		super(message);
		this.status = status;
	}
}

async function request(method, path, payload) {
	let res;
	try {
		res = await fetch(`/api${path}`, {
			method,
			credentials: 'same-origin',
			redirect: 'manual',
			...(payload !== undefined ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) } : {})
		});
	} catch {
		throw new ApiError(0, 'Server je nedostupný. Je zapnutý Tailscale?');
	}
	// Authentik session expired -> the proxy redirects to the login page.
	if (res.type === 'opaqueredirect' || res.status === 401) {
		location.reload();
		throw new ApiError(401, 'Přihlášení vypršelo');
	}
	const body = await res.json().catch(() => ({}));
	if (!res.ok) throw new ApiError(res.status, body.detail || `Chyba ${res.status}`);
	return body;
}

export const api = {
	services: () => request('GET', '/services'),
	service: (name) => request('GET', `/services/${encodeURIComponent(name)}`),
	logs: (name, lines = 100) => request('GET', `/services/${encodeURIComponent(name)}/logs?lines=${lines}`),
	action: (name, action) => request('POST', `/services/${encodeURIComponent(name)}/${action}`),
	overview: () => request('GET', '/metrics/overview'),
	series: (key, range) => request('GET', `/metrics/${key}?range=${range}`),
	seriesBetween: (key, start, end) => request('GET', `/metrics/${key}?start=${Math.floor(start)}&end=${Math.floor(end)}`),
	links: () => request('GET', '/links'),
	me: () => request('GET', '/me'),
	// Chat with Agent Studio rooms (b = building slug)
	chatRooms: () => request('GET', '/chat/rooms'),
	chatAll: () => request('GET', '/chat/conversations'),
	chatConversations: (b, room) => request('GET', `/chat/${b}/rooms/${room}/conversations`),
	chatNew: (b, room) => request('POST', `/chat/${b}/rooms/${room}/conversations`),
	chatConversation: (b, conv) => request('GET', `/chat/${b}/conversations/${conv}`),
	chatSend: (b, conv, text) => request('POST', `/chat/${b}/conversations/${conv}/messages`, { text }),
	chatRun: (b, run) => request('GET', `/chat/${b}/runs/${run}`),
	chatCancel: (b, run) => request('POST', `/chat/${b}/runs/${run}/cancel`),
	chatApprove: (b, run, id, approved) => request('POST', `/chat/${b}/runs/${run}/approvals/${id}`, { approved }),
	chatAnswer: (b, run, id, answer) => request('POST', `/chat/${b}/runs/${run}/questions/${id}`, { answer })
};

export function bytes(n) {
	if (n == null) return '–';
	const u = ['B', 'KB', 'MB', 'GB'];
	let i = 0;
	while (n >= 1024 && i < u.length - 1) {
		n /= 1024;
		i++;
	}
	return `${n.toFixed(i >= 2 ? 1 : 0)} ${u[i]}`;
}

export const STATE_TEXT = {
	running: 'běží',
	exited: 'zastaveno',
	restarting: 'restartuje se',
	paused: 'pozastaveno',
	created: 'vytvořeno',
	dead: 'mrtvé'
};

export const ACTION_TEXT = { start: 'Spustit', stop: 'Zastavit', restart: 'Restartovat' };
