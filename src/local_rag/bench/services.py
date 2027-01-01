"""Start local Chroma HTTP and the model server when they are not already running."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

from local_rag.bench.dataset import repo_root
from local_rag.bench.fetch import EMBEDDING_MODEL, RERANKER_MODEL, models_root, require_local_models


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((host, port)) == 0


def _loopback_http_url(host: str, port: int, path: str) -> str:
    """Local Chroma and the model server speak HTTP on loopback only."""
    if host not in {"127.0.0.1", "localhost"}:
        raise RuntimeError(f"Benchmark services must use a loopback host, got {host!r}")
    # Loopback-only: local Chroma and the model server do not expose TLS.
    return f"http://{host}:{port}{path}"  # NOSONAR python:S5332


def _wait_http(url: str, *, timeout_s: float = 90.0) -> None:
    deadline = time.time() + timeout_s
    last = ""
    while time.time() < deadline:
        try:
            response = httpx.get(url, timeout=2.0)
            if response.status_code < 500:
                return
            last = f"HTTP {response.status_code}"
        except Exception as exc:
            last = str(exc)
        time.sleep(0.4)
    raise RuntimeError(f"Timed out waiting for {url}: {last}")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class ManagedServices:
    def __init__(self) -> None:
        self.procs: list[subprocess.Popen] = []
        self.chroma_host = os.getenv("CHROMA_HOST", "").strip()
        self.chroma_port = int(os.getenv("CHROMA_PORT", "8000") or "8000")
        self.embed_url = os.getenv("EMBEDDING_SERVER_URL", "").strip()
        self.rerank_url = os.getenv("RERANKER_SERVER_URL", "").strip()

    def start(self, work_dir: Path, *, need_reranker: bool) -> None:
        require_local_models(need_reranker=need_reranker)
        work_dir.mkdir(parents=True, exist_ok=True)
        if not self.chroma_host:
            self._start_chroma(work_dir / "chroma")
        else:
            _wait_http(_loopback_http_url(self.chroma_host, self.chroma_port, "/api/v2/heartbeat"), timeout_s=30)
        if not self.embed_url:
            self._start_model_server()
        else:
            _wait_http(self.embed_url.rstrip("/") + "/health", timeout_s=30)

    def stop(self) -> None:
        for proc in reversed(self.procs):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
        self.procs.clear()

    def _start_chroma(self, data_dir: Path) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        port = _free_port()
        chroma_bin = Path(sys.executable).with_name("chroma")
        cmd = [
            str(chroma_bin if chroma_bin.is_file() else "chroma"),
            "run",
            "--path",
            str(data_dir),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ]
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.procs.append(proc)
        self.chroma_host = "127.0.0.1"
        self.chroma_port = port
        os.environ["CHROMA_HOST"] = self.chroma_host
        os.environ["CHROMA_PORT"] = str(port)
        _wait_http(_loopback_http_url("127.0.0.1", port, "/api/v2/heartbeat"))

    def _start_model_server(self) -> None:
        port = _free_port()
        env = os.environ.copy()
        env["MODELS_ROOT"] = str(models_root())
        env["LOCAL_MODELS_DIR"] = str(models_root() / "local")
        env["EMBEDDING_MODEL"] = EMBEDDING_MODEL
        env["RERANKER_MODEL"] = RERANKER_MODEL
        env["MODEL_SERVER_PORT"] = str(port)
        env["MODEL_SERVER_BIND_HOST"] = "127.0.0.1"
        env["ALLOW_MODEL_AUTO_DOWNLOAD"] = "false"
        env["HF_HUB_OFFLINE"] = "1"
        env["TRANSFORMERS_OFFLINE"] = "1"
        env["HF_DATASETS_OFFLINE"] = "1"
        env["PYTHONPATH"] = str(repo_root() / "docker" / "model-server") + os.pathsep + env.get("PYTHONPATH", "")
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(repo_root() / "docker" / "model-server"),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.procs.append(proc)
        url = _loopback_http_url("127.0.0.1", port, "")
        self.embed_url = url
        self.rerank_url = url
        os.environ["EMBEDDING_SERVER_URL"] = url
        os.environ["RERANKER_SERVER_URL"] = url
        os.environ["MODEL_SERVER_EMBED_URL"] = url
        os.environ["MODEL_SERVER_RERANK_URL"] = url
        _wait_http(url + "/health", timeout_s=180)
