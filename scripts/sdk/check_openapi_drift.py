#!/usr/bin/env python3
"""Check official SDK operations against the live or generated OpenAPI spec."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
OPERATIONS_PATH = ROOT / "sdks" / "operations.json"


def load_operations() -> dict:
    return json.loads(OPERATIONS_PATH.read_text(encoding="utf-8"))


def _validated_openapi_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("OpenAPI URL must be http(s) with a hostname")
    if parsed.username or parsed.password:
        raise ValueError("OpenAPI URL must not include credentials")
    return url


def fetch_spec(url: str) -> dict:
    safe_url = _validated_openapi_url(url)
    request = urllib.request.Request(safe_url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def generate_spec() -> dict:
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "src"))
    from api.main import app

    return app.openapi()


def load_spec(url: str | None, allow_missing: bool) -> dict | None:
    candidates = []
    if url:
        candidates.append(url.rstrip("/") + ("/openapi.json" if not url.endswith(".json") else ""))
    else:
        candidates.append("http://127.0.0.1:8000/openapi.json")
    for candidate in candidates:
        try:
            return fetch_spec(candidate)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
            continue
    try:
        return generate_spec()
    except Exception as exc:
        if allow_missing:
            print(f"OpenAPI spec unavailable ({exc}); skipping drift check.")
            return None
        raise SystemExit(
            "Could not load OpenAPI from a running API or by importing api.main. "
            "Start the stack or pass --url. "
            f"Last import error: {exc}"
        ) from exc


def _missing_operations(spec: dict, catalog: dict) -> list[str]:
    errors: list[str] = []
    paths = spec.get("paths") or {}
    for operation in catalog["operations"]:
        path = operation["path"]
        method = operation["method"].lower()
        entry = paths.get(path)
        if not isinstance(entry, dict):
            errors.append(f"missing path {path}")
            continue
        if method not in {key.lower() for key in entry}:
            errors.append(f"missing {operation['method']} {path}")
    return errors


def _missing_schema_fields(spec: dict, catalog: dict) -> list[str]:
    errors: list[str] = []
    schemas = ((spec.get("components") or {}).get("schemas") or {})
    for schema_name, fields in (catalog.get("schemas") or {}).items():
        properties = (schemas.get(schema_name) or {}).get("properties") or {}
        if not properties:
            continue
        for field in fields:
            if field not in properties:
                errors.append(f"{schema_name} missing field {field}")
    return errors


def check(spec: dict, catalog: dict) -> list[str]:
    return _missing_operations(spec, catalog) + _missing_schema_fields(spec, catalog)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", help="API base URL or full /openapi.json URL")
    parser.add_argument("--allow-missing", action="store_true", help="Exit 0 if the spec cannot be loaded")
    args = parser.parse_args()
    spec = load_spec(args.url, args.allow_missing)
    if spec is None:
        return 0
    errors = check(spec, load_operations())
    if errors:
        print("SDK/OpenAPI drift detected:")
        for error in errors:
            print(f"  - {error}")
        return 1
    print(f"SDK operations match OpenAPI ({len(load_operations()['operations'])} operations).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
