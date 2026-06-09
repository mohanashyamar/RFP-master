#!/usr/bin/env python3
"""Append generated dev secrets to .env when missing (JWT, Postgres, DATABASE_URL)."""

from __future__ import annotations

import base64
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import quote_plus

_ROOT = Path(__file__).resolve().parent.parent
_ENV = _ROOT / ".env"


def _read_env() -> dict[str, str]:
    if not _ENV.is_file():
        return {}
    out: dict[str, str] = {}
    for raw in _ENV.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip()] = value.strip().strip('"').strip("'")
    return out


def _append_lines(lines: list[str]) -> None:
    with _ENV.open("a", encoding="utf-8") as fh:
        if _ENV.stat().st_size > 0:
            fh.write("\n")
        fh.write("# Added by scripts/bootstrap_dev_secrets.py\n")
        fh.write("\n".join(lines))
        fh.write("\n")


def main() -> int:
    env = _read_env()
    added: list[str] = []
    user = env.get("POSTGRES_USER", "smartd").strip() or "smartd"
    db = env.get("POSTGRES_DB", "smartd").strip() or "smartd"
    if not env.get("POSTGRES_PASSWORD", "").strip():
        password = base64.b64encode(secrets.token_bytes(18)).decode("ascii")
        added.append(f"POSTGRES_PASSWORD={password}")
        env["POSTGRES_PASSWORD"] = password
    if not env.get("JWT_SECRET_KEY", "").strip():
        jwt = base64.b64encode(secrets.token_bytes(48)).decode("ascii")
        added.append(f"JWT_SECRET_KEY={jwt}")
        env["JWT_SECRET_KEY"] = jwt
    if not env.get("DATABASE_URL", "").strip():
        password = env.get("POSTGRES_PASSWORD", "")
        encoded = quote_plus(password)
        dsn = f"postgresql://{user}:{encoded}@postgres:5432/{db}"
        added.append(f"DATABASE_URL={dsn}")
        env["DATABASE_URL"] = dsn
    if not env.get("PGVECTOR_DSN", "").strip():
        vector_dsn = env.get("DATABASE_URL", "").strip()
        if vector_dsn:
            added.append(f"PGVECTOR_DSN={vector_dsn}")
    if not added:
        print(f"No secrets to add in {_ENV}")
        return 0
    if not _ENV.is_file():
        _ENV.write_text("# SmartD local .env\n\n", encoding="utf-8")
    _append_lines(added)
    print(f"Added {len(added)} secret(s) to {_ENV}: {', '.join(line.split('=')[0] for line in added)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
