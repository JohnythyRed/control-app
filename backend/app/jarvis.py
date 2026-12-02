"""Jarvis pop-up (voice part): speech-to-text and text-to-speech through the Jarvis voice bridge.

The text chat itself uses the normal chat endpoints (building "jarvis"). Here only the audio goes through:
browser -> this app -> voice bridge (jarvis-voice, Bearer JARVIS_VOICE_TOKEN) -> LiteLLM (OpenAI STT / TTS).
The browser never sees the token. Only homelab admins (scope `control`).
"""
import os

import httpx
from fastapi import HTTPException

URL = os.environ.get("JARVIS_VOICE_URL", "https://jarvis-voice.<tailnet>.ts.net").rstrip("/")
MAX_AUDIO = 8 * 1024 * 1024  # ~ several minutes of opus


def _client() -> httpx.Client:
    return httpx.Client(base_url=URL, timeout=60)


def _headers() -> dict[str, str]:
    token = os.environ.get("JARVIS_VOICE_TOKEN", "")
    if not token:
        raise HTTPException(503, "Hlas Jarvise není nastavený (JARVIS_VOICE_TOKEN)")
    return {"Authorization": f"Bearer {token}"}


def stt(audio: bytes, content_type: str) -> dict:
    if not audio:
        raise HTTPException(400, "Prázdná nahrávka")
    if len(audio) > MAX_AUDIO:
        raise HTTPException(413, "Nahrávka je moc dlouhá")
    try:
        with _client() as c:
            r = c.post("/stt", content=audio, headers={**_headers(), "Content-Type": content_type or "audio/webm"})
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Hlasový most nedostupný: {e}") from e
    if r.status_code != 200:
        raise HTTPException(502, f"Přepis selhal ({r.status_code})")
    return r.json()


def tts(text: str) -> tuple[bytes, str]:
    try:
        with _client() as c:
            r = c.post("/tts", json={"text": text[:1500], "format": "mp3"}, headers=_headers())
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Hlasový most nedostupný: {e}") from e
    if r.status_code != 200:
        raise HTTPException(502, f"Hlas selhal ({r.status_code})")
    return r.content, r.headers.get("content-type", "audio/mpeg")
