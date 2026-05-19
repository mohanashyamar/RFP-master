"""Env string parsers shared by config sync."""

from __future__ import annotations

import warnings


def parse_positive_int_env(var_name: str, raw: str | None, default: int) -> int:
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        warnings.warn(
            f"{var_name} invalid integer {raw!r}; using default {default}",
            UserWarning,
            stacklevel=3,
        )
        return default
    if value <= 0:
        warnings.warn(
            f"{var_name} must be > 0 (got {value}); using default {default}",
            UserWarning,
            stacklevel=3,
        )
        return default
    return value


def parse_positive_float_env(var_name: str, raw: str | None, default: float) -> float:
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw.strip())
    except ValueError:
        warnings.warn(
            f"{var_name} invalid float {raw!r}; using default {default}",
            UserWarning,
            stacklevel=3,
        )
        return default
    if value <= 0:
        warnings.warn(
            f"{var_name} must be > 0 (got {value}); using default {default}",
            UserWarning,
            stacklevel=3,
        )
        return default
    return value


def parse_bool_env(raw: str | None, *, default: bool = False) -> bool:
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw).strip().lower() in ("1", "true", "yes")
