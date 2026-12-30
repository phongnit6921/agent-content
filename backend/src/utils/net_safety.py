"""Network & URL safety helpers guarding outbound HTTP connectors against SSRF (`F10`)."""

from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlsplit

from src.core.exceptions import ConnectorError

BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
        "ip6-localhost",
        "ip6-loopback",
    }
)


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        addr.is_loopback
        or addr.is_private
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def assert_safe_public_http_url(
    url: str,
    *,
    resolve_dns: bool = False,
) -> str:
    """Validate that `url` uses `http`/`https` and does not target loopback, private, or metadata IPs."""
    raw = (url or "").strip()
    if not raw:
        raise ConnectorError("Empty URL blocked by outbound safety policy.")

    parsed = urlsplit(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ConnectorError(
            f"Blocked non-HTTP(S) URL scheme '{scheme}' in '{raw[:80]}'."
        )

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ConnectorError(f"Missing hostname in URL '{raw[:80]}'.")

    if os.getenv("ALLOW_PRIVATE_SCRAPE_HOSTS", "false").strip().lower() == "true":
        return raw

    if host in BLOCKED_HOSTNAMES or host.endswith((".localhost", ".internal")):
        raise ConnectorError(
            f"Blocked outbound request to restricted local/internal host '{host}'."
        )

    # Direct IP literal check
    try:
        ipaddress.ip_address(host)
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False

    if is_ip_literal and _is_forbidden_ip(host):
        raise ConnectorError(
            f"Blocked outbound request to private/loopback IP '{host}'."
        )

    if resolve_dns and not is_ip_literal:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if scheme == "https" else 80))
            for info in infos:
                sockaddr = info[4]
                resolved_ip = str(sockaddr[0])
                if _is_forbidden_ip(resolved_ip):
                    raise ConnectorError(
                        f"Blocked outbound request: host '{host}' resolved to private/loopback IP '{resolved_ip}'."
                    )
        except ConnectorError:
            raise
        except socket.gaierror:
            # Let downstream HTTP client surface standard DNS/network resolution failure (and allow offline mocked hosts)
            pass

    return raw
