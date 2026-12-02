# Homelab control

Mobile-first PWA + REST API: home screen (launcher) for all homelab services, plus monitoring and control.

- **Domů (launcher)**: service tiles with dashboard-icons and a status dot, collapsible categories,
  favorites, own lists, search, edit mode (drag and drop by finger, rename, icon, category, hide,
  own links). Layout is stored per user on the server (`/data/launcher/users/<name>.json`).
  New services are found from Tailscale sidecar hostnames and offered to the admin.
  Admins see everything; group `family` sees only tiles whose catalog entry includes `family`.
  Android: Jellyfin and Bitwarden can open in their native apps (intent links).
- **Services**: every container with state, health, RAM / CPU; start / stop / restart; last 100 log lines
- **Charts**: CPU, RAM, disks, temperature, network from Prometheus (1 h - 7 days)

Address: https://control.<tailnet>.ts.net (Tailscale only, login via Authentik, admins only).
Install on the phone: open the address in Chrome -> menu -> *Add to Home screen* / *Install app*.

## REST API

Docs: https://control.<tailnet>.ts.net/api/docs (OpenAPI: `/api/openapi.json`)

| Method | Path | Scope |
|--------|------|-------|
| GET | `/api/services` | read |
| GET | `/api/services/{name}` | read |
| GET | `/api/services/{name}/logs?lines=100` | read |
| POST | `/api/services/{name}/{start\|stop\|restart}` | control |
| GET | `/api/metrics/overview` | read |
| GET | `/api/metrics/{cpu\|ram\|disk\|temp\|net}?range=1h\|6h\|24h\|7d` | read |
| GET | `/api/launcher` | logged-in user (admin or family) |
| PUT | `/api/launcher/layout` | logged-in user |
| POST | `/api/launcher/catalog`, `/api/launcher/dismiss` | control (admin) |
| GET | `/api/launcher/icons?q=` | logged-in user |
| GET | `/api/launcher/icon/{name}` | public (icons, needed offline) |
| GET | `/api/me` | any |

Scripts / AI use a token: `Authorization: Bearer hlc_...`. Create one on the server:

```bash
cd /srv/homelab/stacks/control
docker compose exec app python -m app.tokens create my-agent --scope read     # or --scope control
docker compose exec app python -m app.tokens list
docker compose exec app python -m app.tokens revoke my-agent
```

The token is shown once; only its SHA-256 hash is stored.

## Security

- Docker is reached only through `docker-socket-proxy`, which allows: list / inspect containers,
  read logs, start, stop, restart. Creating, deleting, exec, images, volumes are refused by the proxy.
- The app's own containers cannot be stopped from the app (restart is allowed).
- Every action is logged (`audit` logger -> container log -> Loki / Grafana).

## Development

```bash
cd backend && pip install -r requirements-dev.txt && python -m pytest
cd frontend && npm install && npm run dev   # proxies /api to localhost:8000
```

Deploy: push to `main` in Gitea -> Gitea Actions tests, builds `homelab-control:latest` and restarts the app.


## Chat tab (Agent Studio)

Tab **Chat** (admins only): pick a room of any configured Agent Studio building, chat with it, approve the agents'
actions and answer their questions. The **Vývojář** switch shows every step of a run (agents, delegations in a
manager room, tool calls and results, tokens, cost), nested by who handed the work to whom.

Configuration (env of the app, `stacks/control/.env`): `AGENT_STUDIO_TOKENS=slug=token,…` – one Agent Studio API key
per building (Agent Studio → Můj účet → API klíče), `AGENT_STUDIO_NAMES=slug=Name,…`, optional `AGENT_STUDIO_URL`.
The browser never gets the keys: `/api/chat/*` proxies only to the configured buildings and checks every id.

> Part of my [homelab](https://github.com/JohnythyRed/homelab). Designed, operated and tested by me; code written together with an AI coding agent (Claude Code) and reviewed by me.
