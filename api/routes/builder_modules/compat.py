"""Late-bound lookups against the ``api.routes.builder`` facade.

Existing callers and tests patch collaborators on ``api.routes.builder`` (for
example ``patch("api.routes.builder.load_manifest")``). Route handlers that now
live in submodules resolve those collaborators through this module at call time,
so patches applied to the facade keep working exactly as before the split.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def builder_symbol(name: str) -> Any:
    """Return the current value of ``name`` on ``api.routes.builder``."""
    from api.routes import builder as builder_routes

    return getattr(builder_routes, name)


def builder_call(name: str, /, *args: Any, **kwargs: Any) -> Any:
    """Call the facade's current ``name`` (honouring any active patch)."""
    symbol: Callable[..., Any] = builder_symbol(name)
    return symbol(*args, **kwargs)
