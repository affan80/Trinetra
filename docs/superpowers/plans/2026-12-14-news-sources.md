# News Sources Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The crawler reads the one canonical source list, crawls only listed sites, collects verified feeds of trusted news outlets, and turns GDELT watchlist searches into full crawls (listed sites) or leads (unlisted sites).

**Architecture:** `SourceRegistry` learns to load `config/source_registry.yaml`; `SourcePolicy.from_registry` becomes the default allow list for frontier and spider. `DiscoveryRunner` gains watchlist-driven GDELT queries and a lead sink. A hand-run script verifies feeds and writes them into the YAML; the importer keeps them.

**Tech Stack:** Python 3.12, pytest, Scrapy 2.16, requests, PyYAML, SQLAlchemy, Redis (faked in tests), `http.server` for local integration servers.

**Spec:** `docs/superpowers/specs/2026-12-14-news-sources-design.md`

## Global Constraints

- No test touches the internet; integration tests use `ThreadingHTTPServer` on `127.0.0.1`, port 0.
- No request to a host not on the list — feed, page or lead (anti-goal). Leads are never fetched.
- No paywall, robots, CAPTCHA or ToS bypass (#68). Feeds must pass robots.txt.
- GDELT: at most 1 request per 5 s; `timespan` `1d`; at most `DISCOVERY_MAX_QUERIES` (default 20) queries per run; `GDELT_ENDPOINT` overrides the URL.
- Priority map HIGH/MEDIUM/LOW → 80/60/40; class map NEWS/BLOG/other → `news`/`blog`/`web`.
- Leads: Redis list `news_leads`, newest 10,000 kept; dedupe source `gdelt_lead`, TTL 7 days (604800 s).
- Test command for the whole suite: `PYTHONPATH=. /Users/mohammadaffananas/Trinetra/.venv/bin/python -m pytest -q` (baseline at branch start: 163 passed, 6 skipped).
- Commits: Conventional Commits, end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. A YAML source with `enabled: false` must not appear in discovery or the allow list — pinned in Task 1 and Task 2.
2. A GDELT hit on a subdomain of a listed site (`edition.example.com` when `example.com` is listed) is a crawl, not a lead — pinned in Task 6.
3. GDELT answering plain text (its error format) or HTTP 429 must record an error and let RSS/sitemap discovery finish — pinned in Task 5 and Task 7.
4. Database unreachable when reading watchlists: discovery runs with registry queries and records one error — pinned in Task 6.
5. A feed that redirects to another host passes HTTP but must be rejected — pinned in Task 3.

---

### Task 1: Load the canonical YAML registry

**Files:**
- Modify: `services/ingestion/scraper/policy/source_registry.py`
- Delete: `config/scraper/source_registry.json`, `config/scraper/README.md`; update the line in `config/README.md` that lists `source_registry.json`
- Test: `tests/scraper/test_registry_yaml.py` (new); modify `tests/scraper/test_scrapers.py::test_source_registry_loads_json_config` → rename `test_source_registry_loads_canonical_yaml`

**Interfaces:**
- Produces: `SourceRegistryEntry.allowed_domains: list[str]` (new field, default empty); `SourceRegistry.from_yaml_dicts(sources: list[dict]) -> SourceRegistry`; `SourceRegistry.from_file(path=None)` dispatches on extension (`.yaml`/`.yml` → YAML mapping, else JSON as today); `DEFAULT_REGISTRY_PATH` = `config/source_registry.yaml` (env `SOURCE_REGISTRY_PATH` still wins). `SourceRegistryEntry.matches_url` also matches any host in `allowed_domains`.

- [ ] **Step 1: Write the failing tests** in `tests/scraper/test_registry_yaml.py`:

```python
def yaml_source(**over):
    base = {"id": "SRC-X", "name": "X News", "sector": ["NEWS"], "source_class": "NEWS",
            "base_url": "https://www.x.example/", "allowed_domains": ["x.example", "www.x.example"],
            "enabled": True, "priority": "HIGH", "country": ["IN"], "robots_policy": "CHECK"}
    return {**base, **over}

def test_yaml_maps_fields():
    e = SourceRegistry.from_yaml_dicts([yaml_source(rss_urls=["https://x.example/rss"], discovery_queries=["q"])]).entries[0]
    assert (e.source_name, e.source_type, e.priority) == ("X News", "news", 80)
    assert e.allowed_domains == ["x.example", "www.x.example"]
    assert e.rss_urls == ["https://x.example/rss"] and e.discovery_queries == ["q"]
    assert e.country_tags == ["IN"] and e.topic_tags == ["news"] and e.robots_obey is True

def test_yaml_class_and_priority_maps():
    reg = SourceRegistry.from_yaml_dicts([
        yaml_source(id="A", source_class="BLOG", priority="LOW"),
        yaml_source(id="B", source_class="GOVERNMENT", priority="MEDIUM")])
    assert [(e.source_type, e.priority) for e in reg.entries] == [("blog", 40), ("web", 60)]

def test_yaml_disabled_source_is_not_enabled():
    reg = SourceRegistry.from_yaml_dicts([yaml_source(enabled=False)])
    assert reg.enabled_entries == []

def test_from_file_reads_yaml(tmp_path):
    p = tmp_path / "r.yaml"; p.write_text(yaml.safe_dump({"sources": [yaml_source()]}))
    assert SourceRegistry.from_file(str(p)).entries[0].source_name == "X News"

def test_matches_url_uses_allowed_domains():
    e = SourceRegistry.from_yaml_dicts([yaml_source(allowed_domains=["x.example", "y.example"])]).entries[0]
    assert e.matches_url("https://news.y.example/a") and not e.matches_url("https://z.example/a")
```

In `test_scrapers.py`, the renamed test asserts `SourceRegistry.from_file()` has more than 200 entries and contains `"Books To Scrape Test"`.

- [ ] **Step 2: Run them, expect FAIL** (`AttributeError: from_yaml_dicts`).
Run: `PYTHONPATH=. .../python -m pytest tests/scraper/test_registry_yaml.py tests/scraper/test_scrapers.py -q`

- [ ] **Step 3: Implement.** `from_yaml_dicts` keeps disabled sources as entries with `enabled=False`. `robots_policy` other than `CHECK` → `robots_obey` stays `True` (never weaker). Delete the JSON registry and its README; fix `config/README.md`.

- [ ] **Step 4: Run Task 1 tests and the whole suite, expect PASS.** Fix any test that relied on the JSON (grep `source_registry.json`).

- [ ] **Step 5: Commit** `feat(registry): crawler and discovery load the canonical YAML registry (#67)`.

### Task 2: Allow only listed sites

**Files:**
- Modify: `services/ingestion/scraper/policy/source_policy.py`, `services/storage/shared/url_frontier.py`, `services/ingestion/crawlers/spiders/frontier_spider.py`
- Test: `tests/scraper/test_registry_policy.py` (new)

**Interfaces:**
- Consumes: Task 1 `SourceRegistry`, `SourceRegistryEntry.allowed_domains`.
- Produces: `SourcePolicy.from_registry(registry: SourceRegistry) -> SourcePolicy` with `allow_domains` = lower-cased, `www.`-stripped union of enabled entries' `allowed_domains` plus `SCRAPER_ALLOW_DOMAINS`; new field `allow_all: bool = True` (default keeps old behaviour for explicit `SourcePolicy()` callers) and `from_registry` sets `allow_all=False`, so an empty union allows nothing. `UrlFrontier(policy=None)` and `FrontierSpider(source_policy=None)` default to `SourcePolicy.from_registry(SourceRegistry.from_file())`.

- [ ] **Step 1: Write failing tests:**

```python
def reg(*entries): return SourceRegistry.from_yaml_dicts(list(entries))

def test_listed_and_subdomain_allowed_unlisted_refused():
    p = SourcePolicy.from_registry(reg(yaml_source()))
    assert p.is_allowed("https://x.example/a") and p.is_allowed("https://edition.x.example/a")
    assert not p.is_allowed("https://other.example/a")

def test_disabled_source_not_allowed():
    assert not SourcePolicy.from_registry(reg(yaml_source(enabled=False))).is_allowed("https://x.example/a")

def test_empty_registry_allows_nothing():
    assert not SourcePolicy.from_registry(SourceRegistry([])).is_allowed("https://x.example/a")

def test_deny_list_wins(monkeypatch):
    monkeypatch.setenv("SCRAPER_DENY_DOMAINS", "x.example")
    assert not SourcePolicy.from_registry(reg(yaml_source())).is_allowed("https://x.example/a")

def test_frontier_default_policy_is_registry(monkeypatch):
    f = UrlFrontier(queue=FakeQueue(), dedupe=FakeDedupe())
    assert f.enqueue({"url": "https://unlisted-host.example/a"}).reason == "source_policy_rejected"
    assert f.enqueue({"url": "https://books.toscrape.com/x"}).accepted
```

(`yaml_source` is imported from `tests.scraper.test_registry_yaml`; `FakeQueue`/`FakeDedupe` from `tests.scraper.test_scrapers`.)

- [ ] **Step 2: Run, expect FAIL** (`from_registry` missing).
- [ ] **Step 3: Implement** as in Interfaces.
- [ ] **Step 4: Run Task 2 tests + whole suite, expect PASS.** Piece 1 spider tests pass explicit policies and must stay green.
- [ ] **Step 5: Commit** `feat(policy): crawl only hosts listed in the source registry (#67)`.

### Task 3: Feed verification

**Files:**
- Create: `scripts/verify_feeds.py`
- Test: `tests/test_verify_feeds.py`

**Interfaces:**
- Produces: `verify_feed(status_code: int, final_url: str, body: bytes, allowed_domains: list[str]) -> tuple[bool, str]` — reason one of `"ok"`, `"http_<code>"`, `"off_domain"`, `"not_a_feed"`, `"empty_feed"`; `add_feeds(manifest: dict, source_id: str, urls: list[str]) -> dict` (appends without duplicates, keeps order). CLI: `python scripts/verify_feeds.py SOURCE_ID[=URL,URL] ... [--manifest PATH] [--write]`; with no `=URL` it uses `rss_discovery.discover` candidates. Fetching uses `backend.app.security.http_client.fetch` and is preceded by a robots.txt check (`urllib.robotparser`, user agent `TrinetraOSINT/1.0`); robots refusal → reason `"robots"`. Prints one line per URL: `SOURCE_ID  URL  ok|reason  entries`.

- [ ] **Step 1: Failing tests:** RSS with one item → `(True,"ok")`; status 404 → `(False,"http_404")`; final URL on `evil.example` with allowed `["x.example"]` → `(False,"off_domain")`; HTML body → `(False,"not_a_feed")`; valid RSS with zero items → `(False,"empty_feed")`; `add_feeds` twice with the same URL keeps one copy and other sources untouched.
- [ ] **Step 2: Run, expect FAIL** (module missing).
- [ ] **Step 3: Implement.** Host comparison ignores `www.` and allows subdomains.
- [ ] **Step 4: Run, expect PASS; whole suite green.**
- [ ] **Step 5: Commit** `feat(feeds): verify feeds before they enter the registry`.

### Task 4: Importer keeps hand-added fields

**Files:**
- Modify: `scripts/import_source_registry.py`
- Test: `tests/test_layer3.py` (append)

**Interfaces:**
- Produces: `carry_over(records: list[dict], existing: list[dict], keys=("rss_urls", "discovery_queries")) -> list[dict]` — copies those keys from the existing YAML row with the same `id`. `main()` reads the current `--output` file (if present) and applies `carry_over` before writing. `--seed` additionally stores `rss_urls` in `Source.config["rss_urls"]` when present.

- [ ] **Step 1: Failing test** `test_import_carries_over_feeds_and_queries(tmp_path)`: write a `.md` with one NEWS link and an existing YAML whose row for that id has `rss_urls: [u]`, `discovery_queries: [q]`; run `main` via `sys.argv`; reloaded YAML row has both; a source absent from the old YAML has neither key.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS; suite green.**
- [ ] **Step 5: Commit** `fix(registry): importer keeps verified feeds and queries (#67)`.

### Task 5: GDELT connector hardening and watchlist queries

**Files:**
- Modify: `services/ingestion/scraper/discovery/connectors/gdelt.py`
- Create: `services/ingestion/scraper/discovery/queries.py`
- Test: `tests/scraper/test_gdelt_queries.py`

**Interfaces:**
- Produces:
  - `GdeltConnector.endpoint` read from `GDELT_ENDPOINT` env at construction (default unchanged); default `rate_limit_seconds` = `env_float("GDELT_RATE_LIMIT_SECONDS", 5.0)`; `discover(..., timespan="1d")`.
  - `watchlist_query(include: list[str], exclude: list[str]) -> str | None` — `None` if no include; one include → `"a"`; several → `("a" OR "b")`; each exclude appends ` -"c"`. Terms are always double-quoted; inner `"` removed.
  - `watchlist_queries(session) -> list[str]` — ACTIVE watchlists ordered CRITICAL, HIGH, MEDIUM, LOW, then `created_at`; one query each.
  - `build_queries(watchlist: list[str], registry: list[str], extra: list[str], cap: int) -> list[str]` — order watchlist, registry, extra; case-insensitive dedupe; first `cap`.

- [ ] **Step 1: Failing tests:**

```python
def test_watchlist_query_shapes():
    assert watchlist_query([], ["x"]) is None
    assert watchlist_query(["navy"], []) == '"navy"'
    assert watchlist_query(["navy", "coast guard"], ["film"]) == '("navy" OR "coast guard") -"film"'

def test_build_queries_order_dedupe_cap():
    assert build_queries(["A", "b"], ["a", "c"], ["d"], cap=3) == ["A", "b", "c"]

def test_watchlist_queries_active_only_priority_order(db):  # sqlite fixture, seeded user + 3 watchlists
    # LOW active ["l"], CRITICAL active ["c"], HIGH draft ["h"]
    assert watchlist_queries(db) == ['"c"', '"l"']

def test_gdelt_plain_text_answer_is_an_error():
    r = GdeltConnector(session=FakeSession([FakeResponse(data=ValueError("x"), text="Your query was too short")]),
                       rate_limit_seconds=0, retries=0).discover("q")
    assert r.candidates == [] and r.errors[0].code == "invalid_json"

def test_gdelt_endpoint_and_timespan(monkeypatch):
    monkeypatch.setenv("GDELT_ENDPOINT", "http://127.0.0.1:1/gdelt")
    s = FakeSession([FakeResponse(data={"articles": []})])
    GdeltConnector(session=s, rate_limit_seconds=0).discover("q")
    assert s.calls[0]["url"] == "http://127.0.0.1:1/gdelt" and s.calls[0]["params"]["timespan"] == "1d"

def test_gdelt_default_spacing_is_five_seconds(monkeypatch):
    monkeypatch.delenv("GDELT_RATE_LIMIT_SECONDS", raising=False)
    assert GdeltConnector().rate_limit_seconds == 5.0
```

The `db` fixture: a SQLite file under `tmp_path`, `create_engine` + `Base.metadata.create_all`, a `User` row for `created_by` (do not reuse `backend.app.db.database.engine`).

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS; suite green.**
- [ ] **Step 5: Commit** `feat(gdelt): watchlist queries, 1d window, 5 s spacing, configurable endpoint`.

### Task 6: Leads and the GDELT split in discovery

**Files:**
- Create: `services/ingestion/scraper/discovery/leads.py`
- Modify: `services/ingestion/scraper/discovery/run_discovery.py`
- Test: `tests/scraper/test_discovery_split.py`

**Interfaces:**
- Consumes: Task 2 `SourcePolicy.from_registry`; Task 5 `build_queries`, `watchlist_queries`.
- Produces:
  - `lead_from_candidate(candidate: UrlCandidate, now: datetime) -> dict` — the spec's lead shape (`item_type` `"news_lead"`, `discovered_at` UTC ISO with `Z`).
  - `class LeadSink(queue=None, dedupe=None, cap=10_000, ttl_seconds=604_800)` with `push(lead: dict) -> bool` (False when duplicate; dedupe source `gdelt_lead`); after LPUSH trims to `cap` with `LTRIM key 0 cap-1` through the queue's redis client. Defaults build `RedisQueue("news_leads")` / `RedisDedupe()`.
  - `DiscoveryRunner(registry=None, frontier=None, metrics=None, max_results=None, lead_sink=None, query_source=None, policy=None)`; `policy` defaults to `SourcePolicy.from_registry(self.registry)`; `query_source: Callable[[], list[str]] | None`.
  - `run()` summary gains `"leads": int`, `"lead_duplicates": int`, and in dry run `"leads_preview": list[dict]`. GDELT candidates whose URL the policy refuses go to the lead sink; all others to the frontier as today. Queries = `build_queries(query_source() or [], registry_queries(), queries, cap=env_int("DISCOVERY_MAX_QUERIES", 20))`; an exception from `query_source` adds `{"source": "watchlists", "code": "watchlist_query_failed", ...}` to `summary["errors"]` and continues with `[]`.
  - `DEFAULT_CONNECTORS = ["rss", "sitemap", "gdelt"]`. `main()` passes `query_source` that opens `backend.app.db.database.SessionLocal()` and calls `watchlist_queries`. `--registry` help text says YAML; module docstring/help states "one discovery process at a time".

- [ ] **Step 1: Failing tests** (FakeFrontier with `enqueue` recording URLs, FakeLeadSink, `GdeltConnector` patched via a `FakeSession`):
  - listed host → frontier; unlisted → lead; `edition.x.example` (subdomain of listed) → frontier.
  - same unlisted URL twice → `leads == 1`, `lead_duplicates == 1`.
  - `query_source` raising → one `watchlist_query_failed` error, GDELT still called with registry queries.
  - dry run → nothing pushed, `leads_preview` has the lead.
  - `LeadSink` with a fake redis: 3 pushes with `cap=2` leaves 2 items; duplicate returns False and passes `ttl_seconds=604800` to dedupe.
  - `DEFAULT_CONNECTORS` contains `"gdelt"`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** The runner must not fetch lead URLs in any path.
- [ ] **Step 4: Run, expect PASS; suite green.**
- [ ] **Step 5: Commit** `feat(discovery): GDELT hits on unlisted sites become leads, never fetched`.

### Task 7: End-to-end integration against local servers

**Files:**
- Test: `tests/scraper/test_news_integration.py`

**Interfaces:**
- Consumes: everything above; Piece 1 harness (`Site`-style server, `run_crawl`, `CRAWL_PRELUDE` from `tests/scraper/test_spider_start.py`).

- [ ] **Step 1: Write tests** with one local server that serves `/feed.xml` (RSS with two items on the same host), `/news/a`, `/news/b` (article HTML), `/gdelt` (JSON with one article on the server's host and one on `unlisted.invalid`), and logs every path. A registry YAML fixture in `tmp_path` lists only `127.0.0.1:<port>` with `rss_urls: [http://127.0.0.1:<port>/feed.xml]`.
  - `test_discovery_end_to_end`: `DiscoveryRunner(registry=..., frontier=FakeFrontier, lead_sink=FakeLeadSink, query_source=lambda: ['"navy"'])` with `GDELT_ENDPOINT` and `GDELT_RATE_LIMIT_SECONDS=0` → frontier has `/news/a`, `/news/b` and the GDELT on-host article; one lead for `unlisted.invalid`; `errors == []`.
  - `test_gdelt_429_does_not_stop_rss`: `/gdelt` answers 429 → RSS candidates still enqueued; one GDELT error recorded.
  - `test_crawl_from_frontier_never_requests_unlisted`: subprocess crawl (`FrontierSpider`, `SOURCE_REGISTRY_PATH` = fixture, default policy) of the frontier's candidates plus `http://unlisted.invalid/x` → 2 items scraped; server log has no request outside the listed paths; dead letter `source_policy_rejected` for the unlisted URL.
- [ ] **Step 2: Run.** These must pass given Tasks 1–6; if any passes trivially, check it by temporarily breaking the split (route all GDELT to frontier) and watching it fail, then restore.
- [ ] **Step 3: Whole suite green.**
- [ ] **Step 4: Commit** `test(news): end-to-end discovery and crawl against local feed and GDELT servers`.

### Task 8: Remove the broken news collector

**Files:**
- Delete: `services/ingestion/scraper/news_collector.py`
- Test: `tests/smoke/test_imports.py` (add `test_broken_news_collector_removed`: `importlib.util.find_spec("services.ingestion.scraper.news_collector") is None`)

- [ ] **Step 1: Failing test, run, expect FAIL.**
- [ ] **Step 2: Delete the file; `grep -rn news_collector` shows no code references.**
- [ ] **Step 3: Suite green; commit** `chore(scraper): remove unused broken news collector`.

### Task 9: Live feed verification and new outlets

Network step, run by hand once. Not part of the test suite.

**Files:**
- Modify: `docs/source_registry.md` (new outlets under `## NEWS`), `config/source_registry.yaml` (regenerated, then `rss_urls` written), `PROJECT_STATE.md`

- [ ] **Step 1:** Add to `docs/source_registry.md` under `## NEWS`: The Hindu, Hindustan Times, Times of India, India Today, ThePrint, The Wire, Deccan Herald, Economic Times, Business Standard, PIB, BBC News, DW, France 24, The Guardian, The Diplomat, Defense News, Breaking Defense, Naval News (home page links). Run `python scripts/import_source_registry.py` (no `--seed`). Expected: YAML has the new NEWS sources; existing ids unchanged (`git diff --stat` shows only additions in the YAML for existing rows).
- [ ] **Step 2:** `python scripts/verify_feeds.py <every NEWS and BLOG id> --write > artifacts/feed_verification_2026-12-14.txt`. For outlets whose discovery finds no feed, retry with the outlet's documented feed URL (`ID=URL`). Expected: each listed id has ≥1 `ok` line or a recorded reason.
- [ ] **Step 3:** Rerun `python scripts/import_source_registry.py` and confirm `rss_urls` survive (Task 4 in practice).
- [ ] **Step 4:** Dry run `python -m services.ingestion.scraper.discovery.run_discovery --dry-run --connectors rss,gdelt --query '"Indian Navy"'`. Expected: candidates from verified feeds, some leads, no `watchlist_query_failed` if the DB is reachable (otherwise recorded, not fatal).
- [ ] **Step 5:** Add a "## News sources (2026-12-14)" section to `PROJECT_STATE.md`: outlets added, feeds verified per outlet, outlets dropped and why, dry-run counts (candidates, leads, errors). Keep `artifacts/` out of git.
- [ ] **Step 6:** Suite green; commit `feat(sources): add verified news outlets and feeds`.
