"""Launcher (home screen): service catalog, per-user layouts, status dots, discovery, icons.

Data (in /data/launcher, never in Git):
  catalog.json        services everyone may see (filtered by Authentik groups), admin-managed
  users/<name>.json   each user's own layout: order, categories, favorites, lists, custom links
  dismissed.json      discovered services the admin said "not now" to
  icons/              cached icons from the dashboard-icons set
"""
import json
import re
import threading
import time
import urllib.request
from pathlib import Path

import yaml

from . import config, docker_api

ROOT = config.DATA_DIR / "launcher"
ICON_CDN = "https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons"
TAILNET = config.TAILNET_DOMAIN
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$")
_lock = threading.Lock()

ADMINS = ["authentik Admins"]
FAMILY = ["authentik Admins", "family"]


def _url(host):
    return f"https://{host}.{TAILNET}"


# Categories offered by default (users can rename, reorder, add their own).
DEFAULT_CATEGORIES = [
    {"id": "media", "name": "Média"},
    {"id": "home", "name": "Domácnost"},
    {"id": "ai", "name": "AI"},
    {"id": "monitoring", "name": "Monitoring"},
    {"id": "dev", "name": "Vývoj"},
    {"id": "admin", "name": "Správa"},
]

# Seed catalog (written to catalog.json on first start; after that the file is the source).
DEFAULT_CATALOG = [
    {"id": "jellyfin", "name": "Jellyfin", "url": _url("jellyfin"), "icon": "jellyfin", "category": "media",
     "groups": FAMILY, "containers": ["media-jellyfin-1", "media-ts-jellyfin-1"], "android": "org.jellyfin.mobile",
     "description": "Filmy a seriály"},
    {"id": "sonarr", "name": "Sonarr", "url": _url("sonarr"), "icon": "sonarr", "category": "media", "groups": ADMINS,
     "containers": ["media-sonarr-1", "media-caddy-sonarr-1", "media-ts-sonarr-1"], "description": "Seriály"},
    {"id": "radarr", "name": "Radarr", "url": _url("radarr"), "icon": "radarr", "category": "media", "groups": ADMINS,
     "containers": ["media-radarr-1", "media-caddy-radarr-1", "media-ts-radarr-1"], "description": "Filmy"},
    {"id": "prowlarr", "name": "Prowlarr", "url": _url("prowlarr"), "icon": "prowlarr", "category": "media",
     "groups": ADMINS, "containers": ["media-prowlarr-1", "media-ts-prowlarr-1"], "description": "Indexery"},
    {"id": "bazarr", "name": "Bazarr", "url": _url("bazarr"), "icon": "bazarr", "category": "media", "groups": ADMINS,
     "containers": ["media-bazarr-1", "media-ts-bazarr-1"], "description": "Titulky"},
    {"id": "qbittorrent", "name": "qBittorrent", "url": _url("qbittorrent"), "icon": "qbittorrent", "category": "media",
     "groups": ADMINS, "containers": ["media-qbittorrent-1", "media-ts-qbittorrent-1"], "description": "Stahování"},
    {"id": "vaultwarden", "name": "Hesla", "url": _url("vault"), "icon": "bitwarden", "category": "home",
     "groups": FAMILY, "containers": ["vaultwarden-vaultwarden-1", "vaultwarden-ts-1"], "android": "com.x8bit.bitwarden",
     "description": "Vaultwarden"},
    {"id": "workout", "name": "Cvičení", "url": _url("workout"), "icon": "mono:Cv:#2f9e74", "category": "home",
     "groups": FAMILY, "containers": ["workout-app-1", "workout-ts-1"], "description": "Tréninky"},
    {"id": "agent-studio", "name": "Agent Studio", "url": _url("agent-studio"), "icon": "mono:AS:#7c5cff",
     "category": "ai", "groups": ADMINS, "containers": ["agent-studio-app-1", "agent-studio-ts-1"],
     "description": "Multiagentní appka"},
    {"id": "agent-studio-chat", "name": "Agent Studio – chat", "url": _url("agent-studio") + "/b/hlavni/chat",
     "icon": "mono:Ch:#7c5cff", "category": "ai", "groups": ADMINS,
     "containers": ["agent-studio-app-1", "agent-studio-ts-1"], "description": "Jen chat s agenty"},
    {"id": "n8n", "name": "n8n", "url": _url("n8n"), "icon": "n8n", "category": "ai", "groups": ADMINS,
     "containers": ["n8n-n8n-1", "n8n-ts-1"], "description": "Automatizace"},
    {"id": "litellm", "name": "LiteLLM", "url": _url("llm") + "/ui", "icon": "mono:AI:#e8590c", "category": "ai",
     "groups": ADMINS, "containers": ["litellm-litellm-1", "litellm-ts-1"], "description": "AI brána a útrata"},
    {"id": "grafana", "name": "Grafana", "url": _url("grafana"), "icon": "grafana", "category": "monitoring",
     "groups": ADMINS, "containers": ["monitoring-grafana-1", "monitoring-ts-1"], "description": "Dashboardy a logy"},
    {"id": "gitea", "name": "Gitea", "url": _url("gitea"), "icon": "gitea", "category": "dev", "groups": ADMINS,
     "containers": ["gitea-gitea-1", "gitea-ts-1"], "description": "Repozitáře"},
    {"id": "authentik", "name": "Authentik", "url": _url("auth"), "icon": "authentik", "category": "admin",
     "groups": FAMILY, "containers": ["authentik-server-1", "authentik-ts-1"], "description": "Účty a přihlášení"},
]

DEFAULT_FAVORITES = {"admin": ["jellyfin", "vaultwarden", "grafana", "workout"],
                     "family": ["jellyfin", "workout", "vaultwarden"]}


# ---------------------------------------------------------------- storage
def _read(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    tmp.replace(path)


def catalog() -> list[dict]:
    path = ROOT / "catalog.json"
    with _lock:
        data = _read(path, None)
        if data is None:
            data = DEFAULT_CATALOG
            _write(path, data)
    return data


def save_catalog(items):
    with _lock:
        _write(ROOT / "catalog.json", items)


def visible_tiles(groups) -> list[dict]:
    return [t for t in catalog() if set(t.get("groups", ADMINS)) & set(groups)]


def _user_file(name):
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", name)[:80]
    return ROOT / "users" / f"{safe}.json"


def default_layout(tiles, is_admin):
    cats = [c for c in DEFAULT_CATEGORIES if any(t["category"] == c["id"] for t in tiles)]
    favs = [i for i in DEFAULT_FAVORITES["admin" if is_admin else "family"] if any(t["id"] == i for t in tiles)]
    lists = []
    if any(t["id"] == "jellyfin" for t in tiles):
        lists.append({"id": "vecer", "name": "Večer", "tiles": [i for i in ("jellyfin", "jellyseerr")
                                                                 if any(t["id"] == i for t in tiles)]})
    return {
        "version": 1,
        "categories": [{**c, "collapsed": False} for c in cats],
        "order": {c["id"]: [t["id"] for t in tiles if t["category"] == c["id"]] for c in cats},
        "favorites": favs,
        "lists": lists,
        "tiles": {},  # per-tile overrides: name, icon, hidden
        "custom": [],  # own links: {id, name, url, icon}
    }


def get_layout(name, tiles, is_admin):
    return _read(_user_file(name), None) or default_layout(tiles, is_admin)


MAX_LAYOUT = 200_000


def save_layout(name, layout: dict):
    raw = json.dumps(layout, ensure_ascii=False)
    if len(raw) > MAX_LAYOUT:
        raise ValueError("layout too large")
    for key in ("categories", "order", "favorites", "lists", "tiles", "custom"):
        if key not in layout:
            raise ValueError(f"missing {key}")
    for c in layout["custom"]:
        if not str(c.get("url", "")).startswith(("https://", "http://")):
            raise ValueError("custom link must start with http(s)://")
    layout["version"] = 1
    with _lock:
        _write(_user_file(name), layout)
    return layout


# ---------------------------------------------------------------- help texts
_info_cache = {"mtime": None, "data": {}}


def service_info() -> dict:
    """Help texts per tile id (control/service-info.yml), reloaded when the file changes."""
    try:
        mtime = config.SERVICE_INFO_FILE.stat().st_mtime
    except OSError:
        return {}
    if mtime != _info_cache["mtime"]:
        try:
            data = yaml.safe_load(config.SERVICE_INFO_FILE.read_text()) or {}
        except yaml.YAMLError:
            data = {}
        _info_cache.update(mtime=mtime, data=data if isinstance(data, dict) else {})
    return _info_cache["data"]


def _own_icon(tile_id):
    """Our own drawn icon (frontend/static/icons/<id>.svg) for services without one in dashboard-icons."""
    return (config.STATIC_DIR / "icons" / f"{tile_id}.svg").is_file()


def tile_info(tile, all_tiles, info):
    """Help for one tile: short text, detail, steps, what it needs and what needs it."""
    names = {t["id"]: t for t in all_tiles}
    me = info.get(tile["id"]) or {}
    ref = lambda i: {"id": i, "name": names[i]["name"], "icon": display_icon(names[i])}  # noqa: E731
    needs = [ref(i) for i in me.get("needs") or [] if i in names]
    used_by = [ref(tid) for tid, other in info.items()
               if tid in names and tile["id"] in (other.get("needs") or [])]
    return {
        "short": me.get("short") or tile.get("description") or "",
        "about": me.get("about") or "",
        "steps": [str(s) for s in me.get("steps") or []],
        "needs": needs,
        "used_by": used_by,
        "also": [str(s) for s in me.get("also") or []],
    }


def display_icon(tile):
    icon = tile.get("icon") or ""
    if (not icon or icon.startswith("mono:")) and _own_icon(tile["id"]):
        return f"own:{tile['id']}"
    return icon


# ---------------------------------------------------------------- status
_status_cache = {"at": 0.0, "data": {}}


def container_states():
    if time.time() - _status_cache["at"] > 10:
        try:
            _status_cache["data"] = {c["name"]: c for c in docker_api.list_containers()}
            _status_cache["at"] = time.time()
        except Exception:
            pass
    return _status_cache["data"]


def tile_status(tile):
    names = tile.get("containers") or []
    if not names:
        return "unknown"
    states = container_states()
    if not states:
        return "unknown"
    for n in names:
        c = states.get(n)
        if not c or c["state"] != "running" or c.get("health") == "unhealthy":
            return "down"
    return "ok"


def _sidecar(name):
    """Tailscale sidecars carry the service address; restarting one only drops the connection for a while."""
    return "-ts-" in name or name.endswith("-ts-1") or "-ts_" in name


def restart_targets(tile):
    """Containers to restart for a tile: the broken ones, or (all fine) the main app container."""
    names = tile.get("containers") or []
    states = {c["name"]: c for c in docker_api.list_containers()}
    present = [n for n in names if n in states]
    broken = [n for n in present
              if states[n]["state"] != "running" or states[n].get("health") == "unhealthy"]
    if broken:
        return broken
    main = [n for n in present if not _sidecar(n)]
    return main[:1] or present[:1]


def forget_status():
    _status_cache["at"] = 0.0


# ---------------------------------------------------------------- discovery
_disc_cache = {"at": 0.0, "hosts": []}


def discovered_hosts():
    """Hostnames of Tailscale sidecars (= every service address in the homelab)."""
    if time.time() - _disc_cache["at"] > 300:
        hosts = []
        try:
            for c in docker_api.list_containers():
                if c["service"] == "ts" or c["service"].startswith("ts-"):
                    info = docker_api.hostname(c["name"])
                    if info:
                        hosts.append({"host": info, "stack": c["stack"]})
            _disc_cache.update(at=time.time(), hosts=hosts)
        except Exception:
            pass
    return _disc_cache["hosts"]


def suggestions():
    known = {re.sub(r"^https?://([^/]+).*", r"\1", t["url"]) for t in catalog()}
    dismissed = set(_read(ROOT / "dismissed.json", []))
    out = []
    for h in discovered_hosts():
        fqdn = f"{h['host']}.{TAILNET}"
        if fqdn in known or fqdn in dismissed or h["host"] == "control":
            continue
        out.append({"id": h["host"], "name": h["host"].replace("-", " ").title(), "url": f"https://{fqdn}",
                    "icon": h["host"] if h["host"] in icon_index() else f"mono:{h['host'][:2].title()}:#4c6ef5",
                    "stack": h["stack"]})
    return out


def dismiss(url):
    host = re.sub(r"^https?://([^/]+).*", r"\1", url)
    with _lock:
        d = _read(ROOT / "dismissed.json", [])
        if host not in d:
            d.append(host)
        _write(ROOT / "dismissed.json", d)


# ---------------------------------------------------------------- icons
_icon_index = {"at": 0.0, "names": set(), "svg": set()}
_icon_lock = threading.Lock()


def icon_index():
    with _icon_lock:
        return _icon_index_locked()


def _icon_index_locked():
    if time.time() - _icon_index["at"] > 86400:
        path = ROOT / "icons" / "tree.json"
        try:
            with urllib.request.urlopen(f"{ICON_CDN}/tree.json", timeout=20) as r:
                raw = r.read()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        except Exception:
            raw = path.read_bytes() if path.exists() else b"{}"
        tree = json.loads(raw or b"{}")
        svg = {n[:-4] for n in tree.get("svg", [])}
        png = {n[:-4] for n in tree.get("png", [])}
        _icon_index.update(at=time.time(), names=svg | png, svg=svg)
    return _icon_index["names"]


def search_icons(q, limit=60):
    q = q.strip().lower()
    names = sorted(icon_index())
    hits = [n for n in names if n.startswith(q)] + [n for n in names if q in n and not n.startswith(q)]
    return hits[:limit]


def icon_file(name):
    """Path of a cached icon (downloaded on first use). None if it does not exist."""
    if not NAME_RE.match(name):
        return None
    folder = ROOT / "icons"
    for ext in ("svg", "png"):
        p = folder / f"{name}.{ext}"
        if p.exists():
            return p
    index = icon_index()
    if index and name not in index:
        return None
    ext = "svg" if name in _icon_index["svg"] else "png"
    try:  # first use: download once, then serve from disk
        with urllib.request.urlopen(f"{ICON_CDN}/{ext}/{name}.{ext}", timeout=20) as r:
            data = r.read()
    except Exception:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{name}.{ext}"
    p.write_bytes(data)
    return p
