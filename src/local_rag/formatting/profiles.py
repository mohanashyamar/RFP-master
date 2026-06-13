"""Named context-formatting profiles for generation pipelines."""

from __future__ import annotations

from local_rag.formatting.xml_delimited import XmlDelimitedFormatter

DEFAULT_CONTEXT_PROFILE = "default"
PROPOSALS_CONTEXT_PROFILE = "proposals"

_PROFILES: dict[str, XmlDelimitedFormatter] = {
    DEFAULT_CONTEXT_PROFILE: XmlDelimitedFormatter(
        root_tag="reference_materials",
        preamble_lines=(),
    ),
    PROPOSALS_CONTEXT_PROFILE: XmlDelimitedFormatter(
        root_tag="proposals_reference_materials",
        preamble_lines=(
            "  When drafting answers, mirror the tone, formality, and level of detail of these passages; avoid generic AI or marketing filler unless it appears here.",
            "  Answer as the organization (we/our) in paragraphs, not as a summary of 'the documents' or a generic report about them.",
        ),
    ),
}

KNOWN_PROFILE_IDS = frozenset(_PROFILES.keys())


def get_context_formatter(profile_id: str) -> XmlDelimitedFormatter:
    from local_rag.plugins.registry import get_formatter_registry

    key = (profile_id or DEFAULT_CONTEXT_PROFILE).strip().lower()
    if key in _PROFILES:
        return _PROFILES[key]
    plugin_cls = get_formatter_registry().get(key)
    if plugin_cls is not None:
        return plugin_cls()
    raise ValueError(f"Unknown context profile: {profile_id}")
