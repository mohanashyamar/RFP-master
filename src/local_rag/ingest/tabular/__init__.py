"""Tabular ingest: shape detection, normalization, and chunk emission."""

from local_rag.ingest.tabular.chunk_emitters import yield_sheet_chunks
from local_rag.ingest.tabular.loaders import (
    EXT_XLSM,
    EXT_XLSX,
    _EXCEL_EXTENSIONS,
    _TABULAR_EXTENSIONS,
    load_excel_sheet_frames,
    read_delimited_file,
    sheet_label_for_delimited,
)
from local_rag.ingest.tabular.normalize import (
    apply_true_header_row,
    detect_multi_header_rows,
    extract_flat_preamble,
    find_true_header_row_index,
    normalize_tabular_dataframe,
)
from local_rag.ingest.tabular.shape_detect import detect_sheet_shape

__all__ = [
    "EXT_XLSX",
    "_EXCEL_EXTENSIONS",
    "_TABULAR_EXTENSIONS",
    "apply_true_header_row",
    "detect_sheet_shape",
    "find_true_header_row_index",
    "load_excel_sheet_frames",
    "normalize_tabular_dataframe",
    "read_delimited_file",
    "sheet_label_for_delimited",
    "yield_sheet_chunks",
]
