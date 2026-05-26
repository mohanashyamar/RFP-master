"""Project manifest errors."""

from __future__ import annotations


class ManifestVersionTooNew(ValueError):
    """Manifest schema_version is newer than this framework build supports."""
