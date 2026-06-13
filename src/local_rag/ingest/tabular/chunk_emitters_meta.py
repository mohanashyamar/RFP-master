"""Shared chunk metadata helpers for tabular emitters."""


def meta_base(
    name: str,
    ext: str,
    sheet_idx: int,
    total: int,
    sheet_name: str,
    *,
    source_encoding: str | None = None,
    excel_table_name: str | None = None,
) -> dict:
    meta: dict = {
        "source": name,
        "type": ext.lstrip("."),
        "page": sheet_idx,
        "total": total,
        "sheet_name": sheet_name,
    }
    if source_encoding:
        meta["source_encoding"] = source_encoding
    if excel_table_name:
        meta["excel_table_name"] = excel_table_name
    return meta
