"""One strict host rule for the allow list (#68).

A URL's host is read with ``urlsplit().hostname``. URLs whose authority holds
``\\`` or ``@`` are refused outright: HTTP clients disagree on which host they
name. Only a leading ``www.`` is ignored. An allow entry with a port
(``127.0.0.1:8080``) matches that exact host and port; one without a port
matches the host and its subdomains on any port.
"""
from __future__ import annotations

from urllib.parse import urlsplit


def strip_www(host: str) -> str:
    host = host.strip().lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def url_host(url: str) -> tuple[str, int | None] | None:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if "\\" in parts.netloc or "@" in parts.netloc or not parts.hostname:
        return None
    return strip_www(parts.hostname), port


def host_allowed(url: str, allowed: list[str]) -> bool:
    found = url_host(url)
    if found is None:
        return False
    host, port = found
    for entry in allowed:
        entry = strip_www(entry)
        if not entry:
            continue
        if ":" in entry:
            entry_host, _, entry_port = entry.rpartition(":")
            if entry_port.isdigit():
                if host == strip_www(entry_host) and port == int(entry_port):
                    return True
                continue
        if host == entry or host.endswith("." + entry):
            return True
    return False
