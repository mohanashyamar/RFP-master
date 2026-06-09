"""Regression tests for tabular shape detection."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

from local_rag.ingest.tabular.constants import _FLAT_FALLBACK_CONFIDENCE
from local_rag.ingest.tabular.normalize import detect_zone_divider_row
from local_rag.ingest.tabular.shape_detect import detect_sheet_shape
from local_rag.ingest.tabular.types import SheetShapeType


class TabularShapeDetectTestCase(unittest.TestCase):
    def test_flat_fallback_confidence_below_detected_shapes(self) -> None:
        df = pd.DataFrame([
            ["Item", "Qty", "Note"],
            ["A", "1", "alpha"],
            ["B", "2", "beta"],
        ])
        shape = detect_sheet_shape(df)
        self.assertEqual(shape.shape_type, SheetShapeType.FLAT)
        self.assertEqual(shape.confidence, _FLAT_FALLBACK_CONFIDENCE)
        self.assertLess(shape.confidence, 0.5)

    def test_transposed_detects_baseline_target_actual_headers(self) -> None:
        df = pd.DataFrame(
            [
                ["Revenue", "1M", "2M", "1.5M"],
                ["Cost", "0.5M", "0.8M", "0.7M"],
            ],
            columns=["Metric", "Baseline", "Target", "Actual"],
        )
        shape = detect_sheet_shape(df)
        self.assertEqual(shape.shape_type, SheetShapeType.TRANSPOSED)
        self.assertIn("Baseline", shape.value_columns)

    def test_pivot_threshold_default_requires_half_repetition(self) -> None:
        df = pd.DataFrame([
            ["Status", "Detail", "Value"],
            ["Open", "Row 1", "A"],
            ["Closed", "Row 2", "B"],
            ["Open", "Row 3", "C"],
            ["Closed", "Row 4", "D"],
        ])
        shape = detect_sheet_shape(df, pivot_threshold=0.5)
        self.assertEqual(shape.shape_type, SheetShapeType.FLAT)

    def test_zone_divider_cached_in_shape_report(self) -> None:
        df = pd.DataFrame([
            ["Summary line", "", ""],
            ["", "", ""],
            ["Feature", "Vendor A", "Vendor B"],
            ["Encryption", "Y", "N"],
        ])
        with patch(
            "local_rag.ingest.tabular.shape_detect.detect_zone_divider_row",
            wraps=detect_zone_divider_row,
        ) as mocked:
            shape = detect_sheet_shape(df)
        self.assertEqual(shape.shape_type, SheetShapeType.TWO_ZONE)
        self.assertEqual(mocked.call_count, 1)
        self.assertIsNotNone(shape.zone_divider_row)


if __name__ == "__main__":
    unittest.main()
