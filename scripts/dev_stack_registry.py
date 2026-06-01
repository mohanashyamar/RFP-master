"""Re-export dev stack registry from kernel (preflight + scripts)."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

from local_rag.runtime.public_urls import (  # noqa: E402
    DEFAULT_HOST_PORTS,
    HOST_PORT_ENV_KEYS,
    apply_ports_to_env_dict,
    derive_public_url,
    host_ports_from_env,
    public_host,
    public_stack_urls,
)

__all__ = [
    "DEFAULT_HOST_PORTS",
    "HOST_PORT_ENV_KEYS",
    "apply_ports_to_env_dict",
    "derive_public_url",
    "host_ports_from_env",
    "public_host",
    "public_stack_urls",
]
