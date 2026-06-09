"""Manifest → env mapping for ingest-only Zone 1 keys."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from local_rag.project.loader import manifest_to_env_updates
from local_rag.project.manifest import ProjectManifest

_DEFAULT_INDEX = {
    "collection": "demo_kb",
    "path": "projects/_workspace/orgs/default/vector_db",
    "tenant": "default",
    "database": "default_db",
    "bm25_path": "projects/_workspace/orgs/default/bm25/demo",
}


class ManifestIngestEnvTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._index_patch = patch(
            "local_rag.org.storage.resolve_vector_index_for_project",
            return_value=_DEFAULT_INDEX,
        )
        self._index_patch.start()

    def tearDown(self) -> None:
        self._index_patch.stop()

    def test_manifest_maps_corpus_tags_and_ingest(self) -> None:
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
            retrieval={
                "profile": "balanced",
                "variant_mode": "smart",
                "rerank": {"model": "BAAI/bge-reranker-base"},
            },
        )
        updates = manifest_to_env_updates(manifest)
        self.assertEqual(updates["INGEST_ENRICH_METADATA"], "true")
        self.assertEqual(updates["INGEST_PDF_TABLE_MODE"], "auto")
        self.assertEqual(updates["INGEST_EXCEL_MARKDOWN_MODE"], "row")
        tags = json.loads(updates["INGEST_CORPUS_TAGS"])
        self.assertEqual(tags["team"], "sales")
        self.assertEqual(tags["doc_year"], "2024")

    def test_manifest_maps_tabular_anchor_column(self) -> None:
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
        self.assertEqual(updates["INGEST_ANCHOR_COLUMN"], "Question ID")
        self.assertEqual(updates["INGEST_ANCHOR_COLUMN_INDEX"], "2")

    def test_manifest_maps_tabular_thresholds_and_sheet_overrides(self) -> None:
        manifest = ProjectManifest(
            project_id="sheet-kb",
            chunking={
                "prose": {"chunk_tokens": 512, "overlap_tokens": 64, "min_chars": 40},
                "tabular": {
                    "mode": "tabular",
                    "pivot_threshold": 0.6,
                    "sheet_overrides": {"Pricing": {"anchor_column": "SKU"}},
                },
            },
        )
        updates = manifest_to_env_updates(manifest)
        self.assertEqual(updates["INGEST_TABULAR_PIVOT_THRESHOLD"], "0.6")
        overrides = json.loads(updates["INGEST_TABULAR_SHEET_OVERRIDES"])
        self.assertEqual(overrides["Pricing"]["anchor_column"], "SKU")

    def test_manifest_omits_empty_anchor_column(self) -> None:
        manifest = ProjectManifest(project_id="no-anchor")
        updates = manifest_to_env_updates(manifest)
        self.assertNotIn("INGEST_ANCHOR_COLUMN", updates)

    def test_manifest_omits_empty_corpus_tags(self) -> None:
        manifest = ProjectManifest(project_id="empty-tags")
        updates = manifest_to_env_updates(manifest)
        self.assertNotIn("INGEST_CORPUS_TAGS", updates)

    def test_legacy_excel_mode_warns_in_compatibility(self) -> None:
        from local_rag.compatibility.validator import validate_legacy_excel_mode

        issues = validate_legacy_excel_mode({
            "chunking": {"tabular": {"mode": "pandas_gfm"}},
        })
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "LEGACY_EXCEL_MODE")


if __name__ == "__main__":
    unittest.main()
