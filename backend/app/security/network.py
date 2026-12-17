import ipaddress
import socket
from urllib.parse import urlsplit

BLOCKED_PORTS = {80, 443}  # historical name: the only explicit ports a URL may carry


def _is_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped  # ::ffff:127.0.0.1 is loopback, whatever the Python version says
    # is_global excludes private, loopback, link-local (cloud metadata), CGNAT 100.64/10, documentation and
    # reserved ranges; multicast is checked separately because some multicast ranges count as global.
    return address.is_global and not address.is_multicast


def vet(url: str, allowed_domains: list[str] | None = None) -> str:
    """Check scheme, port and allowlist, resolve the host once, and return an address that every answer vetted.

    The caller must connect to the returned address (see http_client.PinnedBackend), never resolve the name again:
    a second lookup could return a different, internal address (DNS rebinding, #129).
    """
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname: raise ValueError("URL must use HTTP or HTTPS")
    if parsed.port and parsed.port not in BLOCKED_PORTS: raise ValueError("port is not allowed")
    if allowed_domains and parsed.hostname.lower() not in {d.lower() for d in allowed_domains}: raise ValueError("hostname is outside the approved domain")
    addresses = []
    for result in socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM):
        try:
            address = ipaddress.ip_address(result[4][0])
        except ValueError:  # e.g. a scoped link-local IPv6 answer
            raise ValueError("destination resolves to a blocked address") from None
        if not _is_public(address):
            raise ValueError("destination resolves to a blocked address")
        addresses.append(str(address))
    if not addresses:
        raise ValueError("destination does not resolve")
    return addresses[0]


def resolve_public(url: str, allowed_domains: list[str] | None = None) -> str:
    """Validate the URL's destination (see vet) and return its hostname."""
    vet(url, allowed_domains)
    return urlsplit(url).hostname
