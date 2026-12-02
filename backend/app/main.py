"""Homelab control - REST API + mobile PWA.

API docs (OpenAPI): /api/docs   Machine-readable: /api/openapi.json
"""
import logging
import re
from pathlib import Path
from typing import Literal

import httpx
import yaml
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agents, auth, config, docker_api, jarvis, launcher, metrics
from .auth import Caller

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
audit = logging.getLogger("audit")

app = FastAPI(
    title="Homelab control API",
    version="1.0.0",
    description="Status and control of the homelab Docker services. "
    "Browser: logged in via Authentik. Scripts / AI: `Authorization: Bearer <token>` "
    "(scope `read` or `control`).",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


class ActionResult(BaseModel):
    name: str
    action: str
    state: str | None
    by: str


def _docker_error(e: Exception):
    raise HTTPException(502, f"Docker API error: {e}") from e


@app.get("/api/health", tags=["system"])
def health():
    """Liveness check (no login needed)."""
    return {"ok": True}


@app.get("/api/me", tags=["system"])
def me(caller: Caller = Depends(auth.current_caller)):
    """Who is calling and what they may do."""
    return {"name": caller.name, "scope": caller.scope, "via": caller.via}


@app.get("/api/services", tags=["services"])
def services(caller: Caller = Depends(auth.require("read"))):
    """All containers with state, health and current CPU / RAM."""
    try:
        items = docker_api.list_containers()
    except httpx.HTTPError as e:
        _docker_error(e)
    usage = metrics.per_container()
    for it in items:
        it.update(usage.get(it["name"], {}))
    return {"services": items}


@app.get("/api/services/{name}", tags=["services"])
def service(name: str, caller: Caller = Depends(auth.require("read"))):
    """Details of one container."""
    try:
        info = docker_api.get_container(name)
    except httpx.HTTPError as e:
        _docker_error(e)
    if not info:
        raise HTTPException(404, "No such container")
    info.update(metrics.per_container().get(name, {}))
    return info


@app.get("/api/services/{name}/logs", tags=["services"])
def service_logs(name: str, lines: int = Query(100, ge=1, le=config.MAX_LOG_LINES),
                 caller: Caller = Depends(auth.require("read"))):
    """Last N log lines (default 100) with timestamps."""
    try:
        return {"name": name, "lines": docker_api.logs(name, lines)}
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            raise HTTPException(404, "No such container") from e
        _docker_error(e)
    except httpx.HTTPError as e:
        _docker_error(e)


@app.post("/api/services/{name}/{action}", tags=["services"], response_model=ActionResult)
def service_action(name: str, action: Literal["start", "stop", "restart"],
                   caller: Caller = Depends(auth.require("control"))):
    """Start, stop or restart a container. Needs scope `control`."""
    if action == "stop" and name in config.PROTECTED:
        raise HTTPException(409, "This container keeps the control app running and cannot be stopped from here")
    try:
        if not docker_api.get_container(name):
            raise HTTPException(404, "No such container")
        audit.info("user=%s via=%s action=%s container=%s", caller.name, caller.via, action, name)
        docker_api.action(name, action)
        state = (docker_api.get_container(name) or {}).get("state")
    except httpx.HTTPError as e:
        _docker_error(e)
    return ActionResult(name=name, action=action, state=state, by=caller.name)


@app.get("/api/metrics/overview", tags=["metrics"])
def metrics_overview(caller: Caller = Depends(auth.require("read"))):
    """Current CPU, RAM, disks, temperature, network."""
    return metrics.overview()


@app.get("/api/metrics/{key}", tags=["metrics"])
def metrics_series(key: str,
                   range: Literal["1h", "6h", "24h", "7d"] | None = None,
                   start: float | None = Query(None, description="unix seconds; with end instead of range"),
                   end: float | None = Query(None, description="unix seconds"),
                   caller: Caller = Depends(auth.require("read"))):
    """Time series for charts: a preset range, or an own window start..end (max 31 days, Prometheus keeps 30)."""
    if key not in metrics.SERIES:
        raise HTTPException(404, f"Unknown chart, use one of: {', '.join(metrics.SERIES)}")
    try:
        return metrics.series(key, range, start, end)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Prometheus error: {e}") from e


@app.get("/api/links", tags=["links"])
def links(caller: Caller = Depends(auth.require("read"))):
    """Links to the homelab web apps (from links.yml in the stacks repo)."""
    try:
        return {"links": yaml.safe_load(config.LINKS_FILE.read_text()) or []}
    except FileNotFoundError:
        return {"links": []}


# ---------- Chat with Agent Studio rooms - admins only ----------
class ChatMessage(BaseModel):
    text: str


class ApprovalIn(BaseModel):
    approved: bool


class AnswerIn(BaseModel):
    answer: str


@app.get("/api/chat/rooms", tags=["chat"])
def chat_rooms(caller: Caller = Depends(auth.require("control"))):
    """Rooms of the Agent Studio buildings this app has a token for."""
    return agents.rooms()


@app.get("/api/chat/conversations", tags=["chat"])
def chat_all_conversations(caller: Caller = Depends(auth.require("control"))):
    """All chats across the configured buildings (organizations), newest first."""
    return agents.conversations()


@app.get("/api/chat/{building}/rooms/{room_id}/conversations", tags=["chat"])
def chat_conversations(building: str, room_id: str, caller: Caller = Depends(auth.require("control"))):
    agents._check(building, room_id)
    return agents.call(building, "GET", f"/rooms/{room_id}/conversations")


@app.post("/api/chat/{building}/rooms/{room_id}/conversations", tags=["chat"])
def chat_new_conversation(building: str, room_id: str, caller: Caller = Depends(auth.require("control"))):
    agents._check(building, room_id)
    return agents.call(building, "POST", f"/rooms/{room_id}/conversations", json={})


@app.get("/api/chat/{building}/conversations/{conv_id}", tags=["chat"])
def chat_conversation(building: str, conv_id: str, caller: Caller = Depends(auth.require("control"))):
    agents._check(building, conv_id)
    return agents.call(building, "GET", f"/conversations/{conv_id}")


@app.post("/api/chat/{building}/conversations/{conv_id}/messages", tags=["chat"])
def chat_send(building: str, conv_id: str, body: ChatMessage, caller: Caller = Depends(auth.require("control"))):
    agents._check(building, conv_id)
    if not body.text.strip():
        raise HTTPException(400, "Prázdná zpráva")
    audit.info("chat %s/%s by %s", building, conv_id, caller.name)
    return agents.call(building, "POST", f"/conversations/{conv_id}/messages", json={"text": body.text[:20000]})


@app.get("/api/chat/{building}/runs/{run_id}", tags=["chat"])
def chat_run(building: str, run_id: str, caller: Caller = Depends(auth.require("control"))):
    """A run's status and its steps (for the developer view)."""
    return agents.run(building, run_id)


@app.post("/api/chat/{building}/runs/{run_id}/cancel", tags=["chat"])
def chat_cancel(building: str, run_id: str, caller: Caller = Depends(auth.require("control"))):
    agents._check(building, run_id)
    return agents.call(building, "POST", f"/runs/{run_id}/cancel")


@app.post("/api/chat/{building}/runs/{run_id}/approvals/{approval_id}", tags=["chat"])
def chat_approve(building: str, run_id: str, approval_id: str, body: ApprovalIn,
                 caller: Caller = Depends(auth.require("control"))):
    agents._check(building, run_id, approval_id)
    audit.info("chat approval %s %s by %s", approval_id, body.approved, caller.name)
    return agents.call(building, "POST", f"/runs/{run_id}/approvals/{approval_id}", json={"approved": body.approved})


@app.post("/api/chat/{building}/runs/{run_id}/questions/{question_id}", tags=["chat"])
def chat_answer(building: str, run_id: str, question_id: str, body: AnswerIn,
                caller: Caller = Depends(auth.require("control"))):
    agents._check(building, run_id, question_id)
    return agents.call(building, "POST", f"/runs/{run_id}/questions/{question_id}", json={"answer": body.answer})


# ---------- Launcher (home screen) - admins and family ----------
class SpeakIn(BaseModel):
    text: str


@app.post("/api/jarvis/stt", tags=["jarvis"])
async def jarvis_stt(request: Request, caller: Caller = Depends(auth.require("control"))):
    """Speech (raw audio body, e.g. audio/webm from the browser) -> text, for the Jarvis pop-up."""
    audio = await request.body()
    return await run_in_threadpool(jarvis.stt, audio, request.headers.get("content-type", ""))


@app.post("/api/jarvis/tts", tags=["jarvis"])
def jarvis_tts(body: SpeakIn, caller: Caller = Depends(auth.require("control"))):
    """Text -> speech (MP3) for the Jarvis pop-up."""
    audio, ctype = jarvis.tts(body.text)
    return Response(audio, media_type=ctype, headers={"Cache-Control": "no-store"})


@app.get("/api/launcher", tags=["launcher"])
def launcher_get(caller: Caller = Depends(auth.require("launcher"))):
    """Everything the home screen needs: visible services with status, the caller's layout,
    and (admins) newly discovered services."""
    if caller.via != "authentik":
        raise HTTPException(403, "The launcher needs a logged-in user")
    tiles = launcher.visible_tiles(caller.groups)
    info = launcher.service_info()
    out = [{k: t.get(k) for k in ("id", "name", "url", "category", "android", "description")} |
           {"icon": launcher.display_icon(t), "status": launcher.tile_status(t),
            "info": launcher.tile_info(t, tiles, info)} |
           ({"restartable": bool(t.get("containers"))} if caller.is_admin else {}) for t in tiles]
    return {
        "me": {"name": caller.name, "is_admin": caller.is_admin},
        "default_categories": launcher.DEFAULT_CATEGORIES,
        "tiles": out,
        "layout": launcher.get_layout(caller.name, tiles, caller.is_admin),
        "suggestions": launcher.suggestions() if caller.is_admin else [],
    }


class LayoutBody(BaseModel):
    layout: dict


@app.put("/api/launcher/layout", tags=["launcher"])
def launcher_save(body: LayoutBody, caller: Caller = Depends(auth.require("launcher"))):
    """Save the caller's own layout (stored on the server, same on every device)."""
    if caller.via != "authentik":
        raise HTTPException(403, "The launcher needs a logged-in user")
    try:
        return {"layout": launcher.save_layout(caller.name, body.layout)}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/launcher/tiles/{tile_id}/restart", tags=["launcher"])
def launcher_restart(tile_id: str, caller: Caller = Depends(auth.require("control"))):
    """Restart a service from its home screen tile: its broken containers, or the main one when all run."""
    tile = next((t for t in launcher.catalog() if t["id"] == tile_id), None)
    if not tile or not tile.get("containers"):
        raise HTTPException(404, "This tile has no containers to restart")
    try:
        targets = launcher.restart_targets(tile)
        if not targets:
            raise HTTPException(404, "None of the containers of this service exist")
        for name in targets:
            audit.info("user=%s via=%s action=restart container=%s (tile %s)", caller.name, caller.via, name, tile_id)
            docker_api.action(name, "restart")
    except httpx.HTTPError as e:
        _docker_error(e)
    launcher.forget_status()
    return {"restarted": targets, "status": launcher.tile_status(tile)}


class CatalogItem(BaseModel):
    id: str
    name: str
    url: str
    icon: str = ""
    category: str = "admin"
    family: bool = False


@app.post("/api/launcher/catalog", tags=["launcher"])
def launcher_add(item: CatalogItem, caller: Caller = Depends(auth.require("control"))):
    """Admin confirms a discovered service (or adds one for everybody)."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", item.id) or not item.url.startswith("https://"):
        raise HTTPException(400, "Invalid id or url")
    items = [t for t in launcher.catalog() if t["id"] != item.id]
    items.append({"id": item.id, "name": item.name, "url": item.url, "icon": item.icon, "category": item.category,
                  "groups": launcher.FAMILY if item.family else launcher.ADMINS, "containers": []})
    launcher.save_catalog(items)
    audit.info("user=%s added service %s (%s)", caller.name, item.id, item.url)
    return {"ok": True}


class DismissBody(BaseModel):
    url: str


@app.post("/api/launcher/dismiss", tags=["launcher"])
def launcher_dismiss(body: DismissBody, caller: Caller = Depends(auth.require("control"))):
    launcher.dismiss(body.url)
    return {"ok": True}


@app.get("/api/launcher/icons", tags=["launcher"])
def launcher_icons(q: str = Query("", max_length=40), caller: Caller = Depends(auth.require("launcher"))):
    """Search the dashboard-icons set."""
    return {"icons": launcher.search_icons(q) if q else []}


@app.get("/api/launcher/icon/{name}", include_in_schema=False)
def launcher_icon(name: str):
    """Icon file (public: needed before login for the offline home screen; icons are not secret)."""
    p = launcher.icon_file(name)
    if not p:
        raise HTTPException(404)
    return FileResponse(p, media_type="image/svg+xml" if p.suffix == ".svg" else "image/png",
                        headers={"Cache-Control": "public, max-age=604800"})


# ---------- PWA (built SvelteKit app) ----------
if config.STATIC_DIR.is_dir():
    app.mount("/_app", StaticFiles(directory=config.STATIC_DIR / "_app"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        file = (config.STATIC_DIR / path).resolve()
        if path and file.is_file() and config.STATIC_DIR.resolve() in file.parents:
            return FileResponse(file, headers={"Cache-Control": "no-cache"} if path == "sw.js" else None)
        return FileResponse(config.STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})
