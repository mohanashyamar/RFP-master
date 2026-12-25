"""User-facing product name.

``APP_NAME`` lets an operator rebrand the product; it defaults to
``Nexus RAG Platform``. Internal identifiers (package names, DB roles, env var
prefixes, image names) are deliberately not derived from this value.
"""

from __future__ import annotations

import os

DEFAULT_APP_NAME = "Nexus RAG Platform"


def app_display_name() -> str:
    """Return the configured product name, falling back to the default brand."""
    return os.getenv("APP_NAME", "").strip() or DEFAULT_APP_NAME
