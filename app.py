"""
app.py — RFP Knowledge Base CLI
--------------------------------
Single entry-point for all project commands.

Usage:
  python app.py             Start API + RAG Studio + bench UI + MCP (dev default)
  python app.py setup       First-time install (venv + npm deps + folders)
  python app.py start       Same as default — all dev services together
  python app.py start --no-mcp        Skip MCP bridge (saves RAM)
  python app.py start --no-bench-ui     Skip optimization bench (port 3001)
  python app.py start --no-product-ui   Skip RAG Studio product UI (port 3000)
  python app.py start --api             API only
  python app.py start --ui              Both UIs only (no API/MCP)
  python app.py start --open            Open RAG Studio in browser when ready
  python app.py status      Show live health of all services
"""

from __future__ import annotations

import os
import sys


def _bootstrap_stdio() -> None:
    """Console UTF-8 setup (not MCP transport). MCP uses HTTP gateway only."""
    if sys.platform == "win32":
        os.environ.setdefault("PYTHONUTF8", "1")
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_bootstrap_stdio()

from app_launcher.python_bootstrap import ensure_project_interpreter

if __name__ == "__main__":
    ensure_project_interpreter()

from app_launcher.dev_cmd import run_dev
from app_launcher.runtime import (
    DEFAULT_API_PORT,
    DEFAULT_BENCH_UI_PORT,
    DEFAULT_MCP_PORT,
    DEFAULT_UI_PORT,
    LABEL_BENCH_UI,
    LABEL_RAG_STUDIO,
    LOGS,
    ROOT,
    UI_DIR,
    assert_mcp_alive_after_api,
    assert_processes_alive,
    banner,
    configure_hf_offline_for_cli,
    ensure_port_free,
    ensure_ui_node_modules,
    launch_api_and_mcp,
    launch_ui_processes,
    launcher_log,
    maybe_open_product_browser,
    monitor_running_processes,
    npm_cmd,
    prepare_api_port,
    print_running_services_summary,
    python_executable,
    stop_all_processes,
    wait_api_models_loaded,
)
from app_launcher.runtime import console
from app_launcher.status_cmd import (
    status_api_row,
    status_bench_row,
    status_get_json,
    status_http_ok,
    status_kb_row,
    status_ui_row,
)

import shutil
import subprocess
import sys

import typer
from rich.table import Table

# ── Globals ──────────────────────────────────────────────────────────────────

app = typer.Typer(no_args_is_help=True, add_completion=False)


def _install_python_dependencies() -> None:
    """Install kernel deps via uv (when lockfile present) or pip fallback."""
    py = python_executable()
    uv_lock = ROOT / "uv.lock"
    uv_exe = shutil.which("uv")
    if uv_exe and uv_lock.is_file():
        console.print("[blue]>[/blue] Installing Python dependencies (uv sync)…")
        uv_result = subprocess.run(
            [uv_exe, "sync", "--frozen", "--no-build", "--group", "dev"],
            cwd=str(ROOT),
        )
        if uv_result.returncode == 0:
            console.print("[green]OK[/green] Python dependencies installed (uv sync)")
            return
        console.print("[yellow]![/yellow] uv sync failed; falling back to pip…")
    console.print("[blue]>[/blue] Installing Python dependencies (pip)…")
    subprocess.run([py, "-m", "pip", "install", "--upgrade", "pip", "-q"], check=True)
    subprocess.run(
        [py, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")],
        check=True,
    )
    subprocess.run([py, "-m", "pip", "install", "-e", str(ROOT)], check=True)
    console.print("[green]OK[/green] Python dependencies installed (including local-rag)")


# ── Commands ──────────────────────────────────────────────────────────────────

@app.command()
def setup() -> None:
    """
    First-time setup: create virtualenv, install Python & Node dependencies,
    and create required project directories.
    """
    banner()
    console.rule("[bold]Setup[/bold]")

    # 1. Virtual environment
    venv_dir = ROOT / ".venv"
    if not venv_dir.exists():
        console.print("[blue]>[/blue] Creating Python virtual environment (.venv)…")
        subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
        console.print("[green]OK[/green] Virtual environment created")
    else:
        console.print("[green]OK[/green] Virtual environment already exists")

    # 2. Python dependencies
    _install_python_dependencies()

    # 3. Project directories
    for folder in ("knowledge_base", "vector_db", "logs", "projects"):
        (ROOT / folder).mkdir(exist_ok=True)
    console.print("[green]OK[/green] Project folders ready (knowledge_base, vector_db, logs, projects)")

    # 4. Node.js dependencies for UI
    if not (UI_DIR / "node_modules").exists():
        console.print("[blue]>[/blue] Installing Node.js dependencies for UI…")
        result = subprocess.run(npm_cmd() + ["install"], cwd=str(UI_DIR))
        if result.returncode != 0:
            console.print(
                "[yellow]![/yellow]  npm install failed - make sure Node.js is installed "
                "(https://nodejs.org). UI will not work without it."
            )
        else:
            console.print("[green]OK[/green] Node.js dependencies installed")
    else:
        console.print("[green]OK[/green] Node.js dependencies already installed")

    console.print()
    console.print("[bold green]Setup complete![/bold green]")
    console.print(
        "  Next: add documents to [bold]knowledge_base/[/bold] or use the UI upload, "
        "then run [bold]python app.py ingest[/bold]"
    )


@app.command()
def ingest() -> None:
    """Deprecated in strict mode: use UI upload + Ingest from Knowledge Base page."""
    banner()
    console.rule("[bold]Ingesting Documents[/bold]")
    console.print(
        "[yellow]![/yellow] Local folder ingestion is disabled.\n"
        "  Use [bold]UI -> Knowledge Base[/bold]: upload files to staging, then click [bold]Ingest[/bold]."
    )
    raise typer.Exit(1)

@app.command()
def start(
    api: bool = typer.Option(False, "--api", help="Start only the FastAPI server"),
    ui:  bool = typer.Option(False, "--ui",  help="Start only the React UI panel"),
    with_mcp: bool = typer.Option(
        False,
        "--with-mcp/--no-mcp",
        help="Also start MCP HTTP gateway on port 8081 (use app.py dev for daily MCP work).",
    ),
    open_browser: bool = typer.Option(
        False,
        "--open",
        help="Open the UI in the default browser once Vite is ready.",
    ),
    api_port: int = typer.Option(
        DEFAULT_API_PORT,
        "--api-port",
        help="Port for the FastAPI server (Vite dev proxy uses this via SMARTD_API_PORT).",
    ),
    ui_port: int = typer.Option(
        DEFAULT_UI_PORT,
        "--ui-port",
        help="Port for RAG Studio product UI (Vite index.html).",
    ),
    bench_ui_port: int = typer.Option(
        DEFAULT_BENCH_UI_PORT,
        "--bench-ui-port",
        help="Port for optimization bench UI (Vite bench.html).",
    ),
    install_ui_deps: bool = typer.Option(
        False,
        "--install-ui-deps",
        help="If ui/node_modules is missing, run npm install automatically.",
    ),
    no_bench_ui: bool = typer.Option(
        False,
        "--no-bench-ui",
        help="Do not start optimization bench UI (internal test panel).",
    ),
    no_product_ui: bool = typer.Option(
        False,
        "--no-product-ui",
        help="Do not start RAG Studio product UI.",
    ),
    bench_ui_only: bool = typer.Option(
        False,
        "--bench-ui-only",
        help="Start only the bench UI (no RAG Studio product UI).",
    ),
) -> None:
    """
    Start dev services. Default: API + RAG Studio + bench UI + MCP together.
    Use --no-mcp / --no-bench-ui when trimming for production-like runs.
    """
    start_api = not ui
    start_ui = not api
    start_mcp = start_api and with_mcp
    start_product_ui = start_ui and not no_product_ui and not bench_ui_only
    start_bench_ui = start_ui and not no_bench_ui

    configure_hf_offline_for_cli()
    banner()
    launcher_log("start command invoked")

    procs: list[tuple[str, subprocess.Popen]] = []
    LOGS.mkdir(exist_ok=True)

    if start_api:
        prepare_api_port(api_port)

    if start_ui:
        ensure_ui_node_modules(install_ui_deps)
        if start_product_ui:
            ensure_port_free(ui_port, LABEL_RAG_STUDIO)
        if start_bench_ui:
            ensure_port_free(bench_ui_port, "optimization bench")

    try:
        procs, api_proc = launch_api_and_mcp(
            start_api=start_api,
            start_mcp=start_mcp,
            api_port=api_port,
        )

        if start_api and api_proc is not None:
            wait_api_models_loaded(api_port, api_proc)
            assert_mcp_alive_after_api(procs)

        procs = launch_ui_processes(
            procs,
            start_product_ui=start_product_ui,
            start_bench_ui=start_bench_ui,
            ui_port=ui_port,
            bench_ui_port=bench_ui_port,
            api_port=api_port,
        )

        if not procs:
            console.print("[red]Nothing to start.[/red]")
            raise typer.Exit(1)

        assert_processes_alive(procs, start_api=start_api)

        print_running_services_summary(
            start_product_ui=start_product_ui,
            start_bench_ui=start_bench_ui,
            start_api=start_api,
            start_mcp=start_mcp,
            ui_port=ui_port,
            bench_ui_port=bench_ui_port,
            api_port=api_port,
        )
        maybe_open_product_browser(
            start_product_ui=start_product_ui,
            open_browser=open_browser,
            ui_port=ui_port,
        )
        console.print()

        try:
            procs = monitor_running_processes(procs, start_api=start_api, api_port=api_port)
        except KeyboardInterrupt:
            console.print()

    finally:
        stop_all_processes(procs)


@app.command()
def dev(
    api_port: int = typer.Option(DEFAULT_API_PORT, "--api-port"),
    mcp_port: int = typer.Option(DEFAULT_MCP_PORT, "--mcp-port"),
    ui_port: int = typer.Option(DEFAULT_UI_PORT, "--ui-port"),
    bench_ui_port: int = typer.Option(DEFAULT_BENCH_UI_PORT, "--bench-ui-port"),
    no_ui: bool = typer.Option(False, "--no-ui", help="API + MCP only."),
    no_mcp: bool = typer.Option(False, "--no-mcp", help="Skip MCP gateway."),
    no_bench_ui: bool = typer.Option(False, "--no-bench-ui"),
    no_product_ui: bool = typer.Option(False, "--no-product-ui"),
    bench_ui_only: bool = typer.Option(False, "--bench-ui-only"),
    install_ui_deps: bool = typer.Option(False, "--install-ui-deps"),
    open_browser: bool = typer.Option(False, "--open"),
) -> None:
    """Dev stack: API reload, Vite HMR, streamable HTTP MCP (http://127.0.0.1:8081/mcp)."""
    run_dev(
        api_port=api_port,
        mcp_port=mcp_port,
        ui_port=ui_port,
        bench_ui_port=bench_ui_port,
        no_ui=no_ui,
        no_mcp=no_mcp,
        no_bench_ui=no_bench_ui,
        no_product_ui=no_product_ui,
        bench_ui_only=bench_ui_only,
        install_ui_deps=install_ui_deps,
        open_browser=open_browser,
    )


@app.command()
def status(
    api_port: int = typer.Option(DEFAULT_API_PORT, "--api-port", help="API port to probe."),
    ui_port: int = typer.Option(DEFAULT_UI_PORT, "--ui-port", help="RAG Studio UI port to probe."),
    bench_ui_port: int = typer.Option(
        DEFAULT_BENCH_UI_PORT, "--bench-ui-port", help="Bench UI port to probe."
    ),
) -> None:
    """Show the live health status of all services."""
    banner()
    console.rule("[bold]Status[/bold]")

    api_base = f"http://127.0.0.1:{api_port}"
    ui_base = f"http://127.0.0.1:{ui_port}"
    bench_base = f"http://127.0.0.1:{bench_ui_port}"

    api_data = status_get_json(f"{api_base}/api/health")
    ui_ok = status_http_ok(ui_base)
    bench_ok = status_http_ok(f"{bench_base}/bench.html")

    table = Table(show_header=True, header_style="bold", box=None, padding=(0, 2))
    table.add_column("Service", style="bold")
    table.add_column("URL")
    table.add_column("Status", min_width=14)
    table.add_column("Detail")

    table.add_row(*status_api_row(api_base, api_port, api_data))
    table.add_row(*status_ui_row(ui_base, ui_ok))
    table.add_row(*status_bench_row(bench_base, bench_ok))

    kb_row = status_kb_row(api_base, api_data)
    if kb_row is not None:
        table.add_row(*kb_row)

    console.print()
    console.print(table)
    console.print()


@app.command()
def bridge() -> None:
    """Start the MCP HTTP gateway only (streamable HTTP on port 8081)."""
    import os

    from app_launcher.runtime import DEFAULT_MCP_PORT, ensure_port_free, launch_mcp_gateway_proc

    banner()
    mcp_port = int(os.environ.get("MCP_PORT", str(DEFAULT_MCP_PORT)))
    ensure_port_free(mcp_port, "MCP gateway")
    console.print(f"[blue]>[/blue] MCP gateway → http://127.0.0.1:{mcp_port}/mcp")
    proc = launch_mcp_gateway_proc(mcp_port)
    try:
        proc.wait()
    except KeyboardInterrupt:
        proc.terminate()


# ── Entry-point ───────────────────────────────────────────────────────────────

@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    with_mcp: bool = typer.Option(
        False,
        "--with-mcp/--no-mcp",
        help="Also start MCP HTTP gateway (prefer app.py dev).",
    ),
    open_browser: bool = typer.Option(
        False,
        "--open",
        help="Open RAG Studio in browser when ready.",
    ),
    api_port: int = typer.Option(DEFAULT_API_PORT, "--api-port"),
    ui_port: int = typer.Option(DEFAULT_UI_PORT, "--ui-port"),
    bench_ui_port: int = typer.Option(DEFAULT_BENCH_UI_PORT, "--bench-ui-port"),
    install_ui_deps: bool = typer.Option(False, "--install-ui-deps"),
    no_bench_ui: bool = typer.Option(False, "--no-bench-ui"),
    no_product_ui: bool = typer.Option(False, "--no-product-ui"),
    bench_ui_only: bool = typer.Option(False, "--bench-ui-only"),
) -> None:
    """Default: start API + RAG Studio + bench UI + MCP (full dev stack)."""
    if ctx.invoked_subcommand is not None:
        return
    start(
        api=False,
        ui=False,
        with_mcp=with_mcp,
        open_browser=open_browser,
        api_port=api_port,
        ui_port=ui_port,
        bench_ui_port=bench_ui_port,
        install_ui_deps=install_ui_deps,
        no_bench_ui=no_bench_ui,
        no_product_ui=no_product_ui,
        bench_ui_only=bench_ui_only,
    )


if __name__ == "__main__":
    app()
