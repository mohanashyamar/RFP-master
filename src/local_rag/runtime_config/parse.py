"""Env string parsers shared by config sync."""

from __future__ import annotations

from local_rag.logger import log


def parse_positive_int_env(var_name: str, raw: str | None, default: int) -> int:
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        log.warning("%s invalid integer %r; using default %d", var_name, raw, default)
        return default
    if value <= 0:
        log.warning("%s must be > 0 (got %d); using default %d", var_name, value, default)
        return default
    return value


def parse_positive_float_env(var_name: str, raw: str | None, default: float) -> float:
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw.strip())
    except ValueError:
        log.warning("%s invalid float %r; using default %s", var_name, raw, default)
        return default
    if value <= 0:
        log.warning("%s must be > 0 (got %s); using default %s", var_name, value, default)
        return default
    return value


def parse_bool_env(raw: str | None, *, default: bool = False) -> bool:
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw).strip().lower() in ("1", "true", "yes")
