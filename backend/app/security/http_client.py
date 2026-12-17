import hashlib
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit
import httpcore
import httpx
from backend.app.security.network import vet

MAX_REDIRECTS = 5
SECRET_HEADERS = {"authorization", "cookie", "set-cookie", "proxy-authorization", "x-api-key"}

@dataclass
class FetchResult:
    requested_url: str; final_url: str; status_code: int; content_type: str; headers: dict; body: bytes; redirect_chain: list[str]

class PinnedBackend(httpcore.SyncBackend):
    """Connects only to addresses vetted for a host (#129). httpcore passes the URL's host here and uses that host
    for TLS SNI and certificate checks, so pinning the address keeps HTTPS verification against the real name."""

    def __init__(self):
        self.pins: dict[tuple[str, int], str] = {}

    def pin(self, url: str, address: str) -> None:
        parts = urlsplit(url)
        self.pins[(parts.hostname.lower(), parts.port or (443 if parts.scheme == "https" else 80))] = address

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        address = self.pins.get((host.lower(), port))
        if address is None:
            raise httpcore.ConnectError(f"destination {host}:{port} was not vetted")
        return super().connect_tcp(address, port, timeout=timeout, local_address=local_address, socket_options=socket_options)


class _PinnedTransport(httpx.HTTPTransport):
    # httpx does not expose httpcore's network_backend, so the pool is rebuilt with the same TLS context and the
    # pinned backend; if a future httpx renames these internals, the #129 tests fail instead of pinning silently.
    def __init__(self, backend: PinnedBackend):
        super().__init__(verify=True)
        self._pool = httpcore.ConnectionPool(ssl_context=self._pool._ssl_context, network_backend=backend)


def sanitized_headers(headers): return {k: v for k, v in headers.items() if k.lower() not in SECRET_HEADERS}

def fetch(url: str, allowed_domains: list[str], *, headers: dict | None = None, max_bytes: int = 10 * 1024 * 1024, timeout: float = 20.0,
          follow_redirects: bool = True, truncate: bool = False) -> FetchResult:
    """GET through the SSRF guard. follow_redirects=False returns a 3xx as-is (the caller vets each hop, e.g. robots.txt).
    truncate=True keeps the first max_bytes instead of failing (robots.txt: RFC 9309 parses at least 500 KiB)."""
    current = url; chain = []; backend = PinnedBackend()
    with httpx.Client(transport=_PinnedTransport(backend), follow_redirects=False, timeout=timeout, headers={"User-Agent": "TRINETRA-OSINT-Collector/0.1", **(headers or {})}) as client:
        for _ in range(MAX_REDIRECTS + 1):
            backend.pin(current, vet(current, allowed_domains))  # resolve once per hop; connect only there
            with client.stream("GET", current, follow_redirects=False) as response:
                if response.is_redirect and follow_redirects:
                    chain.append(current); current = urljoin(current, response.headers.get("location", "")); continue
                chunks = []; total = 0
                for chunk in response.iter_bytes():
                    if total + len(chunk) > max_bytes:
                        if not truncate: raise ValueError("response exceeds configured size limit")
                        chunks.append(chunk[:max_bytes - total]); total = max_bytes; break
                    total += len(chunk); chunks.append(chunk)
                body = b"".join(chunks)
                return FetchResult(url, str(response.url), response.status_code, response.headers.get("content-type", "").split(";", 1)[0].lower(), sanitized_headers(response.headers), body, chain)
    raise ValueError("redirect limit exceeded")

def sha256(data: bytes) -> str: return hashlib.sha256(data).hexdigest()
