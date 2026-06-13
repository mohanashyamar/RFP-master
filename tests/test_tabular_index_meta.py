"""Tabular chunk metadata survives ingest payload → index metadata."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

from local_rag.ingest.chunk_meta import chunk_item_to_index_meta
from local_rag.ingest.chunking import parse_file_chunks_with_quarantine
from local_rag.index.chroma_filters import build_chroma_where


@unittest.mock.patch(
    "local_rag.security.document_acl.acl_fields_for_ingest",
    return_value={"access_mode": "open"},
)
@unittest.mock.patch("local_rag.runtime_config.access.active_rag_config")
class TabularIndexMetaTestCase(unittest.TestCase):
    def _mock_config(self, mock_cfg: MagicMock) -> None:
        ingest = MagicMock()
        ingest.excel_markdown_mode = "tabular"
        ingest.excel_flatten_merges = True
        ingest.anchor_column = "Item"
        ingest.anchor_column_index = 0
        ingest.quarantine_suspicious = False
        ingest.tabular_min_chars = 20
        ingest.tabular_matrix_threshold = 0.5
        ingest.tabular_transposed_threshold = 0.5
        ingest.tabular_pivot_threshold = 0.5
        ingest.tabular_min_shape_confidence = 0.5
        ingest.tabular_group_summary_max_rows = 20
        ingest.tabular_sheet_overrides = {}
        ingest.tabular_file_overrides = {}
        mock_cfg.return_value.ingest = ingest

    def test_row_metadata_persisted_to_index(
        self,
        mock_cfg: MagicMock,
        _mock_acl: MagicMock,
    ) -> None:
        self._mock_config(mock_cfg)
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        try:
            pd.DataFrame({
                "Item": ["1.01"],
                "Question": ["Describe encryption."],
                "Proposed Solution": ["AES-256 at rest."],
            }).to_excel(path, sheet_name="Security", index=False)
            chunks, _, _ = parse_file_chunks_with_quarantine(path)
            row_chunks = [c for c in chunks if c.get("chunk_kind") == "row"]
            self.assertGreaterEqual(len(row_chunks), 1)
            item = row_chunks[0]
            self.assertEqual(item["sheet_name"], "Security")
            self.assertEqual(item["row_index"], 1)
            self.assertEqual(item["chunk_kind"], "row")
            meta = chunk_item_to_index_meta(
                item,
                source="test.xlsx",
                file_type="xlsx",
                doc_hash="abc",
                ingested_at="2026-01-01T00:00:00Z",
                chunk_index=0,
                scope_fields={"project_id": "proj-a", "org_id": "org-a"},
            )
            self.assertEqual(meta["sheet_name"], "Security")
            self.assertEqual(meta["row_index"], 1)
            self.assertEqual(meta["chunk_kind"], "row")
        finally:
            if os.path.exists(path):
                try:
                    os.unlink(path)
                except PermissionError:
                    pass

    def test_proposed_solution_triggers_qa_format(
        self,
        mock_cfg: MagicMock,
        _mock_acl: MagicMock,
    ) -> None:
        self._mock_config(mock_cfg)
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        try:
            pd.DataFrame({
                "Item": ["2.1"],
                "Requirement": ["PCI certified?"],
                "Proposed Solution": ["Yes, SOC2 Type II."],
            }).to_excel(path, sheet_name="Compliance", index=False)
            chunks, _, _ = parse_file_chunks_with_quarantine(path)
            row = next(c for c in chunks if c.get("chunk_kind") == "row")
            self.assertIn("Question:", row["embed_text"])
            self.assertIn("Answer:", row["embed_text"])
            self.assertNotIn(row["rerank_text"], row["embed_text"])
        finally:
            if os.path.exists(path):
                try:
                    os.unlink(path)
                except PermissionError:
                    pass

    def test_sheet_name_filter_in_chroma_where(
        self,
        _mock_cfg: MagicMock,
        _mock_acl: MagicMock,
    ) -> None:
        clause = build_chroma_where(filter_sheet_name="Security")
        self.assertIsNotNone(clause)
        self.assertEqual(clause, {"sheet_name": {"$eq": "Security"}})

    def test_absent_in_and_period_filters(
        self,
        _mock_cfg: MagicMock,
        _mock_acl: MagicMock,
    ) -> None:
        absent_clause = build_chroma_where(filter_absent_in="Vendor B")
        self.assertEqual(absent_clause, {"absent_in": {"$contains": "Vendor B"}})
        period_clause = build_chroma_where(filter_period="Q1 2024")
        self.assertEqual(period_clause, {"period": {"$eq": "Q1 2024"}})


    def test_summary_includes_column_types(
        self,
        mock_cfg: MagicMock,
        _mock_acl: MagicMock,
    ) -> None:
        self._mock_config(mock_cfg)
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        try:
            pd.DataFrame({
                "Item": ["1"],
                "Answer": ["Yes"],
            }).to_excel(path, sheet_name="Data", index=False)
            chunks, _, _ = parse_file_chunks_with_quarantine(path)
            summary = next(c for c in chunks if c.get("chunk_kind") == "summary")
            self.assertIn("columns", summary)
            self.assertIn("column_types_json", summary)
        finally:
            if os.path.exists(path):
                try:
                    os.unlink(path)
                except PermissionError:
                    pass


if __name__ == "__main__":
    unittest.main()
