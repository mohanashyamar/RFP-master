"""Manifest → env mapping for ingest-only Zone 1 keys."""

from __future__ import annotations

import json

from local_rag.project.loader import manifest_to_env_updates
from local_rag.project.manifest import ProjectManifest


def test_manifest_maps_corpus_tags_and_ingest() -> None:
    manifest = ProjectManifest(
        project_id="demo-kb",
        display_name="Demo",
        index={"collection": "demo_kb", "path": "projects/demo-kb/vector_db"},
        corpus={
            "allowed_extensions": ["pdf"],
            "tags": {"team": "sales", "doc_year": "2024"},
        },
        ingest={"enrich_metadata": True, "pdf_table_mode": "auto"},
        chunking={
            "prose": {"chunk_tokens": 256, "overlap_tokens": 32, "min_chars": 20},
            "tabular": {"mode": "row", "anchor_column": None},
        },
        embedding={"model": "BAAI/bge-small-en-v1.5", "family": "bge"},
        retrieval={"profile": "balanced", "variant_mode": "smart", "rerank": {"model": "BAAI/bge-reranker-base"}},
    )
    updates = manifest_to_env_updates(manifest)
    assert updates["INGEST_ENRICH_METADATA"] == "true"
    assert updates["INGEST_PDF_TABLE_MODE"] == "auto"
    assert updates["INGEST_EXCEL_MARKDOWN_MODE"] == "row"
    tags = json.loads(updates["INGEST_CORPUS_TAGS"])
    assert tags["team"] == "sales"
    assert tags["doc_year"] == "2024"


def test_manifest_maps_tabular_anchor_column() -> None:
    manifest = ProjectManifest(
        project_id="sheet-kb",
        chunking={
            "prose": {"chunk_tokens": 512, "overlap_tokens": 64, "min_chars": 40},
            "tabular": {
                "mode": "tabular",
                "anchor_column": "Question ID",
                "anchor_column_index": 2,
            },
        },
    )
    updates = manifest_to_env_updates(manifest)
    assert updates["INGEST_ANCHOR_COLUMN"] == "Question ID"
    assert updates["INGEST_ANCHOR_COLUMN_INDEX"] == "2"


def test_manifest_omits_empty_anchor_column() -> None:
    manifest = ProjectManifest(project_id="no-anchor")
    updates = manifest_to_env_updates(manifest)
    assert "INGEST_ANCHOR_COLUMN" not in updates


def test_manifest_omits_empty_corpus_tags() -> None:
    manifest = ProjectManifest(project_id="empty-tags")
    updates = manifest_to_env_updates(manifest)
    assert "INGEST_CORPUS_TAGS" not in updates
