"""SSRF-hardened web and sitemap crawler with DNS-pinned connections, bounded streaming, robots.txt, and ETag dedup."""

from __future__ import annotations

import contextvars
import ipaddress
import re
import socket
import time
from defusedxml import DefusedXmlException
import defusedxml.ElementTree as ET
from collections import deque
from html.parser import HTMLParser
from typing import Any, Callable
from urllib.parse import urldefrag, urljoin, urlparse

import httpcore
import httpx

from local_rag.connectors.base import (
    BaseConnector,
    ConnectionTestResult,
    ConnectorConfig,
    ConnectorDocument,
    ConnectorError,
    SyncCursor,
)

_ALLOWED_SCHEMES = frozenset({"http", "https"})
_MAX_REDIRECTS = 5
MAX_RESPONSE_BYTES = 5 * 1024 * 1024  # 5 MiB hard cap per crawled response
_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
_METADATA_NET = ipaddress.ip_network("169.254.0.0/16")
_ZERO_NET = ipaddress.ip_network("0.0.0.0/8")

# Per-request validated host -> pinned IP mapping to prevent DNS rebinding TOCTOU.
_PINNED_HOST_IPS: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar(
    "web_crawler_pinned_host_ips",
    default=None,
)


class SSRFBlockedError(ConnectorError):
    """Raised when a target URL or redirect resolves to a disallowed scheme or IP."""


class _PinnedIPNetworkBackend(httpcore.SyncBackend):
    """Network backend that dials only pre-validated pinned IP addresses."""

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.NetworkStream:
        pinned_map = _PINNED_HOST_IPS.get()
        if pinned_map is None:
            raise SSRFBlockedError(f"Blocked unvalidated connection attempt to {host!r}")
        pinned_ip = pinned_map.get(host.strip().lower())
        if not pinned_ip:
            raise SSRFBlockedError(f"Blocked unpinned hostname connection attempt: {host!r}")
        _assert_public_ip(pinned_ip)
        return super().connect_tcp(
            pinned_ip,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )


def _create_pinned_http_client() -> httpx.Client:
    transport = httpx.HTTPTransport()
    transport._pool._network_backend = _PinnedIPNetworkBackend()
    return httpx.Client(
        transport=transport,
        timeout=httpx.Timeout(30.0, connect=10.0),
        follow_redirects=False,
    )


def _assert_public_ip(ip_str: str) -> None:
    ip = ipaddress.ip_address(ip_str)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        raise SSRFBlockedError(f"Blocked non-public IP address: {ip}")
    if isinstance(ip, ipaddress.IPv4Address):
        if ip in _CGNAT_NET or ip in _METADATA_NET or ip in _ZERO_NET:
            raise SSRFBlockedError(f"Blocked restricted IPv4 network: {ip}")


def _effective_port(parsed: Any) -> int:
    if parsed.port is not None:
        return int(parsed.port)
    return 443 if (parsed.scheme or "").lower() == "https" else 80


def url_matches_allowed_prefix(url: str, allowed_prefix: str) -> bool:
    """Strict URL prefix match requiring exact (scheme, hostname, port) and path boundary."""
    p_url = urlparse((url or "").strip())
    p_prefix = urlparse((allowed_prefix or "").strip())
    if p_url.scheme.lower() not in _ALLOWED_SCHEMES or p_prefix.scheme.lower() not in _ALLOWED_SCHEMES:
        return False
    if p_url.scheme.lower() != p_prefix.scheme.lower():
        return False
    url_host = (p_url.hostname or "").strip().lower()
    prefix_host = (p_prefix.hostname or "").strip().lower()
    if not url_host or url_host != prefix_host:
        return False
    if _effective_port(p_url) != _effective_port(p_prefix):
        return False

    prefix_path = p_prefix.path or "/"
    url_path = p_url.path or "/"
    if prefix_path == "/":
        return True
    norm_prefix = prefix_path.rstrip("/")
    return url_path == norm_prefix or url_path.startswith(norm_prefix + "/")


def resolve_and_validate_crawl_url(
    url: str,
    *,
    resolver: Callable[..., list[Any]] | None = None,
) -> tuple[str, str]:
    """Validate URL against SSRF and return (normalized_url, pinned_public_ip)."""
    raw = str(url or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        raise SSRFBlockedError(f"Disallowed URL scheme: {parsed.scheme!r}")
    if parsed.username or parsed.password:
        raise SSRFBlockedError("URLs with embedded credentials are not allowed.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise SSRFBlockedError("URL must include a hostname.")
    if host in ("localhost", "localhost.localdomain") or host.endswith(".localhost"):
        raise SSRFBlockedError(f"Blocked loopback hostname: {host!r}")

    # Direct IP literal check first
    try:
        _assert_public_ip(host)
        return raw, host
    except ValueError:
        pass

    resolve_fn = resolver or socket.getaddrinfo
    port = _effective_port(parsed)
    try:
        infos = resolve_fn(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise SSRFBlockedError(f"DNS resolution failed for {host!r}: {exc}") from exc

    if not infos:
        raise SSRFBlockedError(f"DNS returned no addresses for {host!r}")

    validated_ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        ip_str = str(sockaddr[0])
        _assert_public_ip(ip_str)
        validated_ips.append(ip_str)
    return raw, validated_ips[0]


def validate_crawl_url(
    url: str,
    *,
    resolver: Callable[..., list[Any]] | None = None,
) -> str:
    """Validate URL scheme, hostname, and resolved IP addresses against SSRF attacks."""
    validated_url, _pinned_ip = resolve_and_validate_crawl_url(url, resolver=resolver)
    return validated_url


class _HtmlToMarkdownParser(HTMLParser):
    """Clean HTML-to-Markdown extractor stripping scripts, styles, and nav chrome."""

    _SKIP_TAGS = frozenset({"script", "style", "nav", "noscript", "iframe", "svg", "footer", "header"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: str = ""
        self.links: list[str] = []
        self._parts: list[str] = []
        self._skip_depth: int = 0
        self._in_title: bool = False
        self._in_code: bool = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t == "title":
            self._in_title = True
        elif t in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = int(t[1])
            self._parts.append(f"\n\n{'#' * level} ")
        elif t in ("p", "div", "section", "article", "blockquote"):
            self._parts.append("\n\n")
        elif t == "li":
            self._parts.append("\n- ")
        elif t == "br":
            self._parts.append("\n")
        elif t in ("pre", "code"):
            self._in_code = True
            self._parts.append("\n```\n" if t == "pre" else "`")
        elif t == "a":
            for k, v in attrs:
                if k.lower() == "href" and v:
                    self.links.append(v.strip())

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth > 0:
            return
        if t == "title":
            self._in_title = False
        elif t in ("pre", "code"):
            self._parts.append("\n```\n" if t == "pre" else "`")
            self._in_code = False

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title += data
            return
        text = data if self._in_code else re.sub(r"\s+", " ", data)
        if text:
            self._parts.append(text)

    def markdown(self) -> str:
        raw = "".join(self._parts)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def _parse_robots_disallow(robots_text: str) -> list[str]:
    disallowed: list[str] = []
    active_agent = False
    for line in (robots_text or "").splitlines():
        clean = line.split("#", 1)[0].strip()
        if not clean or ":" not in clean:
            continue
        key, val = [part.strip() for part in clean.split(":", 1)]
        lk = key.lower()
        if lk == "user-agent":
            active_agent = val in ("*", "SmartD-Crawler", "smartd-crawler")
        elif lk == "disallow" and active_agent and val:
            disallowed.append(val)
    return disallowed


def _is_disallowed(url: str, disallowed_prefixes: list[str]) -> bool:
    path = urlparse(url).path or "/"
    return any(path.startswith(prefix) for prefix in disallowed_prefixes)


def _parse_sitemap_urls(xml_text: str) -> list[str]:
    urls: list[str] = []
    try:
        root = ET.fromstring(xml_text)
    except (ET.ParseError, DefusedXmlException):
        return urls
    for elem in root.iter():
        if elem.tag.endswith("loc") and elem.text and elem.text.strip():
            urls.append(elem.text.strip())
    return urls


class WebCrawlerConnector(BaseConnector):
    """SSRF-hardened web and sitemap crawler with DNS pinning, byte cap, robots.txt, and ETag dedup."""

    connector_type = "web_crawler"

    def __init__(
        self,
        connector_config: ConnectorConfig,
        *,
        http_client: httpx.Client | None = None,
        dns_resolver: Callable[..., list[Any]] | None = None,
        max_response_bytes: int | None = None,
    ) -> None:
        pinned_client = http_client if http_client is not None else _create_pinned_http_client()
        super().__init__(connector_config, http_client=pinned_client)
        self._owns_client = http_client is None
        self._dns_resolver = dns_resolver
        cfg_limit = self.cfg.get("max_response_bytes")
        raw_limit = max_response_bytes if max_response_bytes is not None else cfg_limit
        if raw_limit is not None:
            self._max_response_bytes = max(1024, min(int(raw_limit), MAX_RESPONSE_BYTES))
        else:
            self._max_response_bytes = MAX_RESPONSE_BYTES

    def _stream_get_bounded(
        self,
        url: str,
        *,
        headers: dict[str, str],
        pinned_ip: str,
    ) -> httpx.Response:
        """Execute a GET request with pinned DNS, retry on 429/5xx, and hard response byte cap."""
        host = (urlparse(url).hostname or "").strip().lower()
        last_exc: Exception | None = None

        for attempt in range(self._max_retries):
            token = _PINNED_HOST_IPS.set({host: pinned_ip})
            try:
                with self._client.stream("GET", url, headers=headers) as resp:
                    status = resp.status_code
                    if status == 429 or 500 <= status < 600:
                        if attempt + 1 < self._max_retries:
                            retry_after_raw = resp.headers.get("Retry-After", "").strip()
                            delay = self._base_backoff_s * (2**attempt)
                            if retry_after_raw.isdigit():
                                delay = min(float(retry_after_raw), 2.0)
                            time.sleep(delay)
                            continue

                    if status in (301, 302, 303, 307, 308):
                        return httpx.Response(
                            status_code=status,
                            headers=resp.headers,
                            content=b"",
                            request=resp.request,
                        )

                    content_length_raw = (resp.headers.get("Content-Length") or "").strip()
                    if content_length_raw.isdigit() and int(content_length_raw) > self._max_response_bytes:
                        raise ConnectorError(
                            f"Response from {url} exceeds maximum allowed size "
                            f"({content_length_raw} > {self._max_response_bytes} bytes)."
                        )

                    buf = bytearray()
                    for chunk in resp.iter_bytes():
                        if not chunk:
                            continue
                        if len(buf) + len(chunk) > self._max_response_bytes:
                            raise ConnectorError(
                                f"Response from {url} exceeded maximum allowed size "
                                f"({self._max_response_bytes} bytes)."
                            )
                        buf.extend(chunk)

                    return httpx.Response(
                        status_code=status,
                        headers=resp.headers,
                        content=bytes(buf),
                        request=resp.request,
                    )
            except (SSRFBlockedError, ConnectorError):
                raise
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt + 1 >= self._max_retries:
                    raise ConnectorError(f"HTTP transport error for {url}: {exc}") from exc
                time.sleep(self._base_backoff_s * (2**attempt))
            finally:
                _PINNED_HOST_IPS.reset(token)

        raise ConnectorError(f"Request failed after retries: {last_exc}")

    def _safe_get(
        self,
        url: str,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[httpx.Response, str]:
        """Validate URL and every redirect hop against SSRF with pinned-IP connections."""
        current, pinned_ip = resolve_and_validate_crawl_url(url, resolver=self._dns_resolver)
        headers = {"User-Agent": "SmartD-Crawler/1.0 (+https://rag-studio.local)"}
        if extra_headers:
            headers.update(extra_headers)

        for _ in range(_MAX_REDIRECTS + 1):
            resp = self._stream_get_bounded(current, headers=headers, pinned_ip=pinned_ip)
            if resp.status_code in (301, 302, 303, 307, 308):
                location = (resp.headers.get("Location") or "").strip()
                if not location:
                    return resp, current
                next_url = urldefrag(urljoin(current, location))[0]
                current, pinned_ip = resolve_and_validate_crawl_url(
                    next_url, resolver=self._dns_resolver
                )
                continue
            return resp, current

        raise ConnectorError(f"Too many redirects while fetching {url}")

    def test_connection(self) -> ConnectionTestResult:
        start_url = str(self.cfg.get("start_url") or self.cfg.get("url") or "").strip()
        if not start_url:
            return ConnectionTestResult(ok=False, message="Web Crawler requires a start_url.")
        try:
            resp, final_url = self._safe_get(start_url)
        except (SSRFBlockedError, ConnectorError) as exc:
            return ConnectionTestResult(ok=False, message=str(exc))

        if resp.status_code >= 400:
            return ConnectionTestResult(
                ok=False,
                message=f"Target URL returned HTTP {resp.status_code}.",
                details={"final_url": final_url, "status_code": resp.status_code},
            )
        return ConnectionTestResult(
            ok=True,
            message=f"Successfully reached {final_url} (HTTP {resp.status_code}).",
            details={"final_url": final_url, "status_code": resp.status_code},
        )

    def fetch_changes(
        self,
        cursor: SyncCursor | None = None,
        *,
        full_sync: bool = False,
    ) -> tuple[list[ConnectorDocument], SyncCursor]:
        start_url = str(self.cfg.get("start_url") or self.cfg.get("url") or "").strip()
        if not start_url:
            raise ConnectorError("Web Crawler requires a start_url.")
        start_url = validate_crawl_url(start_url, resolver=self._dns_resolver)

        parsed_start = urlparse(start_url)
        origin = f"{parsed_start.scheme}://{parsed_start.netloc}"
        allowed_prefix = str(self.cfg.get("allowed_prefix") or origin).rstrip("/")
        max_pages = max(1, min(int(self.cfg.get("max_pages") or 50), 500))
        max_depth = max(0, min(int(self.cfg.get("max_depth") or 2), 5))
        respect_robots = bool(self.cfg.get("respect_robots", True))

        prev_pages: dict[str, dict[str, str]] = {}
        if not full_sync and cursor is not None:
            raw_pages = cursor.extra.get("pages")
            if isinstance(raw_pages, dict):
                prev_pages = {str(k): dict(v) for k, v in raw_pages.items() if isinstance(v, dict)}

        disallowed: list[str] = []
        if respect_robots:
            try:
                robots_resp, _ = self._safe_get(f"{origin}/robots.txt")
                if robots_resp.status_code == 200:
                    disallowed = _parse_robots_disallow(robots_resp.text)
            except (SSRFBlockedError, ConnectorError):
                pass

        queue: deque[tuple[str, int]] = deque()
        queued: set[str] = set()

        def _enqueue(u: str, depth: int) -> None:
            clean = urldefrag(u)[0]
            if clean in queued:
                return
            if not url_matches_allowed_prefix(clean, allowed_prefix):
                return
            if respect_robots and _is_disallowed(clean, disallowed):
                return
            queued.add(clean)
            queue.append((clean, depth))

        _enqueue(start_url, 0)

        # Sitemap discovery
        sitemap_url = str(self.cfg.get("sitemap_url") or f"{origin}/sitemap.xml").strip()
        try:
            sm_resp, _ = self._safe_get(sitemap_url)
            if sm_resp.status_code == 200 and "<urlset" in sm_resp.text:
                for loc in _parse_sitemap_urls(sm_resp.text):
                    _enqueue(loc, 0)
        except (SSRFBlockedError, ConnectorError):
            pass

        docs: list[ConnectorDocument] = []
        next_pages = dict(prev_pages)
        visited = 0

        while queue and visited < max_pages:
            target_url, depth = queue.popleft()
            cond_headers: dict[str, str] = {}
            prev_meta = prev_pages.get(target_url) or {}
            if prev_meta.get("etag"):
                cond_headers["If-None-Match"] = prev_meta["etag"]
            if prev_meta.get("last_modified"):
                cond_headers["If-Modified-Since"] = prev_meta["last_modified"]

            resp, final_url = self._safe_get(target_url, extra_headers=cond_headers)
            visited += 1

            if resp.status_code == 304:
                continue
            if resp.status_code in (404, 410):
                if target_url in prev_pages:
                    docs.append(
                        ConnectorDocument(
                            external_id=f"web:{target_url}",
                            title=target_url,
                            source_url=target_url,
                            deleted=True,
                        )
                    )
                    next_pages.pop(target_url, None)
                continue
            if resp.status_code >= 400:
                continue

            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "html" in ctype or "<html" in resp.text[:512].lower():
                parser = _HtmlToMarkdownParser()
                parser.feed(resp.text)
                md = parser.markdown()
                title = parser.title.strip() or final_url
                if depth < max_depth:
                    for href in parser.links:
                        abs_url = urldefrag(urljoin(final_url, href))[0]
                        if url_matches_allowed_prefix(abs_url, allowed_prefix):
                            _enqueue(abs_url, depth + 1)
            else:
                md = resp.text.strip()
                title = final_url

            if not md:
                continue

            doc = ConnectorDocument(
                external_id=f"web:{target_url}",
                title=title,
                content=md,
                content_type="text/markdown",
                source_url=final_url,
                updated_at=str(resp.headers.get("Last-Modified") or ""),
                visibility="open",
                metadata={"url": final_url, "depth": depth},
            )
            docs.append(doc)
            next_pages[target_url] = {
                "etag": str(resp.headers.get("ETag") or ""),
                "last_modified": str(resp.headers.get("Last-Modified") or ""),
                "content_hash": doc.content_hash,
            }

        return docs, SyncCursor(value=str(visited), extra={"pages": next_pages})
