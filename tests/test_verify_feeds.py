from scripts.verify_feeds import add_feeds, verify_feed

RSS = b"<rss version='2.0'><channel><title>T</title><item><title>A</title><link>https://x.example/a</link></item></channel></rss>"
EMPTY = b"<rss version='2.0'><channel><title>T</title></channel></rss>"
ALLOWED = ["x.example", "www.x.example"]


def test_feed_with_entries_is_ok():
    assert verify_feed(200, "https://www.x.example/rss", RSS, ALLOWED) == (True, "ok")


def test_feed_subdomain_is_ok():
    assert verify_feed(200, "https://feeds.x.example/rss", RSS, ["x.example"]) == (True, "ok")


def test_http_error_is_rejected():
    assert verify_feed(404, "https://x.example/rss", RSS, ALLOWED) == (False, "http_404")


def test_redirect_to_other_host_is_rejected():
    assert verify_feed(200, "https://evil.example/rss", RSS, ["x.example"]) == (False, "off_domain")


def test_html_is_not_a_feed():
    assert verify_feed(200, "https://x.example/rss", b"<html><body>hi</body></html>", ALLOWED) == (False, "not_a_feed")


def test_feed_without_entries_is_rejected():
    assert verify_feed(200, "https://x.example/rss", EMPTY, ALLOWED) == (False, "empty_feed")


def test_add_feeds_dedupes_and_leaves_others():
    manifest = {"sources": [{"id": "A"}, {"id": "B", "rss_urls": ["u0"]}]}
    add_feeds(manifest, "A", ["u1"])
    add_feeds(manifest, "A", ["u1", "u2"])
    assert manifest["sources"][0]["rss_urls"] == ["u1", "u2"]
    assert manifest["sources"][1]["rss_urls"] == ["u0"]
