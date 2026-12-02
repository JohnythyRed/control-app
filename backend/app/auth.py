"""Who is calling the API.

Two ways in, both decided by the Caddy proxy in front of the app:

1. Browser (the PWA): Caddy asks Authentik first and passes the logged-in user in
   X-Authentik-Username / X-Authentik-Groups. Such users get the "control" scope.
2. Scripts / AI: `Authorization: Bearer <token>`. Caddy skips Authentik for these requests
   and strips any X-Authentik-* headers, so they cannot be forged. Tokens are checked here.

Scopes:
  launcher - only the launcher (home screen): group "family" in Authentik
  read     - list services, read logs and metrics (API tokens)
  control  - read + start / stop / restart (homelab admins, API tokens)
"""
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request

from . import config

TOKENS_FILE = config.DATA_DIR / "tokens.json"
SCOPES = ("read", "control")
ADMIN_GROUP = "authentik Admins"
LAUNCHER_GROUPS = (ADMIN_GROUP, "family")


@dataclass
class Caller:
    name: str
    scope: str
    via: str  # "authentik" or "token"
    groups: tuple = ()

    @property
    def is_admin(self) -> bool:
        return self.scope == "control"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _load_tokens() -> list[dict]:
    try:
        return json.loads(TOKENS_FILE.read_text())
    except FileNotFoundError:
        return []


def _save_tokens(tokens: list[dict]) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = TOKENS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(tokens, indent=2))
    tmp.chmod(0o600)
    tmp.replace(TOKENS_FILE)


def create_token(name: str, scope: str) -> str:
    """Creates a token, stores only its hash, returns the token (shown once)."""
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {SCOPES}")
    tokens = [t for t in _load_tokens() if t["name"] != name]
    token = "hlc_" + secrets.token_urlsafe(32)
    tokens.append({"name": name, "scope": scope, "sha256": _hash(token), "created": int(time.time())})
    _save_tokens(tokens)
    return token


def list_tokens() -> list[dict]:
    return [{k: t[k] for k in ("name", "scope", "created")} for t in _load_tokens()]


def revoke_token(name: str) -> bool:
    tokens = _load_tokens()
    kept = [t for t in tokens if t["name"] != name]
    _save_tokens(kept)
    return len(kept) != len(tokens)


def current_caller(request: Request) -> Caller:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        digest = _hash(auth[7:].strip())
        for t in _load_tokens():
            if hmac.compare_digest(t["sha256"], digest):
                return Caller(name=f"token:{t['name']}", scope=t["scope"], via="token")
        raise HTTPException(401, "Invalid token")
    user = request.headers.get("x-authentik-username")
    if user:
        groups = tuple(g for g in request.headers.get("x-authentik-groups", "").split("|") if g)
        if ADMIN_GROUP in groups:
            return Caller(name=user, scope="control", via="authentik", groups=groups)
        if any(g in LAUNCHER_GROUPS for g in groups):
            return Caller(name=user, scope="launcher", via="authentik", groups=groups)
        raise HTTPException(403, "This account may not use this app")
    raise HTTPException(401, "Not logged in")


ALLOWED = {
    "launcher": {"launcher", "control"},
    "read": {"read", "control"},
    "control": {"control"},
}


def require(scope: str):
    def dep(caller: Caller = Depends(current_caller)) -> Caller:
        if caller.scope not in ALLOWED[scope]:
            raise HTTPException(403, "Not allowed for this account" if caller.via == "authentik" else "This token may only read")
        return caller

    return dep
