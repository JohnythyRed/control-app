"""API tests with a fake Docker API and Prometheus (no real Docker needed)."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import auth, config, docker_api, metrics

CONTAINERS = [
    {"Id": "a" * 64, "Names": ["/gitea-gitea-1"], "Image": "gitea/gitea:1", "State": "running",
     "Status": "Up 2 hours (healthy)", "Labels": {"com.docker.compose.project": "gitea", "com.docker.compose.service": "gitea"}},
    {"Id": "b" * 64, "Names": ["/control-app-1"], "Image": "homelab-control", "State": "running",
     "Status": "Up 1 hour", "Labels": {"com.docker.compose.project": "control", "com.docker.compose.service": "app"}},
]
CALLS = []


def fake_docker(request: httpx.Request) -> httpx.Response:
    CALLS.append((request.method, request.url.path))
    path = request.url.path
    if path == "/containers/json":
        return httpx.Response(200, json=CONTAINERS)
    for c in CONTAINERS:
        name = c["Names"][0][1:]
        if path == f"/containers/{name}/json":
            return httpx.Response(200, json={"Id": c["Id"], "Name": "/" + name, "RestartCount": 0,
                                              "State": {"Status": "running", "StartedAt": "2026-11-13T03:34:50.1Z"},
                                              "Config": {"Labels": c["Labels"], "Image": c["Image"]}, "HostConfig": {"Memory": 0}})
        if path == f"/containers/{name}/logs":
            line = b"2026-11-13T05:00:00Z hello\n"
            return httpx.Response(200, content=b"\x01\x00\x00\x00" + len(line).to_bytes(4, "big") + line)
        if path.startswith(f"/containers/{name}/") and request.method == "POST":
            return httpx.Response(204)
    return httpx.Response(404, json={"message": "no such container"})


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    CALLS.clear()
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(auth, "TOKENS_FILE", tmp_path / "tokens.json")
    links = tmp_path / "links.yml"
    links.write_text("- {name: Gitea, url: 'https://gitea.example'}\n")
    monkeypatch.setattr(config, "LINKS_FILE", links)
    transport = httpx.MockTransport(fake_docker)
    monkeypatch.setattr(docker_api, "_client", lambda: httpx.Client(base_url="http://docker", transport=transport))
    monkeypatch.setattr(metrics, "per_container", lambda: {"gitea-gitea-1": {"memory_bytes": 100}})


@pytest.fixture
def client():
    from app.main import app
    return TestClient(app)


ADMIN = {"X-Authentik-Username": "jan", "X-Authentik-Groups": "authentik Admins|family"}


def test_requires_login(client):
    assert client.get("/api/services").status_code == 401
    assert client.get("/api/health").status_code == 200


def test_non_admin_rejected(client):
    r = client.get("/api/services", headers={"X-Authentik-Username": "family-member", "X-Authentik-Groups": "family"})
    assert r.status_code == 403


def test_list_services(client):
    r = client.get("/api/services", headers=ADMIN)
    assert r.status_code == 200
    s = r.json()["services"]
    assert [x["name"] for x in s] == ["control-app-1", "gitea-gitea-1"]
    assert s[1]["health"] == "healthy" and s[1]["memory_bytes"] == 100


def test_logs(client):
    r = client.get("/api/services/gitea-gitea-1/logs?lines=100", headers=ADMIN)
    assert r.json()["lines"] == ["2026-11-13T05:00:00Z hello"]
    assert client.get("/api/services/nope/logs", headers=ADMIN).status_code == 404


def test_restart_and_audit(client):
    r = client.post("/api/services/gitea-gitea-1/restart", headers=ADMIN)
    assert r.status_code == 200 and r.json()["by"] == "jan"
    assert ("POST", "/containers/gitea-gitea-1/restart") in CALLS


def test_cannot_stop_protected(client):
    r = client.post("/api/services/control-app-1/stop", headers=ADMIN)
    assert r.status_code == 409
    assert not any(m == "POST" for m, _ in CALLS)


def test_unknown_action_rejected(client):
    assert client.post("/api/services/gitea-gitea-1/remove", headers=ADMIN).status_code == 422


def test_tokens_scopes(client):
    read = auth.create_token("ai-read", "read")
    ctl = auth.create_token("ai-ctl", "control")
    assert client.get("/api/services", headers={"Authorization": f"Bearer {read}"}).status_code == 200
    assert client.post("/api/services/gitea-gitea-1/restart", headers={"Authorization": f"Bearer {read}"}).status_code == 403
    assert client.post("/api/services/gitea-gitea-1/restart", headers={"Authorization": f"Bearer {ctl}"}).status_code == 200
    assert client.get("/api/services", headers={"Authorization": "Bearer wrong"}).status_code == 401
    stored = json.loads(auth.TOKENS_FILE.read_text())
    assert read not in json.dumps(stored)  # only hashes are stored
    assert auth.revoke_token("ai-read")
    assert client.get("/api/services", headers={"Authorization": f"Bearer {read}"}).status_code == 401


def test_links(client):
    assert client.get("/api/links", headers=ADMIN).json()["links"][0]["name"] == "Gitea"


def test_openapi(client):
    paths = client.get("/api/openapi.json").json()["paths"]
    assert "/api/services/{name}/{action}" in paths


class _Resp:
    def __init__(self, data):
        self._d = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._d


def test_every_chart_key_is_served_with_preset_and_own_range(monkeypatch):
    """All charts the Grafy page asks for must exist (power and cost were missing -> the whole page failed)."""
    from fastapi.testclient import TestClient
    from app.main import app
    seen = []

    def fake_get(url, params=None, timeout=None):
        seen.append(params)
        return _Resp({"data": {"result": [{"metric": {}, "values": [[params["start"], "1.5"]]}]}})

    monkeypatch.setattr(metrics.httpx, "get", fake_get)
    monkeypatch.setattr(auth, "_load_tokens", lambda: [{"name": "t", "scope": "read", "sha256": auth._hash("tok")}])
    c = TestClient(app)
    h = {"Authorization": "Bearer tok"}
    for key in metrics.SERIES:
        assert c.get(f"/api/metrics/{key}?range=7d", headers=h).status_code == 200, key
    r = c.get("/api/metrics/power?start=1000&end=5000", headers=h).json()
    assert (r["start"], r["end"]) == (1000, 5000)
    # windows longer than Prometheus keeps are cut to 31 days
    r = c.get("/api/metrics/cpu?start=0&end=100000000", headers=h).json()
    assert r["end"] - r["start"] == metrics.MAX_SPAN
    assert c.get("/api/metrics/cpu?start=5000&end=1000", headers=h).status_code == 400
    assert c.get("/api/metrics/nope", headers=h).status_code == 404
