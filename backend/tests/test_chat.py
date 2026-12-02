"""Chat tab: the API proxies to Agent Studio (faked here) for admins only, with the configured buildings."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import agents, auth, config

ROOM = "a" * 32
CONV = "b" * 32
RUN = "c" * 32
SEEN = []


def fake_studio(request: httpx.Request) -> httpx.Response:
    SEEN.append((request.method, request.url.path, request.headers.get("authorization")))
    path = request.url.path
    if path == "/b/demo/api/rooms":
        return httpx.Response(200, json=[{"id": ROOM, "name": "Prověrka", "description": "x", "strategy": "single",
                                          "agents": [{}]}])
    if path == "/b/demo/api/conversations":
        return httpx.Response(200, json=[{"id": CONV, "room_id": ROOM, "room_name": "Prověrka", "title": "",
                                          "updated_at": "2026-11-17T10:00:00"}])
    if path.startswith("/b/broken/"):
        return httpx.Response(500, text="boom")
    if path == f"/b/demo/api/rooms/{ROOM}/conversations" and request.method == "POST":
        return httpx.Response(201, json={"id": CONV, "room_id": ROOM, "title": ""})
    if path == f"/b/demo/api/conversations/{CONV}/messages":
        return httpx.Response(202, json={"run_id": RUN})
    if path == f"/b/demo/api/runs/{RUN}":
        return httpx.Response(200, json={"run": {"id": RUN, "status": "completed"}, "active": False, "events": [
            {"type": "text_delta", "data": {"text": "a"}},
            {"type": "tool_result", "data": {"content": "x" * 5000}},
        ]})
    return httpx.Response(404, json={"detail": "Not found"})


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    SEEN.clear()
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(auth, "TOKENS_FILE", tmp_path / "tokens.json")
    monkeypatch.setenv("AGENT_STUDIO_TOKENS", "demo=tok-demo,broken=tok-broken")
    monkeypatch.setenv("AGENT_STUDIO_NAMES", "demo=Demo budova")
    transport = httpx.MockTransport(fake_studio)
    monkeypatch.setattr(agents, "_client", lambda: httpx.Client(base_url="http://studio", transport=transport))


@pytest.fixture
def client():
    from app.main import app
    return TestClient(app)


ADMIN = {"X-Authentik-Username": "jan", "X-Authentik-Groups": "authentik Admins|family"}
FAMILY = {"X-Authentik-Username": "family-member", "X-Authentik-Groups": "family"}


def test_admins_only(client):
    assert client.get("/api/chat/rooms").status_code == 401
    assert client.get("/api/chat/rooms", headers=FAMILY).status_code == 403


def test_rooms_with_building_token_and_errors(client):
    r = client.get("/api/chat/rooms", headers=ADMIN).json()
    assert [x["name"] for x in r["rooms"]] == ["Prověrka"] and r["rooms"][0]["building_name"] == "Demo budova"
    assert r["errors"] and r["errors"][0].startswith("broken")
    assert ("GET", "/b/demo/api/rooms", "Bearer tok-demo") in SEEN


def test_chat_flow_and_trimmed_events(client):
    conv = client.post(f"/api/chat/demo/rooms/{ROOM}/conversations", headers=ADMIN).json()
    run = client.post(f"/api/chat/demo/conversations/{conv['id']}/messages", json={"text": "ahoj"}, headers=ADMIN)
    assert run.json() == {"run_id": RUN}
    detail = client.get(f"/api/chat/demo/runs/{RUN}", headers=ADMIN).json()
    assert [e["type"] for e in detail["events"]] == ["tool_result"]  # streaming deltas dropped
    assert len(detail["events"][0]["data"]["content"]) < 4100  # long outputs shortened


def test_only_configured_buildings_and_valid_ids(client):
    assert client.get(f"/api/chat/other/runs/{RUN}", headers=ADMIN).status_code == 404
    assert client.get("/api/chat/demo/runs/..%2Fusers", headers=ADMIN).status_code in (400, 404)
    assert client.post("/api/chat/demo/conversations/xyz/messages", json={"text": "a"}, headers=ADMIN).status_code == 400
    assert not [s for s in SEEN if "users" in s[1]]


def test_all_conversations(client):
    r = client.get("/api/chat/conversations", headers=ADMIN).json()
    assert r["conversations"][0]["room_name"] == "Prověrka" and r["conversations"][0]["building_name"] == "Demo budova"
    assert r["errors"] and r["configured"]
