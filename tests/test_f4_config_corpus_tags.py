"""INGEST_CORPUS_TAGS flows through IngestConfig."""

from __future__ import annotations

import json

from local_rag.config import PROJECT_ROOT
from local_rag.core.config_builder import apply_config_to_module, from_values, set_active_rag_config
from local_rag.ingest.corpus_tags import load_corpus_tags


def test_from_values_maps_corpus_tags() -> None:
    tags = {"team": "infosec", "doc_year": "2024", "ignored": "x"}
    cfg = from_values(
        {"INGEST_CORPUS_TAGS": json.dumps(tags)},
        PROJECT_ROOT,
    )
    assert cfg.ingest.corpus_tags == {"team": "infosec", "doc_year": "2024"}


def test_load_corpus_tags_uses_active_rag_config() -> None:
    cfg = from_values(
        {"INGEST_CORPUS_TAGS": json.dumps({"team": "legal"})},
        PROJECT_ROOT,
    )
    set_active_rag_config(cfg)
    apply_config_to_module(cfg)
    assert load_corpus_tags() == {"team": "legal"}
