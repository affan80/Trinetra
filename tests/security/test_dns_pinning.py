"""#129: the SSRF guard resolves once and the connection goes to the vetted address (no DNS rebinding)."""
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpcore
import httpx
import pytest

from backend.app.security import http_client, network


def _addrinfo(*addresses):
    return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, 443)) for a in addresses]


@pytest.fixture
def connects(monkeypatch):
    """Record every TCP connect the HTTP stack attempts, without touching the network."""
    seen = []

    def fake_connect(self, host, port, timeout=None, local_address=None, socket_options=None):
        seen.append((host, port))
        raise httpcore.ConnectError("test: no network")

    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", fake_connect)
    return seen


def test_connection_goes_to_the_vetted_address_not_a_second_lookup(monkeypatch, connects):
    answers = iter([_addrinfo("93.184.216.34")])
    calls = []

    def rebinding_resolver(host, port, *args, **kwargs):
        calls.append(host)
        return next(answers, _addrinfo("127.0.0.1"))  # every later lookup rebinds to loopback

    monkeypatch.setattr(network.socket, "getaddrinfo", rebinding_resolver)
    monkeypatch.setattr(socket, "getaddrinfo", rebinding_resolver)
    with pytest.raises(httpx.ConnectError):
        http_client.fetch("https://rebind.example/feed", ["rebind.example"])
    assert connects == [("93.184.216.34", 443)]
    assert calls == ["rebind.example"]


@pytest.mark.parametrize("addresses", [
    ("93.184.216.34", "127.0.0.1"),  # every answer is checked, not just the first
    ("::ffff:127.0.0.1",),  # IPv4-mapped loopback
    ("100.64.0.1",),  # carrier-grade NAT space is not public
    ("169.254.169.254",),  # cloud metadata
])
def test_any_non_public_answer_is_refused(monkeypatch, connects, addresses):
    monkeypatch.setattr(network.socket, "getaddrinfo", lambda *a, **k: _addrinfo(*addresses))
    with pytest.raises(ValueError, match="blocked address"):
        http_client.fetch("https://mixed.example/", ["mixed.example"])
    assert connects == []


def test_unvetted_host_is_refused_at_connect():
    backend = http_client.PinnedBackend()
    with pytest.raises(httpcore.ConnectError, match="not vetted"):
        backend.connect_tcp("elsewhere.example", 443)


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/hop":
            self.send_response(302); self.send_header("Location", f"http://second.test:{self.server.server_address[1]}/end")
            self.end_headers(); return
        body = self.headers["Host"].encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


def test_pinned_connection_keeps_the_host_header_and_revets_each_hop(monkeypatch, server):
    vetted = []

    def vet(url, allowed_domains=None):
        vetted.append(url)
        return "127.0.0.1"

    monkeypatch.setattr(http_client, "vet", vet)
    result = http_client.fetch(f"http://first.test:{server}/hop", ["first.test", "second.test"])
    assert result.status_code == 200 and result.body == f"second.test:{server}".encode()
    assert vetted == [f"http://first.test:{server}/hop", f"http://second.test:{server}/end"]


def test_vet_returns_a_checked_address(monkeypatch):
    monkeypatch.setattr(network.socket, "getaddrinfo", lambda *a, **k: _addrinfo("93.184.216.34"))
    assert network.vet("https://ok.example/", ["ok.example"]) == "93.184.216.34"
    with pytest.raises(ValueError, match="approved domain"):
        network.vet("https://other.example/", ["ok.example"])
