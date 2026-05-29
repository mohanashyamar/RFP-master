"""Process and port helpers for app.py CLI."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from app_launcher.subprocess_spawn import dev_popen, vite_script_argv

console = Console()

ROOT = Path(__file__).resolve().parent.parent
UI_DIR = ROOT / 'ui'
LOGS = ROOT / 'logs'

DEFAULT_API_PORT = 8000
DEFAULT_UI_PORT = 3000
DEFAULT_BENCH_UI_PORT = 3001
DEFAULT_MCP_PORT = 8081
_HEALTH_TIMEOUT_S = 120.0
RESTART_CODE = 3
RESTART_ALL_CODE = 4

LABEL_RAG_STUDIO = 'RAG Studio'
LABEL_BENCH_UI = 'Bench UI'
STATUS_RUNNING = '[green]running[/green]'
STATUS_OFFLINE = '[red]offline[/red]'

def _launcher_log(message: str, level: str = "info") -> None:
    """Write launcher phase lines to logs/app.log."""
    try:
        sys.path.insert(0, str(ROOT / "src"))
        from local_rag.logger import launcher_log, log_context
        with log_context(phase="launcher", component="app.py"):
            getattr(launcher_log, level)(message)
    except Exception:
        pass


def _start_stream_thread(proc: subprocess.Popen, label: str, style: str) -> None:
    threading.Thread(target=_stream, args=(proc, label, style), daemon=True).start()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _python() -> str:
    """Resolve the virtual-environment Python (falls back to sys.executable)."""
    from app_launcher.python_bootstrap import resolve_project_python

    project_python = resolve_project_python()
    if project_python is not None:
        return str(project_python)
    return sys.executable


def _npm() -> list[str]:
    """Return npm command list, handling Windows .cmd extension."""
    cmd = "npm.cmd" if sys.platform == "win32" else "npm"
    return [cmd]


def _tcp_port_free(port: int) -> bool:
    """True if nothing is listening on port (connect-probe, works on Windows)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        try:
            s.connect(("127.0.0.1", port))
            return False  # connected → something is listening
        except OSError:
            return True   # refused → port is free


def _kill_port_with_psutil(port: int) -> bool:
    try:
        import psutil
    except ImportError:
        return False
    for conn in psutil.net_connections(kind="tcp"):
        if conn.laddr.port != port or not conn.pid:
            continue
        try:
            psutil.Process(conn.pid).kill()
            time.sleep(0.6)
            return _tcp_port_free(port)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False


def _kill_port_on_windows(port: int) -> bool:
    if sys.platform != "win32":
        return False
    try:
        result = subprocess.run(
            ["netstat", "-ano"],
            capture_output=True,
            text=True,
        )
        for line in result.stdout.splitlines():
            if f":{port} " in line and "LISTENING" in line:
                pid = line.split()[-1]
                subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)
                time.sleep(0.6)
                return _tcp_port_free(port)
    except Exception:
        return False
    return False


def _kill_port(port: int) -> bool:
    """Kill the process occupying *port*. Returns True if the port was freed."""
    if _kill_port_with_psutil(port):
        return True
    return _kill_port_on_windows(port)


_DEPS_PROBE_SCRIPT = (
    "import uvicorn; "
    "from chromadb import Documents, EmbeddingFunction, Embeddings"
)


def _prepare_python_deps() -> None:
    """Verify API/MCP dependencies import in the project interpreter."""
    py = _python()
    probe = subprocess.run(
        [_python(), "-c", _DEPS_PROBE_SCRIPT],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    if probe.returncode == 0:
        return
    detail = (probe.stderr or probe.stdout or "import failed").strip()
    last_line = detail.splitlines()[-1] if detail else "unknown error"
    console.print(
        "[red]Project Python cannot load API dependencies.[/red]\n"
        f"  Interpreter: [bold]{py}[/bold]\n"
        f"  Error: {last_line}\n"
        "  Fix: [bold]python app.py setup[/bold] "
        "or reinstall ChromaDB in that venv:\n"
        f"  [dim]{py} -m pip install \"chromadb>=1.5.8\"[/dim]"
    )
    raise typer.Exit(1)


def _uvicorn_import_ok() -> bool:
    probe = subprocess.run(
        [_python(), "-c", "import uvicorn"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    return probe.returncode == 0


def _ensure_ui_node_modules(install_ui_deps: bool) -> None:
    if (UI_DIR / "node_modules").is_dir():
        return
    hint = "Run [bold]python app.py setup[/bold] or [bold]npm install[/bold] in [bold]ui/[/bold]"
    if install_ui_deps:
        console.print("[yellow]>[/yellow] [bold]Installing UI dependencies[/bold] (npm install)…")
        result = subprocess.run(_npm() + ["install"], cwd=str(UI_DIR))
        if result.returncode != 0:
            console.print("[red]npm install failed.[/red] Install Node.js from https://nodejs.org")
            raise typer.Exit(1)
        console.print("[green]OK[/green] UI dependencies installed.")
        return
    console.print("[red]UI dependencies missing[/red] (no ui/node_modules). " + hint + ".")
    console.print("[dim]Tip: add flag [bold]--install-ui-deps[/bold] to install automatically.[/dim]")
    raise typer.Exit(1)


def _wait_api_models_loaded(
    api_port: int,
    api_proc: subprocess.Popen | None = None,
    timeout_s: float = _HEALTH_TIMEOUT_S,
) -> None:
    """
    Block until the API process has finished lifespan startup (embedding + reranker loaded).

    Uvicorn does not serve HTTP until FastAPI lifespan completes, so connection refused / errors are expected until then.
    """
    url = f"http://127.0.0.1:{api_port}/api/health"
    deadline = time.monotonic() + timeout_s
    _launcher_log(f"Waiting for API health on port {api_port} (timeout {timeout_s:.0f}s)")
    console.print(
        "[yellow]>[/yellow] Waiting for embedding + reranker — API logs stream below "
        f"(timeout {timeout_s:.0f}s, see logs/app.log)…"
    )
    last_err: str | None = None
    while time.monotonic() < deadline:
        if api_proc is not None:
            exit_code = api_proc.poll()
            if exit_code is not None:
                console.print(f"[red]API process exited during model load (code {exit_code}).[/red]")
                _drain_subprocess_log(api_proc, "API", "red")
                console.print(f"[dim]Full detail: {LOGS / 'app.log'}[/dim]")
                _launcher_log(f"API exited during health wait code={exit_code}", level="error")
                raise typer.Exit(1)
        try:
            with urllib.request.urlopen(url, timeout=3.0) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if payload.get("db_ready") is True:
                console.print("[green]OK[/green] Models loaded — API is accepting requests.")
                _launcher_log("API health check passed (db_ready=true)")
                return
            last_err = f"health db_ready={payload.get('db_ready')!r}"
        except (OSError, json.JSONDecodeError) as err:
            last_err = str(err)
        time.sleep(0.45)
    console.print(
        f"[red]Timed out waiting for API after model load ({timeout_s:.0f}s).[/red] Last: {last_err}"
    )
    console.print(f"[dim]Check {LOGS / 'app.log'} and [API] lines above.[/dim]")
    _launcher_log(f"API health wait timed out: {last_err}", level="error")
    raise typer.Exit(1)


def _dev_child_env() -> dict[str, str]:
    """Environment for local API/MCP children started via ``app.py``."""
    env = os.environ.copy()
    env.setdefault("LOCAL_RAG_DEV_MODE", "1")
    return env


def _api_reload_argv(api_port: int) -> list[str]:
    """Uvicorn argv for dev reload — watch app code only, not tests or UI."""
    reload_dirs = (
        ROOT / "api",
        ROOT / "src" / "local_rag",
    )
    argv = [
        _python(),
        "-m",
        "uvicorn",
        "api.main:app",
        "--host",
        "0.0.0.0",
        "--port",
        str(api_port),
        "--reload",
    ]
    for directory in reload_dirs:
        argv.extend(["--reload-dir", str(directory)])
    return argv


def _launch_api_proc(api_port: int) -> subprocess.Popen:
    """Start the uvicorn API subprocess and return the Popen handle."""
    return dev_popen(
        [_python(), "-m", "uvicorn", "api.main:app",
         "--host", "0.0.0.0", "--port", str(api_port)],
        cwd=ROOT,
        env=_dev_child_env(),
    )


def _launch_api_reload_proc(api_port: int) -> subprocess.Popen:
    """Start uvicorn with scoped ``--reload`` for ``app.py dev``."""
    return dev_popen(_api_reload_argv(api_port), cwd=ROOT, env=_dev_child_env())


def _launch_mcp_gateway_proc(mcp_port: int = DEFAULT_MCP_PORT) -> subprocess.Popen:
    """Start streamable HTTP MCP gateway (multi-tenant, org_id per tool call)."""
    env = _dev_child_env()
    env["MCP_TRANSPORT"] = "streamable-http"
    env["MCP_HOST"] = "0.0.0.0"
    env["MCP_PORT"] = str(mcp_port)
    return dev_popen([_python(), "-m", "services.mcp_gateway"], cwd=ROOT, env=env)


def _ensure_port_free(port: int, label: str) -> None:
    """Kill any process on *port* or exit with instructions."""
    if _tcp_port_free(port):
        return
    console.print(f"[yellow]>[/yellow] Port {port} ({label}) is in use — killing occupying process…")
    if _kill_port(port):
        console.print(f"[green]OK[/green] Port {port} freed.")
        return
    console.print(
        f"[red]Could not free port {port} ({label}).[/red] "
        f"Stop the process manually or choose another port."
    )
    raise typer.Exit(1)


def _launch_vite_ui(
    *,
    npm_script: str,
    port: int,
    api_port: int,
    stream_label: str,
    stream_style: str,
    extra_env: dict[str, str] | None = None,
) -> subprocess.Popen:
    """Start a Vite dev server (product or bench entry)."""
    ui_env = os.environ.copy()
    ui_env["SMARTD_API_PORT"] = str(api_port)
    if npm_script == "dev:bench":
        ui_env["VITE_BUILD_TARGET"] = "bench"
    if extra_env:
        ui_env.update(extra_env)
    proc = dev_popen(vite_script_argv(port=port), cwd=UI_DIR, env=ui_env)
    _start_stream_thread(proc, stream_label, stream_style)
    return proc


def _drain_subprocess_log(proc: subprocess.Popen, label: str, style: str, max_lines: int = 48) -> None:
    """After early exit, print tail of captured stdout (call before any thread reads stdout)."""
    if proc.stdout is None:
        return
    try:
        out, _ = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        return
    if not out:
        return
    lines = [ln.rstrip() for ln in out.splitlines() if ln.strip()]
    tail = lines[-max_lines:]
    if not tail:
        return
    console.print(f"[{style}]--- Last lines from {label} ---[/{style}]")
    for line in tail:
        console.print(f"[dim][{label}][/dim] {line}")


def _stream(proc: subprocess.Popen, label: str, style: str) -> None:
    """Thread target: read subprocess stdout line by line and print labeled."""
    try:
        for raw in proc.stdout:                          # type: ignore[union-attr]
            line = raw.rstrip()
            if line:
                console.print(f"[{style}][{label}][/{style}] {line}")
    except Exception:
        pass


def _configure_hf_offline_for_cli() -> None:
    """Ensure HF offline env is set before any child API/MCP/ingest process."""
    sys.path.insert(0, str(ROOT / "src"))
    sys.path.insert(0, str(ROOT))
    from local_rag.inference.hf_offline import configure_hf_offline

    configure_hf_offline()


def _banner() -> None:
    from app_launcher.python_bootstrap import describe_project_python

    subtitle = (
        "[dim]Proposal automation - knowledge retrieval and answer generation[/dim]"
    )
    python_line = describe_project_python()
    if python_line:
        subtitle += f"\n[dim]Using Python:[/dim] {python_line}"
    console.print(
        Panel(
            "[bold]RFP Knowledge Base[/bold]\n" + subtitle,
            border_style="blue",
            padding=(0, 2),
        )
    )

# --- service orchestration ---

def _prepare_api_port(api_port: int) -> None:
    _prepare_python_deps()
    if _tcp_port_free(api_port):
        return
    console.print(f"[yellow]>[/yellow] Port {api_port} is in use — killing occupying process…")
    if _kill_port(api_port):
        console.print(f"[green]OK[/green] Port {api_port} freed.")
        return
    console.print(
        f"[red]Could not free port {api_port}.[/red] "
        f"Stop the process manually or use [bold]--api-port {api_port + 1}[/bold]"
    )
    raise typer.Exit(1)


def _launch_api_and_mcp(
    *,
    start_api: bool,
    start_mcp: bool,
    api_port: int,
) -> tuple[list[tuple[str, subprocess.Popen]], subprocess.Popen | None]:
    procs: list[tuple[str, subprocess.Popen]] = []
    api_proc: subprocess.Popen | None = None
    if start_api:
        api_url = f"http://127.0.0.1:{api_port}"
        console.print(f"[blue]>[/blue] Launching API process → [bold]{api_url}[/bold]")
        console.print(
            "[dim]  Models load inside this process first; the port opens only after that finishes.[/dim]"
        )
        _launcher_log(f"Launching API on port {api_port}")
        api_proc = _launch_api_proc(api_port)
        procs.append(("API", api_proc))
        _start_stream_thread(api_proc, "API", "blue")
    if start_mcp:
        mcp_port = int(os.environ.get("MCP_PORT", str(DEFAULT_MCP_PORT)))
        mcp_url = f"http://127.0.0.1:{mcp_port}/mcp"
        console.print(f"[blue]>[/blue] Launching MCP gateway → {mcp_url}")
        mcp_proc = _launch_mcp_gateway_proc(mcp_port)
        procs.append(("MCP", mcp_proc))
        _start_stream_thread(mcp_proc, "MCP", "magenta")
    return procs, api_proc


def _assert_mcp_alive_after_api(procs: list[tuple[str, subprocess.Popen]]) -> None:
    for name, proc in procs:
        if name != "MCP" or proc.poll() is None:
            continue
        console.print(
            f"[red]MCP exited during API startup (code {proc.returncode}).[/red] "
            "Check MCP logs — model preload may have failed."
        )
        _drain_subprocess_log(proc, name, "red")
        raise typer.Exit(1)


def _launch_ui_processes(
    procs: list[tuple[str, subprocess.Popen]],
    *,
    start_product_ui: bool,
    start_bench_ui: bool,
    ui_port: int,
    bench_ui_port: int,
    api_port: int,
) -> list[tuple[str, subprocess.Popen]]:
    if start_product_ui:
        product_url = f"http://127.0.0.1:{ui_port}"
        console.print(f"[blue]>[/blue] Starting RAG Studio UI on [bold]{product_url}[/bold]")
        product_proc = _launch_vite_ui(
            npm_script="dev",
            port=ui_port,
            api_port=api_port,
            stream_label="UI",
            stream_style="green",
        )
        procs.append((LABEL_RAG_STUDIO, product_proc))
        _launcher_log(f"RAG Studio UI started on port {ui_port}")
    if start_bench_ui:
        bench_url = f"http://127.0.0.1:{bench_ui_port}/bench.html"
        console.print(f"[blue]>[/blue] Starting optimization bench UI on [bold]{bench_url}[/bold]")
        bench_proc = _launch_vite_ui(
            npm_script="dev:bench",
            port=bench_ui_port,
            api_port=api_port,
            stream_label="Bench",
            stream_style="cyan",
            extra_env={"VITE_PRODUCT_UI_PORT": str(ui_port)},
        )
        procs.append((LABEL_BENCH_UI, bench_proc))
        _launcher_log(f"Bench UI started on port {bench_ui_port}")
    return procs


def _assert_processes_alive(procs: list[tuple[str, subprocess.Popen]], *, start_api: bool) -> None:
    if not start_api:
        time.sleep(1.2)
    for name, proc in procs:
        if proc.poll() is None:
            continue
        console.print(f"[red]{name} exited immediately (exit code {proc.returncode}).[/red]")
        _drain_subprocess_log(proc, name, "red")
        raise typer.Exit(1)


def _print_running_services_summary(
    *,
    start_product_ui: bool,
    start_bench_ui: bool,
    start_api: bool,
    start_mcp: bool,
    ui_port: int,
    bench_ui_port: int,
    api_port: int,
) -> None:
    product_url = f"http://127.0.0.1:{ui_port}"
    bench_url = f"http://127.0.0.1:{bench_ui_port}/bench.html"
    api_url = f"http://127.0.0.1:{api_port}"
    console.print()
    summary = Table.grid(padding=(0, 2))
    summary.add_column(style="bold")
    summary.add_column()
    if start_product_ui:
        summary.add_row(f"{LABEL_RAG_STUDIO} (product)", product_url)
    if start_bench_ui:
        summary.add_row("Optimization bench (test)", bench_url)
    if start_api:
        summary.add_row("API", f"{api_url}  (docs: {api_url}/docs)")
    if start_mcp:
        mcp_port = int(os.environ.get("MCP_PORT", str(DEFAULT_MCP_PORT)))
        summary.add_row("MCP", f"http://127.0.0.1:{mcp_port}/mcp  (streamable HTTP)")
    console.print(Panel(summary, title="Services running", border_style="green"))
    console.print("[dim]Press Ctrl+C to stop all services.[/dim]")


def _maybe_open_product_browser(*, start_product_ui: bool, open_browser: bool, ui_port: int) -> None:
    if not start_product_ui or not open_browser:
        return
    product_url = f"http://127.0.0.1:{ui_port}"
    if _wait_http_ok(product_url, timeout_s=45.0):
        _open_browser(product_url)
    else:
        console.print(f"[yellow]![/yellow] RAG Studio not reachable yet — open manually: {product_url}")


def _stop_all_processes(procs: list[tuple[str, subprocess.Popen]]) -> None:
    if not procs:
        return
    console.print("[yellow]>[/yellow] Stopping services…")
    for name, proc in procs:
        _terminate_process(proc)
        console.print(f"  [dim]Stopped {name}[/dim]")



def _wait_http_ok(url: str, timeout_s: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status < 500:
                    return True
        except OSError:
            pass
        time.sleep(0.35)
    return False


def _open_browser(url: str) -> None:
    try:
        import webbrowser
        webbrowser.open(url)
        console.print(f"[green]OK[/green] Opened [bold]{url}[/bold] in your browser.")
    except Exception as exc:
        console.print(f"[yellow]![/yellow] Could not open browser: {exc}")


def _terminate_process(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32" and proc.pid:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=10,
                check=False,
            )
            proc.wait(timeout=5)
            return
        except Exception:
            pass
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _free_api_port_after_exit(api_port: int) -> None:
    for _ in range(20):
        if _tcp_port_free(api_port):
            return
        time.sleep(0.25)
    _kill_port(api_port)


def _restart_api_process(
    api_port: int,
    procs: list[tuple[str, subprocess.Popen]],
    *,
    use_uvicorn_reload: bool = False,
) -> list[tuple[str, subprocess.Popen]]:
    console.print("[yellow]>[/yellow] API restarting with updated config…")
    _free_api_port_after_exit(api_port)
    launch = _launch_api_reload_proc if use_uvicorn_reload else _launch_api_proc
    new_proc = launch(api_port)
    updated = [(n, p) for n, p in procs if n != "API"] + [("API", new_proc)]
    _start_stream_thread(new_proc, "API", "blue")
    console.print("[green]OK[/green] API process restarted — models loading…")
    return updated


def _restart_api_and_mcp_processes(
    api_port: int,
    procs: list[tuple[str, subprocess.Popen]],
) -> list[tuple[str, subprocess.Popen]]:
    console.print("[yellow]>[/yellow] API requested full restart (API + MCP)???")
    _free_api_port_after_exit(api_port)
    new_api = _launch_api_proc(api_port)
    updated = [(n, p) for n, p in procs if n != "API"] + [("API", new_api)]
    _start_stream_thread(new_api, "API", "blue")

    mcp_proc = next((p for n, p in procs if n == "MCP"), None)
    if mcp_proc is not None:
        _terminate_process(mcp_proc)
        new_mcp = _launch_mcp_gateway_proc()
        updated = [(n, p) for n, p in updated if n != "MCP"] + [("MCP", new_mcp)]
        _start_stream_thread(new_mcp, "MCP", "magenta")
        console.print("[green]OK[/green] API and MCP restarted.")
    else:
        console.print("[yellow]![/yellow] MCP is not managed by this app.py session.")
    return updated


def _handle_dead_process(
    name: str,
    old_proc: subprocess.Popen,
    procs: list[tuple[str, subprocess.Popen]],
    *,
    start_api: bool,
    api_port: int,
    api_uvicorn_reload: bool = False,
) -> tuple[list[tuple[str, subprocess.Popen]], bool]:
    if name == "API" and old_proc.returncode == RESTART_CODE and start_api:
        return (
            _restart_api_process(api_port, procs, use_uvicorn_reload=api_uvicorn_reload),
            False,
        )
    if name == "API" and old_proc.returncode == RESTART_ALL_CODE and start_api:
        return _restart_api_and_mcp_processes(api_port, procs), False
    if name == "API" and api_uvicorn_reload and start_api:
        console.print(
            "[dim]API reloader exited (code "
            f"{old_proc.returncode}) — restarting uvicorn --reload…[/dim]"
        )
        return _restart_api_process(api_port, procs, use_uvicorn_reload=True), False
    if name == "MCP":
        console.print(
            "[yellow]![/yellow] MCP gateway exited "
            f"(code {old_proc.returncode}). API and UIs keep running.\n"
            "[dim]  Restart with [bold]app.py dev[/bold] or fix logs/app.log. "
            "Use [bold]--no-mcp[/bold] to skip the gateway.[/dim]"
        )
        return [(n, p) for n, p in procs if n != "MCP"], False
    console.print(f"[red]{name} exited unexpectedly (code {old_proc.returncode}).[/red]")
    return procs, True


def _monitor_running_processes(
    procs: list[tuple[str, subprocess.Popen]],
    *,
    start_api: bool,
    api_port: int,
    api_uvicorn_reload: bool = False,
) -> list[tuple[str, subprocess.Popen]]:
    while True:
        time.sleep(0.5)
        dead = [(n, p) for n, p in procs if p.poll() is not None]
        if not dead:
            continue
        should_stop = False
        for name, old_proc in dead:
            procs, stop = _handle_dead_process(
                name,
                old_proc,
                procs,
                start_api=start_api,
                api_port=api_port,
                api_uvicorn_reload=api_uvicorn_reload,
            )
            if stop:
                should_stop = True
        if should_stop:
            break
    return procs



python_executable = _python
npm_cmd = _npm
tcp_port_free = _tcp_port_free
kill_port = _kill_port
uvicorn_import_ok = _uvicorn_import_ok
ensure_ui_node_modules = _ensure_ui_node_modules
wait_api_models_loaded = _wait_api_models_loaded
launch_api_proc = _launch_api_proc
launch_api_reload_proc = _launch_api_reload_proc
api_reload_argv = _api_reload_argv
launch_mcp_gateway_proc = _launch_mcp_gateway_proc
ensure_port_free = _ensure_port_free
launch_vite_ui = _launch_vite_ui
launcher_log = _launcher_log
start_stream_thread = _start_stream_thread
banner = _banner
configure_hf_offline_for_cli = _configure_hf_offline_for_cli
wait_http_ok = _wait_http_ok
open_browser = _open_browser
terminate_process = _terminate_process
free_api_port_after_exit = _free_api_port_after_exit
restart_api_process = _restart_api_process
restart_api_and_mcp_processes = _restart_api_and_mcp_processes
handle_dead_process = _handle_dead_process
monitor_running_processes = _monitor_running_processes
prepare_api_port = _prepare_api_port
prepare_python_deps = _prepare_python_deps
launch_api_and_mcp = _launch_api_and_mcp
assert_mcp_alive_after_api = _assert_mcp_alive_after_api
launch_ui_processes = _launch_ui_processes
assert_processes_alive = _assert_processes_alive
print_running_services_summary = _print_running_services_summary
maybe_open_product_browser = _maybe_open_product_browser
stop_all_processes = _stop_all_processes
