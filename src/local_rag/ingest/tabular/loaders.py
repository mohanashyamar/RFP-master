"""Load Excel, CSV, and TSV into per-sheet dataframes."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pandas as pd

from local_rag.ingest.errors import CorruptedDocumentError, EncryptedDocumentError
from local_rag.ingest.tabular.constants import CSV_ENCODINGS
from local_rag.ingest.tabular.tabular_config import resolve_sheet_config
from local_rag.logger import log

EXT_XLSX = ".xlsx"
EXT_XLSM = ".xlsm"
EXT_XLSB = ".xlsb"
EXT_ODS = ".ods"
_EXCEL_EXTENSIONS = {EXT_XLSX, EXT_XLSM, EXT_XLSB, EXT_ODS, ".xls"}
_TABULAR_EXTENSIONS = {".csv", ".tsv", EXT_XLSX, EXT_XLSM, EXT_XLSB, EXT_ODS, ".xls"}
_OPENPYXL_EXTENSIONS = {EXT_XLSX, EXT_XLSM}
_ENCRYPTED_MARKERS = ("encrypted", "password", "protected", "decryption")


def _classify_parse_error(exc: Exception, name: str) -> CorruptedDocumentError | EncryptedDocumentError:
    msg = str(exc).lower()
    if any(marker in msg for marker in _ENCRYPTED_MARKERS):
        return EncryptedDocumentError(f"Password-protected or encrypted file {name}: {exc}")
    return CorruptedDocumentError(f"Could not read {name}: {exc}")


def _resolve_excel_flatten_merges(sheet_cfg, ingest_cfg) -> bool:
    if sheet_cfg.excel_flatten_merges is not None:
        return sheet_cfg.excel_flatten_merges
    return ingest_cfg.excel_flatten_merges


def _read_sheet_frame(
    xl: pd.ExcelFile,
    *,
    filepath: str,
    ext: str,
    sheet_name: str,
    flatten: bool,
) -> pd.DataFrame:
    frame = pd.read_excel(
        xl, sheet_name=sheet_name, dtype=str, keep_default_na=False,
    )
    if flatten and ext == ".xls":
        return _apply_xls_merged_cells(filepath, sheet_name, frame)
    return frame


def read_xlsx_frames_flatten_merges(filepath: str) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, Any]]]:
    from openpyxl import load_workbook

    from local_rag.ingest.tabular.loaders_xlsx_merge import (
        excel_table_meta_for_sheet,
        unmerge_worksheet_cells,
        worksheet_to_dataframe,
    )

    wb = load_workbook(filepath, data_only=True)
    frames: dict[str, pd.DataFrame] = {}
    sheet_meta: dict[str, dict[str, Any]] = {}
    try:
        for ws in wb.worksheets:
            unmerge_worksheet_cells(ws)
            table_meta = excel_table_meta_for_sheet(ws)
            if table_meta is not None:
                sheet_meta[ws.title] = table_meta
            frames[ws.title] = worksheet_to_dataframe(ws)
    finally:
        wb.close()
    return frames, sheet_meta


def _forward_fill_merged_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Approximate merge flatten for .xls by forward-filling label columns."""
    if df.empty:
        return df
    df = df.copy()
    for col in df.columns:
        series = df[col].replace("", pd.NA)
        if series.isna().sum() > len(series) * 0.2:
            df[col] = series.ffill().fillna("")
    return df


def _apply_xls_merged_cells(filepath: str, sheet_name: str, df: pd.DataFrame) -> pd.DataFrame:
    """Fill xlrd merged cell ranges when available; fall back to NA-ratio ffill."""
    try:
        import xlrd

        book = xlrd.open_workbook(filepath, formatting_info=True)
        sheet = book.sheet_by_name(sheet_name)
        out = df.copy()
        for rlo, rhi, clo, chi in sheet.merged_cells:
            value = str(sheet.cell_value(rlo, clo)).strip()
            if value in {"", "None", "nan"}:
                continue
            # pd.read_excel consumes row 0 as the header, so data row 0 is Excel row 1.
            start_row = max(0, rlo - 1)
            end_row = min(max(0, rhi - 1), len(out))
            for row in range(start_row, end_row):
                for col in range(clo, min(chi, len(out.columns))):
                    out.iat[row, col] = value
        return out
    except Exception:
        return _forward_fill_merged_columns(df)


def _read_excel_with_engine(filepath: str, ext: str) -> pd.ExcelFile | None:
    name = os.path.basename(filepath)
    try:
        if ext == EXT_XLSB:
            return pd.ExcelFile(filepath, engine="pyxlsb")
        if ext == EXT_ODS:
            return pd.ExcelFile(filepath, engine="odf")
        return pd.ExcelFile(filepath)
    except ImportError as exc:
        log.error(
            "  [ERROR] Could not read %s %s — missing optional dependency: %s",
            ext,
            name,
            exc,
        )
        return None
    except Exception as exc:
        log.error("  [ERROR] Could not read Excel %s: %s", name, exc)
        raise _classify_parse_error(exc, name) from exc


def load_excel_sheet_frames(
    filepath: str,
    ext: str,
    *,
    source_name: str | None = None,
) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, Any]]] | None:
    from local_rag.runtime_config.access import active_rag_config

    ingest_cfg = active_rag_config().ingest
    source_name = source_name or os.path.basename(filepath)
    sheet_meta: dict[str, dict[str, Any]] = {}
    name = os.path.basename(filepath)
    try:
        if ext in _OPENPYXL_EXTENSIONS:
            first_sheet = None
            try:
                with pd.ExcelFile(filepath) as probe:
                    first_sheet = probe.sheet_names[0] if probe.sheet_names else None
            except Exception:
                first_sheet = None
            sheet_cfg = resolve_sheet_config(source_name, first_sheet or "")
            if _resolve_excel_flatten_merges(sheet_cfg, ingest_cfg):
                frames, sheet_meta = read_xlsx_frames_flatten_merges(filepath)
                return frames, sheet_meta
        xl = _read_excel_with_engine(filepath, ext)
        if xl is None:
            return None
        with xl:
            out: dict[str, pd.DataFrame] = {}
            for sname in xl.sheet_names:
                sheet_cfg = resolve_sheet_config(source_name, sname)
                flatten = _resolve_excel_flatten_merges(sheet_cfg, ingest_cfg)
                out[sname] = _read_sheet_frame(
                    xl, filepath=filepath, ext=ext, sheet_name=sname, flatten=flatten,
                )
            return out, sheet_meta
    except (CorruptedDocumentError, EncryptedDocumentError):
        raise
    except Exception as exc:
        log.error("  [ERROR] Could not read Excel %s: %s", name, exc)
        raise _classify_parse_error(exc, name) from exc


def read_delimited_file(filepath: str, ext: str) -> tuple[pd.DataFrame, str] | None:
    sep = "\t" if ext == ".tsv" else ","
    name = os.path.basename(filepath)
    last_error: Exception | None = None
    for encoding in CSV_ENCODINGS:
        try:
            frame = pd.read_csv(
                filepath,
                dtype=str,
                keep_default_na=False,
                sep=sep,
                encoding=encoding,
            )
            return frame, encoding
        except UnicodeDecodeError as exc:
            last_error = exc
            continue
        except Exception as exc:
            log.error("  [ERROR] Could not read %s %s: %s", ext, name, exc)
            raise _classify_parse_error(exc, name) from exc
    if last_error is not None:
        log.error("  [ERROR] Could not decode %s %s: %s", ext, name, last_error)
        raise _classify_parse_error(last_error, name) from last_error
    return None


def sheet_label_for_delimited(filepath: str, ext: str) -> str:
    stem = Path(filepath).stem
    if stem:
        return stem
    return "TSV" if ext == ".tsv" else "CSV"
