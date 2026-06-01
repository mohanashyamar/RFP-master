"""Host port resolution for dev stack preflight."""

from __future__ import annotations

import os
from typing import Any

from local_rag.runtime.port_availability import (
    is_port_available,
    windows_excluded_ports,
)
from local_rag.runtime.public_urls import DEFAULT_HOST_PORTS

from dev_stack_port_reclaim import reclaim_port

SERVICE_ORDER = ("ui", "api", "mcp", "chroma")
BUMP_MAX_TRIES = 50
_PORT_ENV_KEYS = {
    "ui": "SMARTD_HTTP_PORT",
    "api": "SMARTD_API_PORT",
    "mcp": "MCP_HOST_PORT",
    "chroma": "CHROMA_HOST_PORT",
}


def _requested_ports() -> dict[str, int]:
    return {
        "ui": int(os.getenv("SMARTD_HTTP_PORT", str(DEFAULT_HOST_PORTS["ui"]))),
        "api": int(os.getenv("SMARTD_API_PORT", str(DEFAULT_HOST_PORTS["api"]))),
        "mcp": int(os.getenv("MCP_HOST_PORT", str(DEFAULT_HOST_PORTS["mcp"]))),
        "chroma": int(os.getenv("CHROMA_HOST_PORT", str(DEFAULT_HOST_PORTS["chroma"]))),
    }


def _next_free_port(start: int, used: set[int], excluded: set[int]) -> int | None:
    candidate = start
    for _ in range(BUMP_MAX_TRIES):
        while candidate in used or candidate in excluded:
            candidate += 1
        if is_port_available(candidate, excluded=excluded):
            return candidate
        candidate += 1
    return None


def _bump_reason(want: int, excluded: set[int]) -> str:
    if want in excluded:
        return f"port {want} in Windows excluded range"
    return f"port {want} occupied"


def _try_reclaim(
    service: str,
    want: int,
    requested: int,
    *,
    reclaim: bool,
    project: str,
    excluded: set[int],
) -> tuple[int, dict[str, Any]] | None:
    reason = reclaim_port(want, reclaim_own=reclaim, project=project) if reclaim else None
    if reason and is_port_available(want, excluded=excluded):
        return want, {
            "service": service,
            "requested": requested,
            "actual": want,
            "reason": reason,
        }
    return None


def _allocate_bumped_port(
    service: str,
    want: int,
    requested: int,
    used: set[int],
    actual_values: set[int],
    excluded: set[int],
) -> tuple[int, dict[str, Any]]:
    bumped = _next_free_port(want + 1, used | actual_values, excluded)
    if bumped is None:
        raise SystemExit(f"No free port found for {service} near {want}")
    return bumped, {
        "service": service,
        "requested": requested,
        "actual": bumped,
        "reason": f"{_bump_reason(want, excluded)}; bumped to {bumped}",
    }


def _resolve_service_port(
    service: str,
    requested: dict[str, int],
    *,
    strict: bool,
    auto_bump: bool,
    reclaim: bool,
    project: str,
    used: set[int],
    actual_values: set[int],
    excluded: set[int],
) -> tuple[int, dict[str, Any] | None]:
    want = requested[service]
    if want in used:
        want += 1
    while want in used or want in excluded or not is_port_available(want, excluded=excluded):
        if want in used or want in excluded:
            want += 1
            continue
        reclaimed = _try_reclaim(
            service,
            want,
            requested[service],
            reclaim=reclaim,
            project=project,
            excluded=excluded,
        )
        if reclaimed is not None:
            return reclaimed
        if strict:
            raise SystemExit(
                f"Port {want} in use for {service} (SMARTD_STRICT_PORTS=1). "
                f"Free the port or change {service} port in .env",
            )
        if not auto_bump:
            raise SystemExit(
                f"Port {want} in use for {service}. "
                "Set SMARTD_AUTO_BUMP_PORTS=1 or free the port.",
            )
        want, allocation = _allocate_bumped_port(
            service,
            want,
            requested[service],
            used,
            actual_values,
            excluded,
        )
        return want, allocation
    return want, None


def resolve_ports(
    *,
    for_compose_up: bool = False,
    strict: bool,
    auto_bump: bool,
    reclaim_own: bool,
    project: str,
) -> tuple[dict[str, int], list[dict[str, Any]]]:
    requested = _requested_ports()
    if requested["api"] == requested["chroma"]:
        raise SystemExit("SMARTD_API_PORT and CHROMA_HOST_PORT must differ")
    reclaim = for_compose_up and reclaim_own
    excluded = windows_excluded_ports()
    actual = dict(requested)
    allocations: list[dict[str, Any]] = []
    used: set[int] = set()
    for service in SERVICE_ORDER:
        port, allocation = _resolve_service_port(
            service,
            requested,
            strict=strict,
            auto_bump=auto_bump,
            reclaim=reclaim,
            project=project,
            used=used,
            actual_values=set(actual.values()),
            excluded=excluded,
        )
        if allocation is not None:
            allocations.append(allocation)
        actual[service] = port
        used.add(port)
        for key, val in (
            ("SMARTD_HTTP_PORT", actual["ui"]),
            ("SMARTD_API_PORT", actual["api"]),
            ("MCP_HOST_PORT", actual["mcp"]),
            ("CHROMA_HOST_PORT", actual["chroma"]),
        ):
            os.environ[key] = str(val)
    if actual["api"] == actual["chroma"]:
        raise SystemExit("Resolved API and Chroma ports collide")
    return actual, allocations
