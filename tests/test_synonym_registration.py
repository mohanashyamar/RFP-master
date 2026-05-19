"""RFP synonym map is registered when apps.rfp is imported."""

from __future__ import annotations

import importlib

from local_rag.query_expansion import _EXTRA_SYNONYM_VARIANTS, expand_query


def test_rfp_synonyms_registered() -> None:
    importlib.import_module("apps.rfp")
    assert "soc" in _EXTRA_SYNONYM_VARIANTS
    result = expand_query("What is our SOC 2 status?")
    assert len(result.search_variants) >= 2
