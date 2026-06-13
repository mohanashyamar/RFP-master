"""Context formatting profile defaults (generic platform)."""

from __future__ import annotations

from local_rag.formatting.profiles import (
    DEFAULT_CONTEXT_PROFILE,
    PROPOSALS_CONTEXT_PROFILE,
    get_context_formatter,
)
from local_rag.formatting.xml_delimited import compile_xml_context
from local_rag.generation.config import generation_from_manifest


def test_default_context_profile_is_generic() -> None:
    cfg = generation_from_manifest({})
    assert cfg.context_profile == DEFAULT_CONTEXT_PROFILE


def test_unknown_profile_falls_back_to_default_xml() -> None:
    text = compile_xml_context([], profile_id="does-not-exist")
    assert "<reference_materials>" in text


def test_proposals_profile_uses_proposals_tag() -> None:
    formatter = get_context_formatter(PROPOSALS_CONTEXT_PROFILE)
    assert formatter.root_tag == "proposals_reference_materials"
