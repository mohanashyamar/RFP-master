"""Local model integrity errors."""

from __future__ import annotations


class ModelIntegrityError(RuntimeError):
    """Installed model content does not match its recorded digest."""
