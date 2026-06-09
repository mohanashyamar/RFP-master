"""Load Excel, CSV, and TSV into per-sheet dataframes."""

from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd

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


def read_xlsx_frames_flatten_merges(filepath: str) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, Any]]]:
    from openpyxl import load_workbook

    wb = load_workbook(filepath, data_only=True)
    sheet_meta: dict[str, dict[str, Any]] = {}
    for ws in wb.worksheets:
        for mr in tuple(ws.merged_cells.ranges):
            val = ws.cell(row=mr.min_row, column=mr.min_col).value
            rng = str(mr)
            ws.unmerge_cells(rng)
            for row in range(mr.min_row, mr.max_row + 1):
                for col in range(mr.min_col, mr.max_col + 1):
                    ws.cell(row=row, column=col).value = val
        for table in ws.tables.values():
            display = str(getattr(table, "displayName", "") or getattr(table, "name", "")).strip()
            if display:
                sheet_meta[ws.title] = {"excel_table_name": display}
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    xl = pd.ExcelFile(buf)
    out: dict[str, pd.DataFrame] = {}
    for sname in xl.sheet_names:
        out[sname] = pd.read_excel(
            xl, sheet_name=sname, dtype=str, keep_default_na=False,
        )
    return out, sheet_meta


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
            for row in range(rlo, min(rhi, len(out))):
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
        log.error(f"  [ERROR] Could not read Excel {name}: {exc}")
        return None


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
    try:
        if ext in _OPENPYXL_EXTENSIONS:
            first_sheet = None
            try:
                probe = pd.ExcelFile(filepath)
                first_sheet = probe.sheet_names[0] if probe.sheet_names else None
            except Exception:
                first_sheet = None
            sheet_cfg = resolve_sheet_config(source_name, first_sheet or "")
            flatten = (
                sheet_cfg.excel_flatten_merges
                if sheet_cfg.excel_flatten_merges is not None
                else ingest_cfg.excel_flatten_merges
            )
            if flatten:
                frames, sheet_meta = read_xlsx_frames_flatten_merges(filepath)
                return frames, sheet_meta
        xl = _read_excel_with_engine(filepath, ext)
        if xl is None:
            return None
        out: dict[str, pd.DataFrame] = {}
        for sname in xl.sheet_names:
            sheet_cfg = resolve_sheet_config(source_name, sname)
            flatten = (
                sheet_cfg.excel_flatten_merges
                if sheet_cfg.excel_flatten_merges is not None
                else ingest_cfg.excel_flatten_merges
            )
            frame = pd.read_excel(
                xl, sheet_name=sname, dtype=str, keep_default_na=False,
            )
            if flatten and ext == ".xls":
                frame = _apply_xls_merged_cells(filepath, sname, frame)
            out[sname] = frame
        return out, sheet_meta
    except Exception as e:
        log.error(f"  [ERROR] Could not read Excel {os.path.basename(filepath)}: {e}")
        return None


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
            log.error(f"  [ERROR] Could not read {ext} {name}: {exc}")
            return None
    if last_error is not None:
        log.error(f"  [ERROR] Could not decode {ext} {name}: {last_error}")
    return None


def sheet_label_for_delimited(filepath: str, ext: str) -> str:
    stem = Path(filepath).stem
    return stem if stem else ("TSV" if ext == ".tsv" else "CSV")
