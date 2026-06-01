#!/usr/bin/env python3
"""Validate Tier-3 backend URLs from the current host (split-remote / worker diagnostics)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402

from local_rag.runtime.public_urls import backend_service_urls, probe_reachability  # noqa: E402


def main() -> int:
    load_dotenv(_ROOT / ".env")
    load_dotenv(_ROOT / ".env.local", override=True)
    payload = {
        "backend": backend_service_urls(),
        "reachability": probe_reachability(),
    }
    print(json.dumps(payload, indent=2))
    reach = payload["reachability"]
    failed = [k for k, v in reach.items() if v is False]
    if failed:
        print(f"Unreachable: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
