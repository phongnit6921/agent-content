"""Fresh, bounded HTTP reads; all redirects are checked before the next request."""

from __future__ import annotations

import re
import socket
import threading
import time
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from src.utils.net_safety import assert_safe_public_http_url

AUDIT_BOT = "SchoolDoSEOAuditBot"
USER_AGENT = f"{AUDIT_BOT}/1.0 (+read-only website audit)"
SAFE_HEADERS = (
    "content-type",
    "content-length",
    "x-robots-tag",
    "link",
    "location",
    "retry-after",
    "content-encoding",
    "cache-control",
    "cf-cache-status",
    "x-cache",
    "x-litespeed-cache",
    "server",
    "server-timing",
    "strict-transport-security",
    "x-content-type-options",
    "x-frame-options",
    "referrer-policy",
    "permissions-policy",
    "content-security-policy",
    "expect-ct",
    "x-xss-protection",
)


def url_key(url: str) -> str:
    """Only RFC-safe comparison: preserve slash, query order/values, scheme and path case."""
    p = urlsplit(url.strip())
    if p.scheme.lower() not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ValueError("URL phải là HTTP(S) công khai và không chứa thông tin đăng nhập.")
    port = p.port
    host = p.hostname.lower()
    authority = f"[{host}]" if ":" in host else host
    if port and port != (443 if p.scheme.lower() == "https" else 80):
        authority += f":{port}"
    return urlunsplit((p.scheme.lower(), authority, p.path or "/", p.query, ""))


def allowed_url(url: str, domain: str) -> bool:
    try:
        p, base = urlsplit(url_key(url)), urlsplit(url_key(domain))
        hosts = {base.hostname, "www." + (base.hostname or "").removeprefix("www."), (base.hostname or "").removeprefix("www.")}
        return p.hostname in hosts and (p.port or (443 if p.scheme == "https" else 80)) in {80, 443, base.port or 443}
    except (ValueError, TypeError):
        return False


class AuditHTTP:
    def __init__(self, domain: str, delay: float = 0.25, *, transport=None):
        self.domain = domain
        self.delay = delay
        self._is_mock_transport = transport is not None
        self._lock = threading.Lock()
        self._next_request: dict[str, float] = {}
        self.client = httpx.Client(timeout=12.0, follow_redirects=False, headers={"User-Agent": USER_AGENT}, transport=transport)

    def close(self):
        self.client.close()

    def probe_resource(
        self,
        url: str,
        *,
        method: str = "HEAD",
        accept: str | None = None,
        max_bytes: int = 262_144,
        allow_external: bool = False,
        max_redirects: int = 5,
        measure_body: bool = False,
        fallback_get: bool = True,
    ) -> dict:
        """Bounded, read-only resource/link probe (images, CSS/JS assets, external links, hygiene endpoints)."""
        started_at = time.monotonic()
        try:
            requested = url_key(url)
        except ValueError as exc:
            return {"url": str(url), "final_url": str(url), "status_code": 0, "redirect_count": 0, "error": str(exc)}
        current = requested
        hops: list[dict] = []
        visited: set[str] = set()
        req_headers = {"User-Agent": USER_AGENT}
        if accept:
            req_headers["Accept"] = accept
        try:
            for _ in range(max_redirects + 1):
                if time.monotonic() - started_at > 20:
                    raise ValueError("PROBE_TIME_LIMIT")
                if current in visited:
                    raise ValueError("REDIRECT_LOOP")
                visited.add(current)
                if not allow_external and not allowed_url(current, self.domain):
                    raise ValueError("REDIRECT_OUT_OF_SCOPE")
                assert_safe_public_http_url(current, resolve_dns=True)
                self._throttle(current)
                use_method = "GET" if measure_body else method.upper()
                t0 = time.monotonic()
                with self.client.stream(use_method, current, headers=req_headers) as response:
                    ttfb_ms = int(round((time.monotonic() - t0) * 1000))
                    status = response.status_code
                    headers = {k: response.headers[k] for k in SAFE_HEADERS if k in response.headers}
                    size_bytes: int | None = None
                    if headers.get("content-length") and headers["content-length"].isdigit():
                        size_bytes = int(headers["content-length"])
                    body_text = ""
                    if use_method == "GET":
                        buf = bytearray()
                        truncated = False
                        for chunk in response.iter_bytes(chunk_size=32768):
                            buf.extend(chunk)
                            if len(buf) >= max_bytes:
                                truncated = True
                                break
                        if size_bytes is None:
                            size_bytes = len(buf)
                        if not measure_body:
                            body_text = bytes(buf[:32768]).decode(response.encoding or "utf-8", errors="replace")
                        else:
                            # Only capture text excerpt if small text resource
                            ctype = headers.get("content-type", "").lower()
                            if "text" in ctype or "json" in ctype or "xml" in ctype:
                                body_text = bytes(buf[:32768]).decode(response.encoding or "utf-8", errors="replace")
                if status in (405, 501) and use_method == "HEAD" and fallback_get:
                    self._throttle(current)
                    t0 = time.monotonic()
                    with self.client.stream("GET", current, headers=req_headers) as response:
                        ttfb_ms = int(round((time.monotonic() - t0) * 1000))
                        status = response.status_code
                        headers = {k: response.headers[k] for k in SAFE_HEADERS if k in response.headers}
                        size_bytes = int(headers["content-length"]) if headers.get("content-length", "").isdigit() else None
                        buf = bytearray()
                        for chunk in response.iter_bytes(chunk_size=32768):
                            buf.extend(chunk)
                            if len(buf) >= max_bytes:
                                break
                        if size_bytes is None:
                            size_bytes = len(buf)
                        body_text = bytes(buf[:16384]).decode(response.encoding or "utf-8", errors="replace")
                if status in (301, 302, 303, 307, 308) and headers.get("location"):
                    target = url_key(urljoin(current, headers["location"]))
                    hops.append({"url": current, "status_code": status, "location": target})
                    current = target
                    continue
                return {
                    "url": requested,
                    "final_url": current,
                    "status_code": status,
                    "initial_status_code": hops[0]["status_code"] if hops else status,
                    "redirect_count": len(hops),
                    "redirect_hops": hops,
                    "headers": headers,
                    "content_type": headers.get("content-type", ""),
                    "size_bytes": size_bytes,
                    "ttfb_ms": ttfb_ms,
                    "text_excerpt": body_text,
                    "error": "",
                }
            raise ValueError("TOO_MANY_REDIRECTS")
        except Exception as exc:
            return {
                "url": requested,
                "final_url": current,
                "status_code": 0,
                "initial_status_code": hops[0]["status_code"] if hops else 0,
                "redirect_count": len(hops),
                "redirect_hops": hops,
                "headers": {},
                "content_type": "",
                "size_bytes": None,
                "ttfb_ms": None,
                "text_excerpt": "",
                "error": str(exc),
                "error_code": type(exc).__name__,
            }

    def probe_dns_host(self, hostname: str) -> dict:
        """Read-only DNS resolution check (e.g. for www.<domain> NXDOMAIN detection)."""
        if self._is_mock_transport:
            return {"hostname": hostname, "resolved": True, "addresses": ["192.0.2.1"], "error": "", "mocked": True}
        try:
            infos = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
            ips = sorted({str(item[4][0]) for item in infos if item[4]})
            return {"hostname": hostname, "resolved": bool(ips), "addresses": ips[:6], "error": ""}
        except Exception as exc:
            return {"hostname": hostname, "resolved": False, "addresses": [], "error": str(exc)}

    def _throttle(self, url: str):
        host = urlsplit(url).netloc
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next_request.get(host, now))
            self._next_request[host] = start + self.delay
        if start > now:
            time.sleep(start - now)

    def get(self, url: str, *, max_bytes: int = 2_000_000, robots: dict | None = None) -> dict:
        requested = url_key(url)
        current = requested
        hops: list[dict] = []
        visited: set[str] = set()
        initial_status = None
        started_at = time.monotonic()
        ttfb_ms: int | None = None
        html_bytes = 0
        try:
            for _ in range(11):
                if time.monotonic() - started_at > 60:
                    raise ValueError("REQUEST_TIME_LIMIT")
                if current in visited:
                    raise ValueError("REDIRECT_LOOP")
                visited.add(current)
                if not allowed_url(current, self.domain):
                    raise ValueError("REDIRECT_OUT_OF_SCOPE")
                if robots is not None:
                    parsed = urlsplit(current)
                    policy = robots.get(f"{parsed.scheme}://{parsed.netloc}")
                    if policy is None or policy.get("status") != "AVAILABLE":
                        raise ValueError("REDIRECT_ROBOTS_POLICY_REQUIRED")
                    if not robots_allowed(policy.get("text", ""), current):
                        raise ValueError("REDIRECT_ROBOTS_DISALLOW")
                assert_safe_public_http_url(current, resolve_dns=True)
                for attempt in range(2):
                    self._throttle(current)
                    req_started = time.monotonic()
                    with self.client.stream("GET", current) as response:
                        ttfb_ms = int(round((time.monotonic() - req_started) * 1000))
                        headers = {k: response.headers[k] for k in SAFE_HEADERS if k in response.headers}
                        status = response.status_code
                        if initial_status is None:
                            initial_status = status
                        body = bytearray()
                        for chunk in response.iter_bytes(chunk_size=65536):
                            if time.monotonic() - started_at > 60:
                                raise ValueError("REQUEST_TIME_LIMIT")
                            body.extend(chunk)
                            if len(body) > max_bytes:
                                raise ValueError("RESPONSE_TOO_LARGE")
                        html_bytes = len(body)
                        text = bytes(body).decode(response.encoding or "utf-8", errors="replace")
                    retry_after = headers.get("retry-after", "")
                    wait = 1.0
                    if retry_after:
                        try:
                            wait = float(retry_after)
                        except ValueError:
                            try:
                                wait = max(0, (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds())
                            except (ValueError, TypeError):
                                pass
                    if status in (429, 503) and attempt == 0 and wait <= 5:
                        time.sleep(max(0, wait))
                        continue
                    break
                if status in (301, 302, 303, 307, 308) and headers.get("location"):
                    target = url_key(urljoin(current, headers["location"]))
                    hops.append({"url": current, "status_code": status, "location": target})
                    current = target
                    continue
                return {"url": requested, "final_url": current, "status_code": status,
                        "initial_status_code": initial_status, "headers": headers, "text": text,
                        "redirect_hops": hops, "redirect_chain": [h["url"] for h in hops],
                        "ttfb_ms": ttfb_ms, "response_time_ms": int(round((time.monotonic() - started_at) * 1000)),
                        "html_bytes": html_bytes}
            raise ValueError("TOO_MANY_REDIRECTS")
        except Exception as exc:
            return {"url": requested, "final_url": current, "status_code": 0,
                    "initial_status_code": initial_status or 0, "headers": {}, "text": "",
                    "redirect_hops": hops, "redirect_chain": [h["url"] for h in hops],
                    "error": str(exc), "error_code": type(exc).__name__}


def parse_robots(text: str) -> tuple[list[dict], list[str]]:
    groups, sitemaps = [], []
    agents, rules = [], []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, value = [v.strip() for v in line.split(":", 1)]
        key = key.lower()
        if key == "sitemap":
            sitemaps.append(value)
        elif key == "user-agent":
            if rules:
                groups.append({"agents": agents, "rules": rules})
                agents, rules = [], []
            agents.append(value.lower())
        elif key in ("allow", "disallow") and agents:
            rules.append((key, value))
    if agents:
        groups.append({"agents": agents, "rules": rules})
    return groups, sitemaps


def _robots_octets(value: str) -> str:
    # Decode percent-encoded unreserved ASCII only; preserve reserved delimiters.
    def replace(m):
        c = chr(int(m.group(0)[1:], 16))
        return c if c.isascii() and (c.isalnum() or c in "-._~") else m.group(0).upper()
    return re.sub(r"%[0-9a-fA-F]{2}", replace, value)


def robots_allowed(text: str, url: str, agent: str = AUDIT_BOT) -> bool:
    groups, _ = parse_robots(text)
    selected, longest = [], -1
    for group in groups:
        scores = [0 if a == "*" else len(a) for a in group["agents"] if a == "*" or a in agent.lower()]
        if not scores:
            continue
        score = max(scores)
        if score > longest:
            selected, longest = list(group["rules"]), score
        elif score == longest:
            selected.extend(group["rules"])
    p = urlsplit(url)
    path = _robots_octets(p.path + ("?" + p.query if p.query else ""))
    matches = []
    for directive, raw_pattern in selected:
        if not raw_pattern:
            continue
        pattern = _robots_octets(raw_pattern)
        terminal = pattern.endswith("$")
        pattern = pattern[:-1] if terminal else pattern
        expression = "^" + ".*".join(re.escape(x) for x in pattern.split("*")) + ("$" if terminal else "")
        if re.search(expression, path):
            matches.append((len(pattern.replace("*", "")), directive == "allow"))
    return max(matches)[1] if matches else True
