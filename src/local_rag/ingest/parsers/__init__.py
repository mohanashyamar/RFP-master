"""Ingest document parser plugins."""

from local_rag.ingest.parsers.dispatch import ensure_parsers_loaded, parse_via_registry

__all__ = ["ensure_parsers_loaded", "parse_via_registry"]
