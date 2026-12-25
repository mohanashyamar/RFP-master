"""Unit tests for multi-hop trusted proxy IP resolution (exact, hostname, CIDR)."""

from __future__ import annotations

import socket
import sys
from pathlib import Path
from types import SimpleNamespace

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

from api.deps.client_ip import resolve_client_ip


def _make_request(peer_ip: str, xff: str | None = None) -> SimpleNamespace:
    headers = {}
    if xff is not None:
        headers["x-forwarded-for"] = xff
    return SimpleNamespace(client=SimpleNamespace(host=peer_ip), headers=headers)


def test_multi_hop_host_nginx_edge_ui_extracts_real_client_ip(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "127.0.0.1,::1,172.16.0.0/12")
    monkeypatch.setenv("TRUSTED_PROXY_HOSTS", "ui,ui-green,edge")

    def fake_getaddrinfo(host: str, _port):
        mapping = {"ui": "172.18.0.6", "edge": "172.18.0.5"}
        if host in mapping:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (mapping[host], 0))]
        raise socket.gaierror("not found")

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    # Chain: real client -> host-nginx -> docker bridge gateway (172.18.0.1) -> edge -> ui -> api
    req = _make_request("172.18.0.6", "203.0.113.50, 172.18.0.1, 172.18.0.5")
    assert resolve_client_ip(req) == "203.0.113.50"


def test_multi_hop_ignores_attacker_spoofed_leftmost_ip(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "127.0.0.1,::1,172.16.0.0/12")
    monkeypatch.delenv("TRUSTED_PROXY_HOSTS", raising=False)

    req = _make_request("172.18.0.6", "1.2.3.4, 198.51.100.77, 172.18.0.1, 172.18.0.5")
    assert resolve_client_ip(req) == "198.51.100.77"


def test_untrusted_direct_peer_ignores_forwarded_header(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "127.0.0.1,172.16.0.0/12")
    monkeypatch.delenv("TRUSTED_PROXY_HOSTS", raising=False)

    req = _make_request("203.0.113.99", "198.51.100.1")
    assert resolve_client_ip(req) == "203.0.113.99"


def test_invalid_cidr_entry_is_skipped_safely(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "not-a-cidr/99, 10.0.0.0/8")
    monkeypatch.delenv("TRUSTED_PROXY_HOSTS", raising=False)

    req = _make_request("10.0.0.5", "203.0.113.12, 10.0.0.2")
    assert resolve_client_ip(req) == "203.0.113.12"
