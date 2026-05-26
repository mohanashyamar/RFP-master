"""Plugin registration errors."""

from __future__ import annotations


class DuplicatePluginError(ValueError):
    """A plugin name or extension was registered twice."""


class PluginContractViolation(TypeError):
    """A plugin returned an invalid type from a contract method."""
