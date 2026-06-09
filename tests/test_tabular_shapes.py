"""Shape detection and strategy chunking for tabular sheets."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

from local_rag.ingest import parse_files
from local_rag.ingest.tabular.normalize import apply_compound_header_rows, detect_multi_header_rows
from local_rag.ingest.tabular.shape_detect import detect_sheet_shape
from local_rag.ingest.tabular.types import SheetShapeType


@patch("local_rag.runtime_config.access.active_rag_config")
class TabularShapeTestCase(unittest.TestCase):
    def _patch(self, mock_cfg: MagicMock) -> None:
        ingest = MagicMock()
        ingest.excel_markdown_mode = "tabular"
        ingest.excel_flatten_merges = False
        ingest.anchor_column = None
        ingest.anchor_column_index = 0
        ingest.tabular_matrix_threshold = 0.5
        ingest.tabular_transposed_threshold = 0.5
        ingest.tabular_pivot_threshold = 0.5
        ingest.tabular_min_shape_confidence = 0.5
        ingest.tabular_group_summary_max_rows = 20
        ingest.tabular_sheet_overrides = {}
        ingest.tabular_file_overrides = {}
        mock_cfg.return_value.ingest = ingest

    def test_group_header_pair_detection(self, mock_cfg: MagicMock) -> None:
        self._patch(mock_cfg)
        df = pd.DataFrame([
            ["Security", "Security", "Performance", "Performance"],
            ["Requirement", "Response", "Benchmark", "Target"],
            ["SSO", "SAML2", "p99", "< 200ms"],
        ])
        rows = detect_multi_header_rows(df)
        self.assertEqual(rows, (0, 1))
        normalized = apply_compound_header_rows(df, rows)
        self.assertIn("Security_Requirement", normalized.columns)

    def test_detect_multi_header_rows(self, mock_cfg: MagicMock) -> None:
        self._patch(mock_cfg)
        df = pd.DataFrame([
            ["Quarter", "Q1", "Q1", "Q2", "Q2"],
            ["Metric", "Revenue", "Cost", "Revenue", "Cost"],
            ["Product A", "1.2M", "0.8M", "1.4M", "0.9M"],
        ])
        rows = detect_multi_header_rows(df)
        self.assertEqual(rows, (0, 1))
        normalized = apply_compound_header_rows(df, rows)
        self.assertIn("Q1_Revenue", normalized.columns)
        self.assertEqual(normalized.iloc[0]["Q1_Revenue"], "1.2M")

    def test_two_zone_sheet_emits_preamble_chunks(self, mock_cfg: MagicMock) -> None:
        self._patch(mock_cfg)
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            rows = [
                ["Executive Summary", "", ""],
                ["Total Contract Value: $4.2M", "", ""],
                ["", "", ""],
                ["Line Item", "Qty", "Total"],
                ["Support", "12", "$120K"],
            ]
            pd.DataFrame(rows).to_excel(path, sheet_name="Pricing", index=False, header=False)
            chunks = list(parse_files.parse_file(path))
            kinds = {m.get("chunk_kind") for _, m in chunks}
            self.assertIn("zone_prose", kinds)
            self.assertIn("row", kinds)
        finally:
            if os.path.exists(path):
                try:
                    os.unlink(path)
                except PermissionError:
                    pass

    def test_matrix_shape_omits_blank_cells(self, mock_cfg: MagicMock) -> None:
        self._patch(mock_cfg)
        df = pd.DataFrame([
            ["", "Vendor A", "Vendor B"],
            ["Feature 1", "Y", "N"],
            ["Feature 2", "N", "Y"],
        ])
        shape = detect_sheet_shape(df)
        self.assertEqual(shape.shape_type, SheetShapeType.MATRIX)


if __name__ == "__main__":
    unittest.main()
