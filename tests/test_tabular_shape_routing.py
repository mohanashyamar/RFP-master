"""Tests for tabular shape routing and composite TWO_ZONE handling."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

from local_rag.ingest import parse_files
from local_rag.ingest.tabular.shape_routing import effective_chunk_shape, resolve_emit_shape
from local_rag.ingest.tabular.tabular_config import SheetTabularConfig
from local_rag.ingest.tabular.types import ShapeReport, SheetShapeType


@patch("local_rag.runtime_config.access.active_rag_config")
class TabularShapeRoutingTestCase(unittest.TestCase):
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

    def test_two_zone_attaches_table_sub_shape(self, mock_cfg: MagicMock) -> None:
        self._patch(mock_cfg)
        raw = pd.DataFrame([
            ["Summary", "", ""],
            ["", "", ""],
            ["Feature", "Vendor A", "Vendor B"],
            ["Encryption", "Y", "N"],
            ["Backups", "N", "Y"],
            ["DR", "Y", "Y"],
        ])
        cfg = SheetTabularConfig()
        shape = resolve_emit_shape(raw, sheet_cfg=cfg)
        self.assertEqual(shape.shape_type, SheetShapeType.TWO_ZONE)
        self.assertIsNotNone(shape.table_shape)
        self.assertEqual(shape.table_shape.shape_type, SheetShapeType.MATRIX)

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

    def test_confidence_floor_downgrades_weak_shape(self, mock_cfg: MagicMock) -> None:
        self._patch(mock_cfg)
        df = pd.DataFrame([
            ["Group", "Metric", "Value"],
            ["A", "One", "1"],
            ["A", "Two", "2"],
            ["B", "Three", "3"],
            ["B", "Four", "4"],
        ])
        cfg = SheetTabularConfig(pivot_threshold=0.3, min_shape_confidence=0.9)
        shape = resolve_emit_shape(df, sheet_cfg=cfg)
        self.assertEqual(shape.shape_type, SheetShapeType.FLAT)

    def test_effective_chunk_shape_uses_table_subshape(self, mock_cfg: MagicMock) -> None:
        self._patch(mock_cfg)
        table = ShapeReport(
            shape_type=SheetShapeType.MATRIX,
            header_rows=(0,),
            data_start_row=1,
            confidence=0.8,
        )
        zone = ShapeReport(
            shape_type=SheetShapeType.TWO_ZONE,
            header_rows=(0,),
            data_start_row=0,
            zone_divider_row=2,
            confidence=0.8,
            table_shape=table,
        )
        self.assertEqual(effective_chunk_shape(zone).shape_type, SheetShapeType.MATRIX)


if __name__ == "__main__":
    unittest.main()
