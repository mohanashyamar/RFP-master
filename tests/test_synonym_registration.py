"""Proposal example synonym map registers when apps.examples.proposals is imported."""

from __future__ import annotations

import importlib

from local_rag.query_expansion import _EXTRA_SYNONYM_VARIANTS, expand_query


def test_proposal_synonyms_registered() -> None:
    importlib.import_module("apps.examples.proposals")
    assert "soc" in _EXTRA_SYNONYM_VARIANTS
    result = expand_query("What is our SOC 2 status?")
    assert len(result.search_variants) >= 2
