"""Chat with Agent Studio rooms from the mobile app (tab "Chat").

The app talks to Agent Studio's REST API with one API token per building (env AGENT_STUDIO_TOKENS,
"slug=token,slug=token"). Only homelab admins (scope `control`) can use it. The browser never sees the tokens:
every call goes through these endpoints, which accept only the configured buildings and well-formed ids.

Run events are passed on for the developer view, without the streaming deltas and with long texts shortened.
"""
import os
import re
from typing import Any

import httpx
from fastapi import HTTPException

URL = os.environ.get("AGENT_STUDIO_URL", "https://agent-studio.<tailnet>.ts.net").rstrip("/")
ID = re.compile(r"^[a-f0-9]{12,32}$")  # object ids: 32 hex; approval / question ids: 12 hex
SKIP_EVENTS = {"text_delta", "thinking_delta"}
MAX_TEXT = 4000


def _pairs(value: str) -> dict[str, str]:
    out = {}
    for item in value.split(","):
        key, _, val = item.strip().partition("=")
        if key.strip() and val.strip():
            out[key.strip()] = val.strip()
    return out


def tokens() -> dict[str, str]:
    return _pairs(os.environ.get("AGENT_STUDIO_TOKENS", ""))


def names() -> dict[str, str]:
    return _pairs(os.environ.get("AGENT_STUDIO_NAMES", ""))


def _client() -> httpx.Client:
    return httpx.Client(base_url=URL, timeout=30)


def _check(building: str, *ids: str) -> str:
    token = tokens().get(building)
    if token is None:
        raise HTTPException(404, "Unknown building")
    for i in ids:
        if not ID.match(i or ""):
            raise HTTPException(400, "Invalid id")
    return token


def call(building: str, method: str, path: str, json: dict | None = None) -> Any:
    token = _check(building)
    try:
        with _client() as cl:
            r = cl.request(method, f"/b/{building}/api{path}", json=json, headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Agent Studio není dostupné: {e}") from e
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = None
        raise HTTPException(r.status_code if r.status_code < 500 else 502, detail or f"Agent Studio: chyba {r.status_code}")
    return r.json() if r.content else {}


def rooms() -> dict[str, Any]:
    """All rooms of all configured buildings (a building that fails is reported, the rest still work)."""
    out, errors = [], []
    labels = names()
    for building in tokens():
        try:
            for room in call(building, "GET", "/rooms"):
                out.append({
                    "building": building,
                    "building_name": labels.get(building, building),
                    "id": room["id"],
                    "name": room["name"],
                    "description": room.get("description", ""),
                    "strategy": room.get("strategy", ""),
                    "agents": len(room.get("agents") or []),
                })
        except HTTPException as e:
            errors.append(f"{labels.get(building, building)}: {e.detail}")
    return {"rooms": out, "errors": errors, "configured": bool(tokens())}


def _short(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_TEXT:
        return value[:MAX_TEXT] + f" … (+{len(value) - MAX_TEXT} znaků)"
    if isinstance(value, dict):
        return {k: _short(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_short(v) for v in value[:50]]
    return value


def run(building: str, run_id: str) -> dict[str, Any]:
    _check(building, run_id)
    data = call(building, "GET", f"/runs/{run_id}")
    data["events"] = [_short(e) for e in data.get("events", []) if e.get("type") not in SKIP_EVENTS]
    return data


def conversations() -> dict[str, Any]:
    """The caller's chats in all configured buildings, newest first (needs Agent Studio's GET /api/conversations)."""
    out, errors = [], []
    labels = names()
    for building in tokens():
        try:
            for c in call(building, "GET", "/conversations?limit=200"):
                out.append({
                    "building": building,
                    "building_name": labels.get(building, building),
                    "id": c["id"],
                    "room_id": c["room_id"],
                    "room_name": c.get("room_name", ""),
                    "title": c.get("title", ""),
                    "updated_at": c.get("updated_at", ""),
                })
        except HTTPException as e:
            errors.append(f"{labels.get(building, building)}: {e.detail}")
    out.sort(key=lambda c: c["updated_at"], reverse=True)
    return {"conversations": out, "errors": errors, "configured": bool(tokens())}
