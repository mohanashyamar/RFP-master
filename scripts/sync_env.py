#!/usr/bin/env python3
"""Merge committed compose defaults into root .env (never overwrite existing keys)."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

_ROOT = Path(__file__).resolve().parent.parent
_ENV_PATH = _ROOT / ".env"
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from local_rag.security.secret_placeholders import (
    is_forbidden_production_database_url,
    is_forbidden_production_jwt_secret,
    is_forbidden_production_postgres_password,
)

_PROFILE_FILES: dict[str, list[Path]] = {
    "dev": [
        _ROOT / "env" / "compose.defaults.env",
    ],
    "prod": [
        _ROOT / "env" / "compose.defaults.env",
        _ROOT / "env" / "compose.prod.defaults.env",
    ],
}

_COMPOSE_REQUIRED_KEYS: tuple[str, ...] = (
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_DB",
    "DATABASE_URL",
    "PROJECT_STORE",
    "JWT_SECRET_KEY",
    "CHROMA_HOST",
    "CHROMA_PORT",
)

_FORBIDDEN_PREFIXES = (
    "EMBEDDING_MODEL=",
    "RERANKER_MODEL=",
    "MODEL_SERVER_EMBED_URL=",
    "MODEL_SERVER_RERANK_URL=",
    "MODEL_SERVER_JINA_URL=",
    "EMBEDDING_SERVER_URL=",
    "RERANKER_SERVER_URL=",
)

_KEY_RE = re.compile(r"^\s*(\w+)\s*=")

# Operators must set these in .env — never auto-merge from committed defaults.
_OPERATOR_SECRET_KEYS: frozenset[str] = frozenset(
    {
        "JWT_SECRET_KEY",
        "POSTGRES_PASSWORD",
        "DATABASE_URL",
        "BOOTSTRAP_ADMIN_EMAIL",
        "BOOTSTRAP_ADMIN_PASSWORD",
    }
)


def _parse_env_lines(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _KEY_RE.match(line)
        if not m:
            continue
        key = m.group(1)
        value = line.split("=", 1)[1].strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key] = value
    return out


def _load_profile_defaults(profile: str) -> dict[str, str]:
    paths = _PROFILE_FILES.get(profile)
    if not paths:
        raise ValueError(f"unknown profile: {profile}")
    merged: dict[str, str] = {}
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(f"missing defaults manifest: {path}")
        merged.update(_parse_env_lines(path.read_text(encoding="utf-8")))
    return merged


def _keys_in_env_file(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    return set(_parse_env_lines(path.read_text(encoding="utf-8")).keys())


def _validate_defaults_manifest(profile: str, defaults: dict[str, str]) -> None:
    for key, value in defaults.items():
        line = f"{key}={value}"
        for prefix in _FORBIDDEN_PREFIXES:
            if line.startswith(prefix):
                raise ValueError(
                    f"{profile} defaults must not set {prefix.rstrip('=')}; "
                    "use models/*.json and dev_stack_preflight.py"
                )


def _validate_operator_secrets(env: dict[str, str]) -> list[str]:
    """Return fatal errors when .env uses missing or known placeholder secrets."""
    errors: list[str] = []
    jwt_secret = env.get("JWT_SECRET_KEY", "").strip()
    if not jwt_secret:
        errors.append("JWT_SECRET_KEY must be set in .env (openssl rand -base64 48).")
    elif is_forbidden_production_jwt_secret(jwt_secret):
        errors.append("JWT_SECRET_KEY must not use a known placeholder value.")
    postgres_password = env.get("POSTGRES_PASSWORD", "").strip()
    if not postgres_password:
        errors.append("POSTGRES_PASSWORD must be set in .env (openssl rand -base64 24).")
    elif is_forbidden_production_postgres_password(postgres_password):
        errors.append("POSTGRES_PASSWORD must not use the placeholder 'changeme'.")
    database_url = env.get("DATABASE_URL", "").strip()
    if not database_url:
        errors.append("DATABASE_URL must be set in .env.")
    elif is_forbidden_production_database_url(database_url):
        errors.append("DATABASE_URL must not embed the placeholder Postgres password.")
    if env.get("BOOTSTRAP_ADMIN_EMAIL", "").strip() or env.get("BOOTSTRAP_ADMIN_PASSWORD", "").strip():
        errors.append(
            "BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD must be unset; "
            "use scripts/create_admin.py."
        )
    return errors


def _validate_postgres_dev(profile: str, env: dict[str, str]) -> list[str]:
    warnings: list[str] = []
    if profile != "dev":
        return warnings
    dsn = env.get("DATABASE_URL", "").strip()
    if not dsn:
        return warnings
    host = (urlparse(dsn).hostname or "").strip()
    if host and host not in {"postgres", "127.0.0.1", "localhost"}:
        warnings.append(
            f"DATABASE_URL host is {host!r}; dev in-compose profile expects host 'postgres'. "
            "Use split-remote docs in docs/ENV_FILES.md for remote workers."
        )
    user = env.get("POSTGRES_USER", "").strip()
    db = env.get("POSTGRES_DB", "").strip()
    if user and db and dsn and (user not in dsn or f"/{db}" not in dsn):
        warnings.append(
            "DATABASE_URL may not match POSTGRES_USER / POSTGRES_DB — verify credentials."
        )
    return warnings


def merge_missing(
    profile: str,
    *,
    env_path: Path = _ENV_PATH,
    create: bool = False,
) -> tuple[list[str], list[str]]:
    """Return (added_keys, warnings)."""
    defaults = _load_profile_defaults(profile)
    _validate_defaults_manifest(profile, defaults)

    existing_keys = _keys_in_env_file(env_path)
    if not env_path.is_file():
        if not create:
            return [], []
        env_path.write_text(
            "# SmartD stack configuration — merged from env/compose.*.defaults.env\n"
            "# Set secrets per docs/auth/SECRETS.md, then: python scripts/sync_env.py --profile dev --check\n\n",
            encoding="utf-8",
        )
        existing_keys = set()

    added: list[str] = []
    lines_to_append: list[str] = []
    for key, value in defaults.items():
        if key in existing_keys:
            continue
        if key in _OPERATOR_SECRET_KEYS:
            continue
        lines_to_append.append(f"{key}={value}")
        added.append(key)

    if lines_to_append:
        with env_path.open("a", encoding="utf-8") as fh:
            if env_path.stat().st_size > 0:
                fh.write("\n")
            fh.write(f"# Added by scripts/sync_env.py (profile={profile})\n")
            fh.write("\n".join(lines_to_append))
            fh.write("\n")

    merged = {**defaults, **_parse_env_lines(env_path.read_text(encoding="utf-8"))}
    warnings = _validate_postgres_dev(profile, merged)
    for error in _validate_operator_secrets(merged):
        warnings.append(f"error: {error}")
    return added, warnings


def check(profile: str, *, env_path: Path = _ENV_PATH) -> tuple[list[str], list[str]]:
    defaults = _load_profile_defaults(profile)
    existing = _keys_in_env_file(env_path)
    required = list(_COMPOSE_REQUIRED_KEYS)
    missing = [k for k in required if k not in existing]
    if not env_path.is_file():
        missing = required
    secret_errors: list[str] = []
    if env_path.is_file():
        merged = {**defaults, **_parse_env_lines(env_path.read_text(encoding="utf-8"))}
        secret_errors = _validate_operator_secrets(merged)
    return missing, secret_errors


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sync compose defaults into .env")
    parser.add_argument(
        "--profile",
        choices=sorted(_PROFILE_FILES.keys()),
        default="dev",
        help="Defaults profile (default: dev)",
    )
    parser.add_argument(
        "--merge-missing",
        action="store_true",
        help="Append keys from defaults that are absent in .env",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 if compose-required keys are missing from .env",
    )
    parser.add_argument(
        "--create",
        action="store_true",
        help="Create .env if missing, then merge-missing",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=_ENV_PATH,
        help="Target .env path (default: repo root .env)",
    )
    return parser


def _run_merge_phase(profile: str, env_path: Path, *, create: bool) -> None:
    added, warnings = merge_missing(profile, env_path=env_path, create=create)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if added:
        print(f"Added {len(added)} key(s) to {env_path}: {', '.join(added)}")
    else:
        print(f"No missing keys to add in {env_path}")


def _run_check_phase(profile: str, env_path: Path) -> int:
    missing, secret_errors = check(profile, env_path=env_path)
    exit_code = 0
    if missing:
        print(
            f"Missing required key(s) in {env_path}: {', '.join(missing)}\n"
            f"Set secrets per docs/auth/SECRETS.md, then re-run --check.",
            file=sys.stderr,
        )
        exit_code = 1
    for error in secret_errors:
        print(f"error: {error}", file=sys.stderr)
        exit_code = 1
    return exit_code


def main() -> int:
    parser = _build_arg_parser()
    args = parser.parse_args()

    do_merge = args.merge_missing or args.create
    if not do_merge and not args.check:
        parser.error("specify --merge-missing, --create, and/or --check")

    if args.create and not args.env_file.is_file():
        args.env_file.parent.mkdir(parents=True, exist_ok=True)

    exit_code = 0
    if do_merge:
        _run_merge_phase(
            args.profile,
            args.env_file,
            create=args.create or not args.env_file.is_file(),
        )
    if args.check:
        exit_code = _run_check_phase(args.profile, args.env_file)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
