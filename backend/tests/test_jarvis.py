"""Jarvis pop-up voice: STT / TTS go through the voice bridge (faked), admins only, token stays on the server."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import auth, config, jarvis

SEEN = []


def fake_bridge(request: httpx.Request) -> httpx.Response:
    SEEN.append((request.url.path, request.headers.get("authorization"), request.headers.get("content-type"),
                 request.content[:10]))
    if request.url.path == "/stt":
        return httpx.Response(200, json={"text": "Jaký je stav PC?"})
    if request.url.path == "/tts":
        return httpx.Response(200, content=b"ID3....", headers={"content-type": "audio/mpeg"})
    return httpx.Response(404)


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    SEEN.clear()
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(auth, "TOKENS_FILE", tmp_path / "tokens.json")
    monkeypatch.setenv("JARVIS_VOICE_TOKEN", "voice-tok")
    transport = httpx.MockTransport(fake_bridge)
    monkeypatch.setattr(jarvis, "_client", lambda: httpx.Client(base_url="http://bridge", transport=transport))


@pytest.fixture
def client():
    from app.main import app
    return TestClient(app)


ADMIN = {"X-Authentik-Username": "jan", "X-Authentik-Groups": "authentik Admins"}
FAMILY = {"X-Authentik-Username": "family-member", "X-Authentik-Groups": "family"}


def test_admins_only(client):
    assert client.post("/api/jarvis/stt", content=b"x").status_code == 401
    assert client.post("/api/jarvis/tts", json={"text": "a"}, headers=FAMILY).status_code == 403


def test_stt_passes_audio_and_token(client):
    r = client.post("/api/jarvis/stt", content=b"OggSaudio", headers={**ADMIN, "Content-Type": "audio/webm"})
    assert r.json() == {"text": "Jaký je stav PC?"}
    assert SEEN[0] == ("/stt", "Bearer voice-tok", "audio/webm", b"OggSaudio")


def test_tts_returns_mp3(client):
    r = client.post("/api/jarvis/tts", json={"text": "Ahoj"}, headers=ADMIN)
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content.startswith(b"ID3")


def test_empty_audio_and_missing_token(client, monkeypatch):
    assert client.post("/api/jarvis/stt", content=b"", headers=ADMIN).status_code == 400
    monkeypatch.setenv("JARVIS_VOICE_TOKEN", "")
    assert client.post("/api/jarvis/tts", json={"text": "a"}, headers=ADMIN).status_code == 503
