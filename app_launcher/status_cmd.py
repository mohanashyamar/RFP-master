"""Status probe helpers for app.py CLI."""

from __future__ import annotations

from app_launcher.runtime import (
    LABEL_BENCH_UI,
    LABEL_RAG_STUDIO,
    STATUS_OFFLINE,
    STATUS_RUNNING,
)

def _status_get_json(url: str, timeout: float = 3.0):
    import httpx

    try:
        response = httpx.get(url, timeout=timeout)
        if not response.headers.get("content-type", "").startswith("application/json"):
            return None
        return response.json()
    except Exception:
        return None


def _status_http_ok(url: str, timeout: float = 3.0) -> bool:
    import httpx

    try:
        response = httpx.get(url, timeout=timeout)
        return response.status_code < 500
    except Exception:
        return False


def _status_api_row(api_base: str, api_port: int, api_data: dict | None) -> tuple[str, str, str, str]:
    if api_data is None:
        return (
            "API",
            api_base,
            STATUS_OFFLINE,
            f"run: python app.py start --api --api-port {api_port}",
        )
    db_ready = bool(api_data.get("db_ready"))
    chunks = api_data.get("chunk_count")
    model = api_data.get("embedding_model") or ""
    detail = f"db_ready={db_ready}"
    if chunks is not None:
        detail += f", chunks={chunks}"
    if model:
        detail += f", model={model}"
    return ("API", api_base, STATUS_RUNNING, detail)


def _status_ui_row(ui_base: str, ui_ok: bool) -> tuple[str, str, str, str]:
    if ui_ok:
        return (LABEL_RAG_STUDIO, ui_base, STATUS_RUNNING, "product UI")
    return (LABEL_RAG_STUDIO, ui_base, STATUS_OFFLINE, "run: python app.py")


def _status_bench_row(bench_base: str, bench_ok: bool) -> tuple[str, str, str, str]:
    bench_url = f"{bench_base}/bench.html"
    if bench_ok:
        return (LABEL_BENCH_UI, bench_url, STATUS_RUNNING, "optimization / test UI")
    return (LABEL_BENCH_UI, bench_url, STATUS_OFFLINE, "run: python app.py")


def _status_kb_row(api_base: str, api_data: dict | None) -> tuple[str, str, str, str] | None:
    if api_data is None:
        return None
    stat = _status_get_json(f"{api_base}/api/status")
    if not stat:
        return None
    chunks = stat.get("chunk_count", 0)
    sources = stat.get("source_files") or []
    n_sources = len(sources) if isinstance(sources, list) else 0
    status = "[green]indexed[/green]" if chunks else "[yellow]empty[/yellow]"
    return ("Knowledge Base", "", status, f"{chunks:,} chunks - {n_sources} files")

status_get_json = _status_get_json
status_http_ok = _status_http_ok
status_api_row = _status_api_row
status_ui_row = _status_ui_row
status_bench_row = _status_bench_row
status_kb_row = _status_kb_row
