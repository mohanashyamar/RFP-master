"""`app.py dev` — API reload, Vite HMR, MCP streamable HTTP gateway."""

from __future__ import annotations

import subprocess

from app_launcher.runtime import (
    DEFAULT_API_PORT,
    DEFAULT_BENCH_UI_PORT,
    DEFAULT_UI_PORT,
    LABEL_BENCH_UI,
    LABEL_RAG_STUDIO,
    LOGS,
    assert_processes_alive,
    banner,
    configure_hf_offline_for_cli,
    console,
    ensure_port_free,
    ensure_ui_node_modules,
    launch_api_reload_proc,
    launcher_log,
    maybe_open_product_browser,
    monitor_running_processes,
    prepare_api_port,
    start_stream_thread,
    stop_all_processes,
    wait_api_models_loaded,
    wait_http_ok,
)

DEFAULT_MCP_PORT = 8081


def _launch_api_reload(api_port: int) -> subprocess.Popen:
    proc = launch_api_reload_proc(api_port)
    start_stream_thread(proc, "API", "blue")
    return proc


def _launch_mcp_gateway(mcp_port: int) -> subprocess.Popen:
    from app_launcher.runtime import launch_mcp_gateway_proc

    proc = launch_mcp_gateway_proc(mcp_port)
    start_stream_thread(proc, "MCP", "magenta")
    return proc


def _launch_vite_dev(
    *,
    npm_script: str,
    port: int,
    api_port: int,
    stream_label: str,
    stream_style: str,
    extra_env: dict[str, str] | None = None,
) -> subprocess.Popen:
    from app_launcher.runtime import UI_DIR, _launch_vite_ui

    return _launch_vite_ui(
        npm_script=npm_script,
        port=port,
        api_port=api_port,
        stream_label=stream_label,
        stream_style=stream_style,
        extra_env=extra_env,
    )


def _start_dev_processes(
    *,
    api_port: int,
    mcp_port: int,
    start_mcp: bool,
) -> list[tuple[str, subprocess.Popen]]:
    procs: list[tuple[str, subprocess.Popen]] = []
    console.print(f"[blue]>[/blue] API (reload) → http://127.0.0.1:{api_port}")
    procs.append(("API", _launch_api_reload(api_port)))
    if start_mcp:
        mcp_url = f"http://127.0.0.1:{mcp_port}/mcp"
        console.print(f"[blue]>[/blue] MCP gateway → {mcp_url}")
        console.print("[dim]  Point Cursor mcpServers url at this endpoint (streamable HTTP).[/dim]")
        procs.append(("MCP", _launch_mcp_gateway(mcp_port)))
    return procs


def _start_ui_processes(
    procs: list[tuple[str, subprocess.Popen]],
    *,
    ui_port: int,
    bench_ui_port: int,
    api_port: int,
    start_product_ui: bool,
    start_bench_ui: bool,
) -> list[tuple[str, subprocess.Popen]]:
    if start_product_ui:
        console.print(f"[blue]>[/blue] RAG Studio UI → http://127.0.0.1:{ui_port}")
        procs.append(
            (
                LABEL_RAG_STUDIO,
                _launch_vite_dev(
                    npm_script="dev",
                    port=ui_port,
                    api_port=api_port,
                    stream_label="UI",
                    stream_style="green",
                ),
            )
        )
    if start_bench_ui:
        console.print(f"[blue]>[/blue] Bench UI → http://127.0.0.1:{bench_ui_port}/bench.html")
        procs.append(
            (
                LABEL_BENCH_UI,
                _launch_vite_dev(
                    npm_script="dev:bench",
                    port=bench_ui_port,
                    api_port=api_port,
                    stream_label="Bench",
                    stream_style="cyan",
                    extra_env={"VITE_PRODUCT_UI_PORT": str(ui_port)},
                ),
            )
        )
    return procs


def run_dev(
    *,
    api_port: int = DEFAULT_API_PORT,
    mcp_port: int = DEFAULT_MCP_PORT,
    ui_port: int = DEFAULT_UI_PORT,
    bench_ui_port: int = DEFAULT_BENCH_UI_PORT,
    no_ui: bool = False,
    no_mcp: bool = False,
    no_bench_ui: bool = False,
    no_product_ui: bool = False,
    bench_ui_only: bool = False,
    install_ui_deps: bool = False,
    open_browser: bool = False,
) -> None:
    configure_hf_offline_for_cli()
    banner()
    console.rule("[bold]Dev mode[/bold]")
    launcher_log("dev command invoked")
    start_product_ui = not no_ui and not no_product_ui and not bench_ui_only
    start_bench_ui = not no_ui and not no_bench_ui
    start_mcp = not no_mcp
    LOGS.mkdir(exist_ok=True)
    prepare_api_port(api_port)
    if start_mcp:
        ensure_port_free(mcp_port, "MCP gateway")
    if not no_ui:
        ensure_ui_node_modules(install_ui_deps)
        if start_product_ui:
            ensure_port_free(ui_port, LABEL_RAG_STUDIO)
        if start_bench_ui:
            ensure_port_free(bench_ui_port, "optimization bench")
    try:
        procs = _start_dev_processes(
            api_port=api_port,
            mcp_port=mcp_port,
            start_mcp=start_mcp,
        )
        api_proc = procs[0][1]
        wait_api_models_loaded(api_port, api_proc)
        if start_mcp:
            health_url = f"http://127.0.0.1:{mcp_port}/health"
            if not wait_http_ok(health_url, timeout_s=180.0):
                console.print(f"[yellow]![/yellow] MCP health not ready yet: {health_url}")
        procs = _start_ui_processes(
            procs,
            ui_port=ui_port,
            bench_ui_port=bench_ui_port,
            api_port=api_port,
            start_product_ui=start_product_ui,
            start_bench_ui=start_bench_ui,
        )
        assert_processes_alive(procs, start_api=True)
        mcp_note = f"http://127.0.0.1:{mcp_port}/mcp" if start_mcp else ""
        _print_dev_summary(
            api_port=api_port,
            ui_port=ui_port,
            bench_ui_port=bench_ui_port,
            mcp_url=mcp_note,
            start_product_ui=start_product_ui,
            start_bench_ui=start_bench_ui,
        )
        maybe_open_product_browser(
            start_product_ui=start_product_ui,
            open_browser=open_browser,
            ui_port=ui_port,
        )
        try:
            monitor_running_processes(
                procs,
                start_api=True,
                api_port=api_port,
                api_uvicorn_reload=True,
            )
        except KeyboardInterrupt:
            console.print()
    finally:
        stop_all_processes(procs)


def _print_dev_summary(
    *,
    api_port: int,
    ui_port: int,
    bench_ui_port: int,
    mcp_url: str,
    start_product_ui: bool,
    start_bench_ui: bool,
) -> None:
    from rich.panel import Panel
    from rich.table import Table

    console.print()
    summary = Table.grid(padding=(0, 2))
    summary.add_column(style="bold")
    summary.add_column()
    if start_product_ui:
        summary.add_row(LABEL_RAG_STUDIO, f"http://127.0.0.1:{ui_port}")
    if start_bench_ui:
        summary.add_row("Bench UI", f"http://127.0.0.1:{bench_ui_port}/bench.html")
    summary.add_row("API", f"http://127.0.0.1:{api_port}  (reload on save)")
    if mcp_url:
        summary.add_row("MCP", mcp_url)
    console.print(Panel(summary, title="Dev services", border_style="green"))
    console.print("[dim]Press Ctrl+C to stop.[/dim]")
