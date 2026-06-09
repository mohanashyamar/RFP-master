"""Unit tests for tabular normalization helpers."""

from __future__ import annotations

import unittest

import pandas as pd

from local_rag.ingest.tabular.columns import collapse_duplicate_header_columns
from local_rag.ingest.tabular.normalize import (
    apply_compound_header_rows,
    detect_multi_header_rows,
    extract_flat_preamble,
    is_section_label_row,
    normalize_tabular_dataframe,
    should_keep_uniform_row,
)
from local_rag.ingest.tabular.text_format import infer_column_types, make_sheet_summary


class TabularNormalizeTestCase(unittest.TestCase):
    def test_group_header_pair_detection(self) -> None:
        df = pd.DataFrame([
            ["Security", "Security", "Performance", "Performance"],
            ["Requirement", "Response", "Benchmark", "Target"],
            ["SSO", "SAML2", "p99", "< 200ms"],
        ])
        rows = detect_multi_header_rows(df)
        self.assertEqual(rows, (0, 1))
        normalized = apply_compound_header_rows(df, rows)
        self.assertIn("Security_Requirement", normalized.columns)
        self.assertIn("Performance_Benchmark", normalized.columns)

    def test_collapse_duplicate_header_columns(self) -> None:
        headers = ["Security", "Security__2", "Item"]
        keep = collapse_duplicate_header_columns(headers)
        self.assertEqual(keep, [0, 2])

    def test_extract_flat_preamble(self) -> None:
        df = pd.DataFrame([
            ["Acme Corp Price List", "", ""],
            ["", "", ""],
            ["SKU", "Name", "Price"],
            ["1", "Widget", "10"],
        ])
        lines, remainder, skip = extract_flat_preamble(df)
        self.assertGreaterEqual(len(lines), 1)
        self.assertEqual(skip, 2)
        self.assertEqual(list(remainder.iloc[0]), ["SKU", "Name", "Price"])

    def test_section_label_row_kept_in_normalize(self) -> None:
        df = pd.DataFrame([
            ["Section", "Value"],
            ["OVERVIEW", ""],
            ["1", "Alpha"],
        ])
        out = normalize_tabular_dataframe(df)
        labels = out.iloc[:, 0].tolist()
        self.assertIn("OVERVIEW", labels)

    def test_uniform_compliant_row_kept(self) -> None:
        row = pd.Series(["COMPLIANT", "COMPLIANT", "COMPLIANT"])
        self.assertTrue(should_keep_uniform_row(row))

    def test_high_cardinality_summary_hint(self) -> None:
        df = pd.DataFrame({"Answer": [f"response-{i}" for i in range(20)]})
        summary, meta = make_sheet_summary("file.xlsx", "Sheet1", ["Answer"], df)
        self.assertIn("high-cardinality", summary)
        self.assertIn("column_types_json", meta)
        types = infer_column_types(df, ["Answer"])
        self.assertEqual(types["Answer"], "text")


if __name__ == "__main__":
    unittest.main()
