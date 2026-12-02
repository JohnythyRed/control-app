"""Manage API tokens for scripts / AI.

  docker compose exec app python -m app.tokens create <name> --scope read|control
  docker compose exec app python -m app.tokens list
  docker compose exec app python -m app.tokens revoke <name>

The token is printed only once (only its SHA-256 hash is stored in /data/tokens.json).
"""
import argparse
import datetime

from . import auth


def main():
    p = argparse.ArgumentParser(prog="python -m app.tokens")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("name")
    c.add_argument("--scope", choices=auth.SCOPES, default="read")
    sub.add_parser("list")
    r = sub.add_parser("revoke")
    r.add_argument("name")
    a = p.parse_args()

    if a.cmd == "create":
        print(auth.create_token(a.name, a.scope))
    elif a.cmd == "list":
        for t in auth.list_tokens():
            created = datetime.datetime.fromtimestamp(t["created"]).strftime("%Y-%m-%d %H:%M")
            print(f"{t['name']:20} {t['scope']:8} {created}")
    elif a.cmd == "revoke":
        print("revoked" if auth.revoke_token(a.name) else "no such token")


if __name__ == "__main__":
    main()
