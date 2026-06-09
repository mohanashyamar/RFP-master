"""
Regression tests for Excel tabular (row KV) ingestion.
"""

from __future__ import annotations

import os
import tempfile
import unittest
import warnings
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
from openpyxl import Workbook

from local_rag.ingest import parse_files


@contextmanager
def _patch_excel_ingest(
    *,
    mode: str = "tabular",
    flatten_merges: bool = True,
    anchor_column: str | None = None,
):
    mock = MagicMock()
    ingest = MagicMock()
    ingest.excel_markdown_mode = mode
    ingest.excel_flatten_merges = flatten_merges
    ingest.anchor_column = anchor_column
    ingest.anchor_column_index = 0
    ingest.tabular_matrix_threshold = 0.5
    ingest.tabular_transposed_threshold = 0.5
    ingest.tabular_pivot_threshold = 0.5
    ingest.tabular_min_shape_confidence = 0.5
    ingest.tabular_group_summary_max_rows = 20
    ingest.tabular_sheet_overrides = {}
    ingest.tabular_file_overrides = {}
    mock.return_value.ingest = ingest
    with patch("local_rag.runtime_config.access.active_rag_config", mock):
        yield


def _row_only_chunks(chunks: list[tuple[str, dict]]) -> list[str]:
    return [t for t, m in chunks if m.get("chunk_kind") == "row"]


class ExcelTabularIngestTestCase(unittest.TestCase):
    def test_tabular_row_chunks_use_key_value_pairs(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        try:
            pd.DataFrame({"ColA": ["a1"], "ColB": ["b1"]}).to_excel(
                path, sheet_name="S1", index=False,
            )
            with _patch_excel_ingest(mode="tabular"):
                chunks = list(parse_files.parse_file(path))
            self.assertGreaterEqual(len(chunks), 2)
            row_chunks = [t for t in _row_only_chunks(chunks) if "[Anchor: a1]" in t]
            self.assertEqual(len(row_chunks), 1)
            self.assertIn("ColB: b1", row_chunks[0])
            self.assertNotRegex(row_chunks[0], r"\|\s*ColA\s*\|")
            summary_chunks = [t for t, m in chunks if m.get("chunk_kind") == "summary"]
            self.assertEqual(len(summary_chunks), 1)
        finally:
            try:
                os.unlink(path)
            except PermissionError:
                pass

    def test_row_chunk_includes_one_line_sheet_context(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        try:
            pd.DataFrame({"Vendor": ["Firefly"], "Cost": ["200k"]}).to_excel(
                path, sheet_name="Pricing", index=False,
            )
            with _patch_excel_ingest(mode="tabular"):
                chunks = list(parse_files.parse_file(path))
            row_text = next(t for t in _row_only_chunks(chunks) if "Firefly" in t)
            self.assertIn("Context:", row_text)
            self.assertIn("Sheet: Pricing", row_text)
            self.assertIn("[Anchor: Firefly]", row_text)
            self.assertIn("Cost: 200k", row_text)
        finally:
            try:
                os.unlink(path)
            except PermissionError:
                pass

    def test_long_answer_cell_preserved_in_index_chunk(self) -> None:
        long_answer = (
            "We maintain VPN safeguards including MFA and split tunneling policies. "
            + "Further, Excelacom has the following practices in place for remote access: "
            + " ".join(f"({i}) documented control with annual review." for i in range(1, 16))
        )
        self.assertGreater(len(long_answer), 650)
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        try:
            pd.DataFrame({
                "Item": ["1.20"],
                "Question": ["Describe VPN and remote access controls."],
                "Vendor Response": [long_answer],
            }).to_excel(path, sheet_name="Security", index=False)
            with _patch_excel_ingest(mode="tabular"):
                chunks = list(parse_files.parse_file(path))
            row_pairs = [(t, m) for t, m in chunks if m.get("chunk_kind") == "row"]
            self.assertGreaterEqual(len(row_pairs), 1)
            text, meta = row_pairs[0]
            self.assertIn("(15) documented control", text)
            self.assertNotIn("truncated", meta)
            rerank = meta.get("rerank_text", "")
            self.assertIn("Answer:", rerank)
            self.assertIn("(15) documented control", rerank)
        finally:
            try:
                os.unlink(path)
            except PermissionError:
                pass

    def test_row_embed_text_uses_question_answer_when_columns_detected(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        try:
            pd.DataFrame({
                "Item": ["1.01"],
                "Question": ["Do you use generative AI on client data?"],
                "Vendor Response": ["No."],
            }).to_excel(path, sheet_name="Compliance", index=False)
            with _patch_excel_ingest(mode="tabular", anchor_column="Item"):
                chunks = list(parse_files.parse_file(path))
            row_text = next(t for t in _row_only_chunks(chunks) if "generative AI" in t)
            self.assertIn("Question:", row_text)
            self.assertIn("Answer:", row_text)
            self.assertIn("Answer: No.", row_text)
            self.assertIn("[Anchor: 1.01]", row_text)
        finally:
            try:
                os.unlink(path)
            except PermissionError:
                pass

    def test_row_embed_text_includes_no_answer(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        try:
            pd.DataFrame({
                "Item": ["2.10"],
                "Requirement": ["PCI DSS certified?"],
                "Vendor Response": ["No"],
            }).to_excel(path, sheet_name="Security", index=False)
            with _patch_excel_ingest(mode="tabular"):
                chunks = list(parse_files.parse_file(path))
            row_text = next(t for t in _row_only_chunks(chunks) if "PCI" in t)
            self.assertIn("Answer: No", row_text)
        finally:
            try:
                os.unlink(path)
            except PermissionError:
                pass

    def test_rerank_text_shorter_than_index_chunk(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        try:
            df = pd.DataFrame({
                "Item": ["1.15"],
                "Attachment C - RFP - Security.1": [
                    "Have you obtained any industry security certificates?",
                ],
                "Attachment C - RFP - Security.2": [
                    "Yes, ISO 27001:2013 and CMMI V2.0 certification.",
                ],
            })
            df.to_excel(path, sheet_name="D. Security", index=False)
            with _patch_excel_ingest(mode="tabular"):
                chunks = list(parse_files.parse_file(path))
            row_pairs = [(t, m) for t, m in chunks if m.get("chunk_kind") == "row"]
            self.assertGreaterEqual(len(row_pairs), 1)
            text, meta = row_pairs[0]
            rerank = meta.get("rerank_text", "")
            self.assertLess(len(rerank), len(text))
            self.assertIn("Question:", rerank)
            self.assertIn("Answer:", rerank)
            self.assertIn("ISO 27001", rerank)
        finally:
            try:
                os.unlink(path)
            except PermissionError:
                pass

    def test_anchor_column_prepended_when_configured(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        try:
            pd.DataFrame({
                "Req ID": ["REQ-001"],
                "Cost": ["200k"],
            }).to_excel(path, sheet_name="S1", index=False)
            with _patch_excel_ingest(mode="tabular", anchor_column="Req ID"):
                chunks = list(parse_files.parse_file(path))
            row_text = next(t for t in _row_only_chunks(chunks) if "Cost: 200k" in t)
            row_line = row_text.strip().split("\n")[-1]
            self.assertIn("[Anchor: REQ-001]", row_line)
            self.assertNotIn("Req ID:", row_line)
        finally:
            try:
                os.unlink(path)
            except PermissionError:
                pass

    def test_vertical_merge_flatten_replicates_label_into_rows(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        wb = Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = "MS"
        ws["A1"] = "H1"
        ws["B1"] = "H2"
        ws["A2"] = "Cat"
        ws.merge_cells("A2:A3")
        ws["B2"] = "v1"
        ws["B3"] = "v2"
        wb.save(path)
        try:
            with _patch_excel_ingest(mode="tabular", flatten_merges=True):
                chunks = list(parse_files.parse_file(path))
            row_bodies = [t for t in _row_only_chunks(chunks) if "H2:" in t]
            cat_rows = [t for t in row_bodies if "Cat" in t or "[Anchor: Cat]" in t]
            self.assertEqual(len(cat_rows), 2)
        finally:
            try:
                os.unlink(path)
            except PermissionError:
                pass

    def test_duplicate_column_headers_do_not_crash_summary(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        wb = Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = "DupCols"
        ws["A1"] = "Status"
        ws["B1"] = "Status"
        ws["A2"] = "Open"
        ws["B2"] = "Closed"
        wb.save(path)
        try:
            with _patch_excel_ingest(mode="tabular"):
                chunks = list(parse_files.parse_file(path))
            summaries = [t for t, m in chunks if m.get("chunk_kind") == "summary"]
            self.assertEqual(len(summaries), 1)
            self.assertIn("Status", summaries[0])
        finally:
            try:
                os.unlink(path)
            except PermissionError:
                pass

    def test_pandas_gfm_legacy_emits_markdown_table(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            path = tmp.name
        try:
            pd.DataFrame({"ColA": ["a1"], "ColB": ["b1"]}).to_excel(
                path, sheet_name="S1", index=False,
            )
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                with patch.dict(os.environ, {"INGEST_ALLOW_LEGACY_EXCEL": "1"}, clear=False):
                    with _patch_excel_ingest(mode="pandas_gfm"):
                        chunks = list(parse_files.parse_file(path))
            self.assertTrue(any(isinstance(w.message, DeprecationWarning) for w in caught))
            text, meta = chunks[0]
            self.assertIn("## S1", text)
            self.assertRegex(text, r"\|\s*ColA\s*\|")
            self.assertEqual(meta["type"], "xlsx")
        finally:
            try:
                os.unlink(path)
            except PermissionError:
                pass


if __name__ == "__main__":
    unittest.main()
