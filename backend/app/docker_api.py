"""Docker access through docker-socket-proxy.

The proxy only allows: list / inspect containers, read logs, start, stop, restart.
Everything else (create, delete, exec, images, volumes, ...) is refused by the proxy itself,
so even a bug here cannot do more.
"""
import struct
from datetime import datetime, timezone

import httpx

from . import config

ACTIONS = ("start", "stop", "restart")


def _client() -> httpx.Client:
    return httpx.Client(base_url=config.DOCKER_URL, timeout=30)


def _parse_time(value: str | None) -> str | None:
    if not value or value.startswith("0001-"):
        return None
    head, _, frac = value.rstrip("Z").partition(".")
    return datetime.fromisoformat(head).replace(tzinfo=timezone.utc).isoformat()


def _summary(c: dict) -> dict:
    labels = c.get("Labels") or {}
    status = c.get("Status", "")
    health = None
    if "(healthy)" in status:
        health = "healthy"
    elif "(unhealthy)" in status:
        health = "unhealthy"
    elif "(health: starting)" in status:
        health = "starting"
    return {
        "name": (c.get("Names") or ["?"])[0].lstrip("/"),
        "id": c["Id"][:12],
        "stack": labels.get("com.docker.compose.project", ""),
        "service": labels.get("com.docker.compose.service", ""),
        "image": c.get("Image", ""),
        "state": c.get("State", ""),  # running, exited, restarting, paused, created, dead
        "status": status,  # human text, e.g. "Up 3 hours (healthy)"
        "health": health,
        "protected": (c.get("Names") or ["?"])[0].lstrip("/") in config.PROTECTED,
    }


def list_containers() -> list[dict]:
    with _client() as cl:
        r = cl.get("/containers/json", params={"all": "true"})
        r.raise_for_status()
        return sorted((_summary(c) for c in r.json()), key=lambda s: (s["stack"], s["name"]))


def get_container(name: str) -> dict | None:
    with _client() as cl:
        r = cl.get(f"/containers/{name}/json")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        info = r.json()
    state = info.get("State", {})
    labels = (info.get("Config") or {}).get("Labels") or {}
    return {
        "name": info["Name"].lstrip("/"),
        "id": info["Id"][:12],
        "stack": labels.get("com.docker.compose.project", ""),
        "service": labels.get("com.docker.compose.service", ""),
        "image": (info.get("Config") or {}).get("Image", ""),
        "state": state.get("Status"),
        "health": (state.get("Health") or {}).get("Status"),
        "started_at": _parse_time(state.get("StartedAt")),
        "finished_at": _parse_time(state.get("FinishedAt")),
        "exit_code": state.get("ExitCode"),
        "oom_killed": state.get("OOMKilled"),
        "restart_count": info.get("RestartCount", 0),
        "memory_limit_bytes": (info.get("HostConfig") or {}).get("Memory") or None,
        "protected": info["Name"].lstrip("/") in config.PROTECTED,
    }


def action(name: str, what: str) -> None:
    if what not in ACTIONS:
        raise ValueError(what)
    with _client() as cl:
        r = cl.post(f"/containers/{name}/{what}", params={"t": 20} if what != "start" else None, timeout=60)
        if r.status_code not in (204, 304):
            r.raise_for_status()


def _demux(raw: bytes) -> list[str]:
    """Docker log stream: 8-byte header (stream, 0, 0, 0, size) + payload, repeated.
    Containers with a TTY send plain text instead."""
    if not raw or raw[0] not in (0, 1, 2) or raw[1:4] != b"\x00\x00\x00":
        return raw.decode(errors="replace").splitlines()
    out, i = [], 0
    while i + 8 <= len(raw):
        size = struct.unpack(">I", raw[i + 4 : i + 8])[0]
        out.append(raw[i + 8 : i + 8 + size].decode(errors="replace"))
        i += 8 + size
    return "".join(out).splitlines()


def logs(name: str, lines: int) -> list[str]:
    lines = max(1, min(lines, config.MAX_LOG_LINES))
    with _client() as cl:
        r = cl.get(f"/containers/{name}/logs",
                   params={"stdout": "true", "stderr": "true", "tail": str(lines), "timestamps": "true"})
        r.raise_for_status()
        return _demux(r.content)[-lines:]


def hostname(name: str) -> str | None:
    """Configured hostname of a container (for Tailscale sidecars = the service's MagicDNS name)."""
    with _client() as cl:
        r = cl.get(f"/containers/{name}/json")
        if r.status_code != 200:
            return None
        return ((r.json().get("Config") or {}).get("Hostname")) or None
