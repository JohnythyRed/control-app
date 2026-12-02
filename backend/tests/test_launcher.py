"""Launcher tests: access per Authentik group, per-user layouts, discovery, icons (no network, no Docker)."""
import pytest
from fastapi.testclient import TestClient

from app import config, docker_api, launcher

ADMIN = {"X-Authentik-Username": "jan", "X-Authentik-Groups": "authentik Admins"}
FAMILY = {"X-Authentik-Username": "family-member", "X-Authentik-Groups": "family"}
STRANGER = {"X-Authentik-Username": "host", "X-Authentik-Groups": "guests"}

CONTAINERS = [
    {"name": "media-jellyfin-1", "stack": "media", "service": "jellyfin", "state": "running", "health": "healthy"},
    {"name": "media-ts-jellyfin-1", "stack": "media", "service": "ts-jellyfin", "state": "running", "health": None},
    {"name": "monitoring-grafana-1", "stack": "monitoring", "service": "grafana", "state": "exited", "health": None},
    {"name": "seerr-ts-1", "stack": "seerr", "service": "ts", "state": "running", "health": None},
]
HOSTS = {"media-ts-jellyfin-1": "jellyfin", "seerr-ts-1": "jellyseerr"}


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(launcher, "ROOT", tmp_path / "launcher")
    monkeypatch.setattr(docker_api, "list_containers", lambda: CONTAINERS)
    monkeypatch.setattr(docker_api, "hostname", lambda n: HOSTS.get(n))
    monkeypatch.setattr(launcher, "icon_index", lambda: {"jellyfin", "jellyseerr", "grafana"})
    launcher._status_cache.update(at=0.0, data={})
    launcher._disc_cache.update(at=0.0, hosts=[])


@pytest.fixture
def client():
    from app.main import app
    return TestClient(app)


def test_family_sees_only_family_tiles(client):
    ids = {t["id"] for t in client.get("/api/launcher", headers=FAMILY).json()["tiles"]}
    assert {"jellyfin", "vaultwarden", "workout"} <= ids
    assert "grafana" not in ids and "sonarr" not in ids


def test_admin_sees_everything_with_status(client):
    d = client.get("/api/launcher", headers=ADMIN).json()
    tiles = {t["id"]: t for t in d["tiles"]}
    assert tiles["jellyfin"]["status"] == "ok"
    assert tiles["grafana"]["status"] == "down"
    assert d["me"] == {"name": "jan", "is_admin": True}


def test_family_cannot_control_or_monitor(client):
    assert client.get("/api/services", headers=FAMILY).status_code == 403
    assert client.post("/api/services/media-jellyfin-1/restart", headers=FAMILY).status_code == 403
    assert client.get("/api/metrics/overview", headers=FAMILY).status_code == 403
    assert client.post("/api/launcher/catalog", headers=FAMILY,
                       json={"id": "x", "name": "x", "url": "https://x"}).status_code == 403


def test_stranger_rejected(client):
    assert client.get("/api/launcher", headers=STRANGER).status_code == 403


def test_layouts_are_per_user(client):
    lay = client.get("/api/launcher", headers=FAMILY).json()["layout"]
    lay["favorites"] = ["jellyfin"]
    lay["custom"] = [{"id": "c1", "name": "Nákup", "url": "https://example.com", "icon": "mono:Ná:#e64980"}]
    assert client.put("/api/launcher/layout", headers=FAMILY, json={"layout": lay}).status_code == 200
    assert client.get("/api/launcher", headers=FAMILY).json()["layout"]["favorites"] == ["jellyfin"]
    assert client.get("/api/launcher", headers=ADMIN).json()["layout"]["favorites"] != ["jellyfin"]


def test_layout_rejects_bad_links(client):
    lay = client.get("/api/launcher", headers=FAMILY).json()["layout"]
    lay["custom"] = [{"id": "c1", "name": "x", "url": "javascript:alert(1)"}]
    assert client.put("/api/launcher/layout", headers=FAMILY, json={"layout": lay}).status_code == 400


def test_discovery_and_confirm(client):
    sug = client.get("/api/launcher", headers=ADMIN).json()["suggestions"]
    assert [s["id"] for s in sug] == ["jellyseerr"]  # jellyfin is already in the catalog
    assert client.get("/api/launcher", headers=FAMILY).json()["suggestions"] == []
    r = client.post("/api/launcher/catalog", headers=ADMIN,
                    json={"id": "jellyseerr", "name": "Jellyseerr", "url": sug[0]["url"], "icon": "jellyseerr",
                          "category": "media", "family": True})
    assert r.status_code == 200
    assert "jellyseerr" in {t["id"] for t in client.get("/api/launcher", headers=FAMILY).json()["tiles"]}
    assert client.get("/api/launcher", headers=ADMIN).json()["suggestions"] == []


def test_dismiss(client):
    url = client.get("/api/launcher", headers=ADMIN).json()["suggestions"][0]["url"]
    client.post("/api/launcher/dismiss", headers=ADMIN, json={"url": url})
    assert client.get("/api/launcher", headers=ADMIN).json()["suggestions"] == []


def test_icon_name_is_validated(client):
    assert client.get("/api/launcher/icon/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/launcher/icon/not-in-index").status_code == 404


def test_help_texts_and_dependents(client, tmp_path, monkeypatch):
    f = tmp_path / "info.yml"
    f.write_text("jellyfin:\n  short: Filmy\n  steps: [a, b]\n"
                 "jellyseerr:\n  needs: [jellyfin, unknown]\n")
    monkeypatch.setattr(config, "SERVICE_INFO_FILE", f)
    launcher._info_cache.update(mtime=None, data={})
    launcher.save_catalog(launcher.DEFAULT_CATALOG + [
        {"id": "jellyseerr", "name": "Jellyseerr", "url": "https://x", "icon": "", "category": "media",
         "groups": launcher.FAMILY}])
    tiles = {t["id"]: t for t in client.get("/api/launcher", headers=FAMILY).json()["tiles"]}
    assert tiles["jellyfin"]["info"]["short"] == "Filmy"
    assert tiles["jellyfin"]["info"]["steps"] == ["a", "b"]
    assert [d["id"] for d in tiles["jellyfin"]["info"]["used_by"]] == ["jellyseerr"]
    assert [d["id"] for d in tiles["jellyseerr"]["info"]["needs"]] == ["jellyfin"]  # unknown ids dropped
    # no help text: falls back to the catalog description
    assert tiles["vaultwarden"]["info"]["short"] == "Vaultwarden"


def test_own_icon_replaces_monogram(client, tmp_path, monkeypatch):
    (tmp_path / "static" / "icons").mkdir(parents=True)
    (tmp_path / "static" / "icons" / "workout.svg").write_text("<svg/>")
    monkeypatch.setattr(config, "STATIC_DIR", tmp_path / "static")
    tiles = {t["id"]: t for t in client.get("/api/launcher", headers=FAMILY).json()["tiles"]}
    assert tiles["workout"]["icon"] == "own:workout"
    assert tiles["jellyfin"]["icon"] == "jellyfin"


def test_restart_from_tile(client, monkeypatch):
    done = []
    monkeypatch.setattr(docker_api, "action", lambda n, a: done.append((n, a)))
    # Grafana's app container is down -> only it is restarted
    r = client.post("/api/launcher/tiles/grafana/restart", headers=ADMIN)
    assert r.status_code == 200 and done == [("monitoring-grafana-1", "restart")]
    # all fine -> the main container, never the Tailscale sidecar
    done.clear()
    assert client.post("/api/launcher/tiles/jellyfin/restart", headers=ADMIN).json()["restarted"] == ["media-jellyfin-1"]
    # family may not restart, and sees no restart flag
    assert client.post("/api/launcher/tiles/jellyfin/restart", headers=FAMILY).status_code == 403
    tiles = client.get("/api/launcher", headers=FAMILY).json()["tiles"]
    assert all("restartable" not in t for t in tiles)
    assert client.post("/api/launcher/tiles/nope/restart", headers=ADMIN).status_code == 404
