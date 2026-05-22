"""Named context-formatting profiles for generation pipelines."""

from __future__ import annotations

from local_rag.formatting.xml_delimited import XmlDelimitedFormatter

_PROFILES: dict[str, XmlDelimitedFormatter] = {
    "default": XmlDelimitedFormatter(
        root_tag="reference_materials",
        preamble_lines=(),
    ),
    "rfp": XmlDelimitedFormatter(
        root_tag="rfp_reference_materials",
        preamble_lines=(
            "  When drafting answers, mirror the tone, formality, and level of detail of these passages; avoid generic AI or marketing filler unless it appears here.",
            "  Answer as the company (we/our) in paragraphs, not as a summary of 'the documents' or 'the RFP response'.",
        ),
    ),
}

KNOWN_PROFILE_IDS = frozenset(_PROFILES.keys())


def get_context_formatter(profile_id: str) -> XmlDelimitedFormatter:
    key = (profile_id or "default").strip().lower()
    if key not in _PROFILES:
        raise ValueError(f"Unknown context profile: {profile_id}")
    return _PROFILES[key]
