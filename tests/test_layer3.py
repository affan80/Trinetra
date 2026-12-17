from pathlib import Path
from types import SimpleNamespace
import json

from scripts.import_source_registry import canonical_url, parse_document
from scripts import audit_source_registry
from backend.app.collectors.adapters import rss
from backend.app.security.http_client import sha256
from backend.app.security.network import resolve_public
from backend.app.services.object_store import ObjectStore
from backend.app.services.rss_discovery import discover

FIXTURES = Path(__file__).parent / "fixtures"

def test_registry_canonicalization_and_deduplication(tmp_path):
    document = tmp_path / "sources.md"
    document.write_text("## NEWS\n- [One](https://Example.com/?utm_source=x&a=1)\n- [Same](https://example.com/?a=1#fragment)\n- [WWW](https://www.example.com/)\n")
    rows, missing, parsed = parse_document(document)
    assert parsed == 3 and missing == 0 and len(rows) == 1
    assert rows[0]["allowed_domains"] == ["example.com", "www.example.com"]
    assert canonical_url("https://Example.com/?utm_source=x&a=1#x") == "https://example.com/?a=1"

def test_rss_collects_entries_and_checkpoint(monkeypatch):
    body = (FIXTURES / "rss_valid.xml").read_bytes()
    response = SimpleNamespace(requested_url="https://example.com/rss.xml", final_url="https://example.com/rss.xml", status_code=200, content_type="application/rss+xml", body=body, redirect_chain=[], headers={"etag": "v1"})
    monkeypatch.setattr(rss, "fetch", lambda *args, **kwargs: response)
    result = rss.collect("https://example.com/rss.xml", ["example.com"])
    assert result["entries"][0]["entry_id"] == "item-1"
    assert result["checkpoint_after"]["etag"] == "v1"

def test_hash_and_ssrf_guards():
    assert sha256(b"trinetra") == "88c9e5de4ec786f2ab07469b8837fab851a9d73ea3977792d1e9d7ae188c4b24"
    for url in ("http://localhost", "http://127.0.0.1", "http://10.0.0.1", "http://[::1]", "file:///etc/passwd"):
        try: resolve_public(url)
        except ValueError: pass
        else: raise AssertionError(url)

def test_registry_audit_collects_and_preserves(monkeypatch, tmp_path):
    response = SimpleNamespace(status_code=200, final_url="https://example.com/", content_type="text/html", body=b"evidence")
    monkeypatch.setattr(audit_source_registry, "check_robots", lambda *args: (True, "CHECKED"))
    monkeypatch.setattr(audit_source_registry, "collect_web", lambda *args, **kwargs: response)
    row = audit_source_registry.audit_source({"id": "SRC-TEST", "name": "Test", "base_url": "https://example.com/", "allowed_domains": ["example.com"], "enabled": True}, ObjectStore(str(tmp_path)))
    assert row["status"] == "COLLECTED"
    assert row["sha256"] == sha256(b"evidence")
    assert Path(row["raw_object_uri"].removeprefix("file://")).exists()


def test_registry_audit_publishes_progress_without_network(monkeypatch, tmp_path):
    output = tmp_path / "source_audit_live.json"

    def fake_audit(source, store, include_rss):
        assert json.loads(output.read_text())["status"] == "RUNNING"
        return {"id": source["id"], "name": source["id"], "base_url": "https://example.com/",
                "status": "COLLECTED", "feeds": [{"status": "COLLECTED", "entries": 2}]}

    monkeypatch.setattr(audit_source_registry, "audit_source", fake_audit)
    report = audit_source_registry.run_audit([{"id": "one"}, {"id": "two"}], ObjectStore(str(tmp_path)), output, 1, True)
    assert report["status"] == "COMPLETE"
    assert report["summary"]["completed"] == 2
    assert report["summary"]["rss_entries"] == 4
    assert json.loads(output.read_text()) == report


def test_rss_discovery_reuses_homepage_and_skips_blocked_paths():
    def unexpected_fetch(*args, **kwargs):
        raise AssertionError("blocked RSS path or homepage fetched twice")

    assert discover("https://example.com/", ["example.com"], fetcher=unexpected_fetch,
                    allowed_url=lambda url: False, home_body=b"<html></html>") == []


def _rows(n, status="FAILED", **fields):
    return [{"id": f"S{i}", "status": status, **fields} for i in range(n)]


def test_classify_all_dns_failures_is_invalid():
    assert audit_source_registry.classify_run(_rows(221, error_type="gaierror")) == ("INVALID_NO_NETWORK", 221)


def test_classify_ninety_five_percent_network_is_invalid():
    rows = _rows(19, error_type="ConnectError") + _rows(1, status="COLLECTED")
    assert audit_source_registry.classify_run(rows) == ("INVALID_NO_NETWORK", 19)


def test_classify_partial_outage_is_complete():
    rows = _rows(10, error_type="ConnectTimeout") + _rows(10, status="COLLECTED")
    assert audit_source_registry.classify_run(rows) == ("COMPLETE", 10)


def test_classify_site_errors_are_results():
    assert audit_source_registry.classify_run(_rows(20, status="HTTP_404")) == ("COMPLETE", 0)
    assert audit_source_registry.classify_run(_rows(20, error_type="ReadTimeout")) == ("COMPLETE", 0)


def test_classify_below_minimum_is_complete():
    assert audit_source_registry.classify_run(_rows(9, error_type="gaierror")) == ("COMPLETE", 9)
    assert audit_source_registry.classify_run([]) == ("COMPLETE", 0)


def test_classify_ignores_skipped_rows():
    rows = _rows(10, error_type="gaierror") + _rows(100, status="SKIPPED_DISABLED") + _rows(5, status="MISSING_URL")
    assert audit_source_registry.classify_run(rows) == ("INVALID_NO_NETWORK", 10)


def test_run_audit_reports_invalid_when_offline(monkeypatch, tmp_path):
    output = tmp_path / "audit.json"
    monkeypatch.setattr(audit_source_registry, "audit_source", lambda source, store, include_rss: {
        "id": source["id"], "status": "FAILED", "error_type": "gaierror", "error": "nodename nor servname provided"})
    report = audit_source_registry.run_audit([{"id": f"S{i}"} for i in range(12)], ObjectStore(str(tmp_path)), output, 2, False)
    assert report["status"] == "INVALID_NO_NETWORK"
    assert report["summary"]["network_failures"] == 12
    assert json.loads(output.read_text()) == report


def test_main_exit_codes(monkeypatch, tmp_path):
    manifest = tmp_path / "registry.yaml"
    manifest.write_text("sources:\n  - id: S1\n", encoding="utf-8")
    argv = ["--manifest", str(manifest), "--output", str(tmp_path / "out.json"), "--object-root", str(tmp_path / "objects")]
    for status, code in [("INVALID_NO_NETWORK", 2), ("COMPLETE", 0)]:
        monkeypatch.setattr(audit_source_registry, "run_audit", lambda *args, s=status: {"status": s, "summary": {}})
        assert audit_source_registry.main(argv) == code


def test_feed_answering_404_is_not_counted_as_collected(monkeypatch, tmp_path):
    # Live check 2026-12-13: 82 of 90 "collected" feeds were HTTP 404 pages with no entries.
    class Home:
        status_code = 200
        body = b"<html></html>"
        final_url = "https://example.com/"
        content_type = "text/html"

    monkeypatch.setattr(audit_source_registry, "check_robots", lambda *_: (True, "CHECKED"))
    monkeypatch.setattr(audit_source_registry, "fetch_with_retry", lambda *_a, **_k: Home())
    monkeypatch.setattr(audit_source_registry, "discover", lambda *_a, **_k: [{"rss_url": "https://example.com/rss.xml"}])
    monkeypatch.setattr(audit_source_registry, "collect_rss", lambda *_a, **_k: {
        "body": b"<html>Not found</html>", "status_code": 404, "entries": [], "checkpoint_after": {}})
    source = {"id": "S", "name": "S", "base_url": "https://example.com/", "enabled": True,
              "allowed_domains": ["example.com"], "discover_rss": True}
    row = audit_source_registry.audit_source(source, ObjectStore(str(tmp_path)), include_rss=True)
    assert row["feeds"][0]["status"] == "HTTP_404"
    assert row["feeds"][0]["http_status"] == 404

    monkeypatch.setattr(audit_source_registry, "audit_source", lambda *_a: row)
    report = audit_source_registry.run_audit([source], ObjectStore(str(tmp_path)), tmp_path / "out.json", 1, True)
    assert report["summary"]["rss_feeds"] == 0


def test_import_carries_over_feeds_and_queries(tmp_path, monkeypatch):
    import sys
    import yaml
    from scripts import import_source_registry as importer

    doc = tmp_path / "sources.md"
    doc.write_text("## NEWS\n- [Old News](https://old.example/)\n- [New News](https://new.example/)\n")
    out = tmp_path / "registry.yaml"
    out.write_text(yaml.safe_dump({"sources": [
        {"id": "SRC-OLD-EXAMPLE", "name": "Old News", "rss_urls": ["https://old.example/rss"], "discovery_queries": ["q"]},
    ]}))
    monkeypatch.setattr(sys, "argv", ["import_source_registry.py", str(doc), "--output", str(out)])
    importer.main()
    rows = {row["id"]: row for row in yaml.safe_load(out.read_text())["sources"]}
    assert rows["SRC-OLD-EXAMPLE"]["rss_urls"] == ["https://old.example/rss"]
    assert rows["SRC-OLD-EXAMPLE"]["discovery_queries"] == ["q"]
    assert "rss_urls" not in rows["SRC-NEW-EXAMPLE"] and "discovery_queries" not in rows["SRC-NEW-EXAMPLE"]
