# TRINETRA Layer 5

## Current layer
Layer 5 — Data quality, exact deduplication, and representative clustering. Layer 4 canonical records are the input contract.

## Completed components
- Normalized SQLAlchemy UUID schema for users, watchlists, entities, locations, keywords, sources, alert rules, profiles, generated queries, and audit logs.
- JWT/password authentication and ADMIN/ANALYST/VIEWER RBAC.
- Watchlist CRUD, lifecycle validation, deterministic parser/query expansion, profile versioning, previews, and audit history.
- Source and adapter registry foundation, collection plans/schedules/jobs, fingerprints, Redis handoff, Celery dispatch contract, rate/retry/checkpoint/health services, and collector worker heartbeat API.
- Markdown source importer and canonical YAML seed; hardened HTTP/SSRF client; RSS discovery/fixture collector; raw evidence/provenance models; SHA-256 content-addressed storage with MinIO or local fallback.

## Database schema summary
Models live in `backend/app/db/models.py`; Alembic scaffold is under `backend/alembic`. Layer 3 adds `raw_objects`, `collection_provenance`, and `robots_cache`.

## API endpoints implemented
Auth/register/login; Layer 1 profile APIs; Layer 2 source/plan/job APIs; Layer 3 RSS job execution endpoint: `POST /api/v1/collection-jobs/{id}/collect/rss`.

## Remaining tasks
- Add WEB/API/document/media adapters behind the same hardened fetch contract.
- Add quarantine/ClamAV, robots cache, MIME validation, Prometheus/JSON logging, and production Alembic migrations.
- Replace metadata-based initial migration with a generated PostgreSQL migration before production.

## Known issues
- Alembic initial migration uses metadata creation for the first local scaffold.
- Frontend build needs the Next SWC cache available in the local environment.
- Only the explicit RSS execution endpoint performs network collection; no analysis is performed.
- RSS execution is explicit and source-configured; tests use fixtures and do not contact live sites.

## Current milestone
First Layer 5 vertical slice complete: canonical record → quality → raw/text fingerprints → exact lookup → cluster → representative → annotation.

## Completed Layer 5 modules
- `backend/app/dedup/quality`: deterministic quality validation/scoring (`quality-v1`).
- `backend/app/dedup/fingerprints`: Unicode/whitespace normalization and SHA-256 text fingerprints (`fingerprint-v1`).
- `backend/app/dedup/clusters`: non-destructive cluster membership and representative selection.
- `backend/app/dedup/services/dedup_pipeline.py`: idempotent exact raw/text dedup and same-URL document-version records.

## Layer 5 database tables
`canonical_records`, `record_quality`, `record_fingerprints`, `duplicate_clusters`, `duplicate_cluster_members`, `record_similarities`, `duplicate_overrides`.

## API
`POST /api/v1/records/{id}/deduplicate`; quality, duplicate, similarity, and paginated cluster-member reads.

## Outstanding work
SimHash blocking, MinHash/LSH, conservative similarity decisions, lineage/attribution, document families, media fingerprints, Celery queue routing, metrics, and production migrations.

## Known Layer 5 issues
- Layer 4 had no persisted model in this checkout; `canonical_records` is the minimal explicit input seam and must be replaced by the real Layer 4 table when available.
- Alembic still uses metadata-based initial creation.

## Verification / security audit
- Local Layer 1–5 suite: 6 passed.
- React frontend lint: passed; no `dangerouslySetInnerHTML`, `innerHTML`, `eval`, or equivalent sink found.
- Fixed non-owner watchlist/plan/job/record access paths with ownership checks; added IDOR regression coverage.
- Hardened HTTP reads to stream and enforce response-size limits before buffering; bounded API lists, scheduler work, and representative scans.
- Docker Compose syntax is valid, but Docker daemon access is unavailable in this environment, so image build/start could not run.
- Added `backend/requirements.txt` so Docker installs only the active Layer 1–5 stack; legacy crawler/ML packages remain isolated in the root requirements for legacy services.
- Consolidated crawler imports on the existing canonical `services.ingestion.crawlers` and `services.ingestion.scraper` packages; removed obsolete top-level compatibility aliases and generated embedded environments.
- Optional Scrapy-based tests now skip cleanly when the legacy crawler dependencies are not installed in the minimal backend environment.
- Removed the unnecessary `python-dotenv` runtime dependency from the active Redis helper; environment variables are read directly.
- Full repository pytest collection: 9 passed, 2 skipped, 4 deprecation warnings. Removed the obsolete root Kafka smoke test instead of restoring the out-of-scope Kafka dependency to the active stack.
- Compileall, frontend lint, Docker Compose config, and canonical imports pass. Docker image build remains unverified because the Docker daemon is unavailable.
- Frontend production build passes with the stable Webpack builder; Next tracing is pinned to the frontend workspace root.
- Native runtime verified with SQLite: `backend/run.py` starts Uvicorn, `/health` returns 200, and registration returns a JWT. Frontend production server returned 200 for `/` and `/watchlists`.
- Local RSS fixture collection verified: one entry parsed, ETag/Last-Modified checkpoint produced, SHA-256 generated, and raw evidence written to the local object-store fallback.
- `run_tests.sh` now runs offline checks and reports optional Scrapy live runs as skipped instead of failing when Scrapy is absent.
- Live registry smoke run completed for all 3 configured base URLs and 2 discovered RSS feeds using bounded SSRF-validated HTTP; raw bytes were hashed and written to `/tmp/trinetra-live-evidence`.
- RSS discovery now deduplicates feeds by final URL when the same feed is found through HTML and conventional paths.
- Added `scripts/audit_source_registry.py` for bounded robots-aware collection and JSON reporting across every enabled manifest URL; current live report: 3/3 collected, 2 RSS feeds, 35 entries, 0 failures.
- Expanded `docs/source_registry.md` from 3 to 218 parsed links from the supplied government, defence/aerospace, aviation, maritime/naval, and cargo/logistics lists; canonical manifest contains 217 unique sources with no duplicate IDs or base URLs.
- Full 217-source base audit completed with 167 collected, 34 transport/configuration failures, 12 HTTP-forbidden responses, and 4 robots/policy blocks. Report: `artifacts/source_audit_217_final.json`.
- Importer now merges www/non-www source variants and emits both explicit approved host variants for redirect validation; transient audit network errors retry three times with bounded backoff.
- Registry audit artifacts are ignored by Git; canonical source manifest remains the version-controlled seed.
- Restored the canonical Scrapy `NewsItem`, `BlogItem`, and `ImageItem` contract in `services/storage/common/items.py`; removed legacy NER/Kafka pipelines from default spider startup so collection does not require Layer 6 or Kafka.
- Fixed optional Parsel fallback extraction and the source registry path; all local tests pass with or without Scrapling installed.
- Scrapy discovery now loads `blogs`, `frontier`, `images`, `news`, and `telegram`; the default crawler settings disable Telnet, NER, and Kafka startup coupling.
- Full `.venv` regression suite: 29 passed, 4 deprecation warnings.

## Collection baseline (2026-12-13, #89)

- **The 2026-09-24 report (`artifacts/source_audit_live.json`, 0/221 collected) was invalid**: all 221 failures were
  `gaierror` (no DNS on the machine). The live check now marks such a run `INVALID_NO_NETWORK` (≥ 90 % of ≥ 10
  attempted sources failed on `gaierror`/`ConnectError`/`ConnectTimeout`) and exits 2. `summary.network_failures`
  counts those errors in every report; note that httpx raises `ConnectError` for TLS handshake failures and connection
  resets too, so on a healthy run it mostly counts site-side TLS problems (17 in the baseline, only 1 of them DNS). A feed counts as collected only on a 2xx response (`HTTP_<code>` otherwise).
- **Scrapy spiders start again**: `frontier`, `news`, `blogs`, `images` used `start_requests()`, which Scrapy 2.16
  never calls (the frontier collected nothing). They use `async def start()` now; `tests/scraper/test_spider_start.py`
  runs each in a real crawl against a local server.
- **Run the check:** `python -m scripts.audit_source_registry --rss --workers 8 --output artifacts/source_audit_<date>.json`.
  Exit 0 = a result; exit 2 = the network was down, rerun later. Reports stay git-ignored.

Baseline run 2026-12-13 (macOS, home network), status `COMPLETE`:

| Result | Sources |
|---|---|
| Collected (2xx) | 168 / 221 |
| HTTP 403 forbidden | 17 |
| robots.txt blocked | 5 |
| Failed: TLS certificate not trusted (seen from this machine; recheck elsewhere before disabling sources) | 10 |
| Failed: redirect to a host outside the approved domains | 9 |
| Failed: connection reset / TLS EOF | 6 |
| Failed: redirect loop, size limit, read timeout, DNS, HTTP 500 | 6 |

| Sector | Collected |
|---|---|
| News | 4 / 4 |
| Blogs / analysis | 2 / 2 |
| Defence industry | 35 / 41 |
| Aviation | 37 / 45 |
| Government | 34 / 48 |
| Maritime / naval | 28 / 39 |
| Cargo / logistics | 27 / 42 |
| Test fixture (books.toscrape.com) | 1 / 1 |

One source (globalpsa.com) is in both maritime and cargo, so the sector rows add up to 222.

RSS: 92 candidate feed URLs discovered; 19 answer 2xx (17 distinct: Alt News and shipmin.gov.in each expose the same
feed under two URLs, which feed discovery does not merge), 69 are 404 and 4 are 405. Six sources deliver entries,
**265 unique** (the summary's `rss_entries` says 285 because the two duplicate feeds are counted twice): The Indian
Express 200, Al Jazeera 25, Alt News 10, shipmin.gov.in 10, CSIS 10, niti.gov.in 10.
The registry has no Reddit, Telegram or other social sources yet (pieces 2–4 of the collection work, epic #15).

## News sources (2026-12-14, #67, refs #15)

- One registry: the crawler and discovery now read `config/source_registry.yaml`; `config/scraper/source_registry.json` is gone. The frontier and frontier spider crawl only hosts of enabled registry sources.
- Added 16 news outlets to `docs/source_registry.md` (NEWS): The Hindu, Hindustan Times, The Times of India, India Today, ThePrint, The Wire, Deccan Herald, The Economic Times, Business Standard, BBC News, DW, France 24, The Guardian, The Diplomat, Defense News, Breaking Defense. PIB and Naval News were already listed. Registry: 237 sources.
- Live feed check (`scripts/verify_feeds.py`, 2026-12-14): **18 sources have verified feeds** in `rss_urls`: Al Jazeera, Indian Express, The Hindu, Hindustan Times, Times of India (India), India Today (India), Deccan Herald, Economic Times (Defence), Business Standard, France 24, The Guardian (International), The Diplomat, Defense News, Breaking Defense, CSIS, Alt News, PIB, Naval News. The importer keeps them across rebuilds (checked live).
- No verified feed yet (kept as sources, crawled via sitemap/GDELT only): NDTV, Scroll, The Wire (feed URLs answer non-feed pages); ThePrint (HTTP 403); BBC (feed on `feeds.bbci.co.uk`, outside its allowed domains); DW (feed on `rss.dw.com`; the hardened client only allows exact listed hosts).
- Discovery dry run (rss + gdelt): 500 RSS candidates from the 18 feeds. Watchlist queries failed locally (no `watchlists` table in this checkout's DB) and were recorded, not fatal. GDELT answered HTTP 429 from this machine; recorded, RSS unaffected. **A live GDELT run with real leads is still owed** — the crawl-vs-lead split is proven by `tests/scraper/test_news_integration.py` against a local GDELT stand-in.
- GDELT hits on unlisted sites become leads in Redis `news_leads` (newest 10,000; repeats ignored for 7 days); those sites are never fetched.

## No demo data by default (2026-12-17, refs #44)

- Startup seeding (`seed_database_if_empty`) and the per-user demo watchlist written by `GET /overview` run only with
  `TRINETRA_DEMO_SEED=true` (default `false`). This closes baseline risk R-10: the seeder no longer adds Kyiv/Warsaw
  locations and fake records to real watchlists. `TRINETRA_AUTO_SEED` is gone.
- Existing demo rows (raw `object_uri` starting `test://`) stay in the database but are excluded from the overview
  (records, counts), incident and lineage views unless the flag is on.
- Tests: `backend/tests/test_no_demo_data.py` (9, including an HTTP-level check that a new analyst's first overview
  writes nothing).

## Worldwide sources schema (2026-12-17, refs #67 #69)

- Alembic `0003_worldwide_sources`: `sources` gains `scope` (`WATCHLIST` default, or `WORLDWIDE`), `registry_id`
  (unique, the YAML id), `poll_interval_s` (600), `next_poll_at`, `consecutive_failures`.
  `collection_jobs.plan_id` and `profile_id` are nullable so worldwide polls need no watchlist plan.
- Downgrade refuses while plan-less jobs exist (they are evidence lineage). Verified on SQLite and PostgreSQL 14.
- Job API: plan-less jobs list with `plan_id: null` for admins and are invisible (404 on dispatch/collect) to others.

## Worldwide collector contract (2026-12-17, refs #67 #68)

- `backend/app/collectors/types.py`: `FeedItem`, `SourceSpec.from_source`, `AdapterResult`, and the failures
  `InvalidFeed`, `RobotsDisallowed`, `RateLimited(retry_after_s)`, `HttpError(status)`.
- `backend/app/collectors/polite.py`: `polite_fetch` wraps the hardened `http_client.fetch`. It reads robots.txt
  first (cached per origin for 24 h; a 4xx robots file allows, a 429/5xx raises `RateLimited` and is not cached) and
  turns 429, or 503 with `Retry-After` (seconds or HTTP-date, default 600 s), into `RateLimited`. No retries and no
  workarounds: the caller backs off.
- `rss.collect_feed(spec, checkpoint, *, fetch=polite_fetch)`: conditional GET, 304 → `not_modified`, an HTML or
  garbage body → `InvalidFeed`. The legacy `rss.collect(feed_url, ...)` dict API is unchanged for existing callers.
- `collectors.registry.ADAPTERS` (`rss` so far); plan validation accepts these names plus `http`/`api`.
- The SSRF allowlist matches exact hostnames: a source must list e.g. `feeds.bbci.co.uk`, not `bbci.co.uk`.
- Tests: `tests/collectors/` (31 offline, real BBC fixture) and `tests/integration/test_rss_contract_live.py`.

## Registry → database sync (2026-12-17, refs #67)

- `python -m scripts.sync_sources` upserts `config/source_registry.yaml` into `sources` by `registry_id`, adopts an
  existing source with the same name, never deletes (removed entries are disabled) and validates the whole file
  first. New optional fields `scope`, `adapter`, `url`, `poll_interval_s`, `options` are documented in
  `config/README.md` and survive `import_source_registry.py` rebuilds. Feed hosts are added to the exact-host
  allowlist only when they sit on an allowed domain.
- The committed registry (237 entries) syncs cleanly into an Alembic-migrated database (test).

## Forum adapters (2026-12-17, refs #68)

- `hackernews` (Algolia `search_by_date`), `lemmy` (`/api/v3/post/list`) and `discourse` (`/latest.json`) on the
  collector contract, sharing `adapters/_json_api.py` (conditional GET, 304, JSON shape errors → `InvalidFeed`).
  Lemmy skips deleted/removed posts; Discourse skips pinned topics; no creator/poster details are kept.
- Fixtures are real responses recorded once and trimmed (`tests/fixtures/feeds/`); live checks in
  `tests/integration/test_forum_adapters_live.py` passed. lemmy.world asks `Crawl-delay: 60` (our default poll is 600 s).

## 50+ verified worldwide sources (2026-12-17, refs #67 #68)

- **62** distinct NEWS/BLOG/FORUM worldwide sources delivered items in a live run on 2026-12-17 (minimum 50):
  46 new `SRC-WW-*` entries (news, blogs, Hacker News, two Lemmy communities, one Discourse forum) plus 17 existing
  verified feeds switched to `scope: WORLDWIDE` (Naval News is class OTHER: polled, not counted).
- Flow: `alembic upgrade head` → `python -m scripts.sync_sources` (283 sources) →
  `python -m scripts.verify_worldwide_sources` (writes git-ignored `artifacts/worldwide_sources_<date>.json`,
  exits 1 below 50). Opt-in live test: `TRINETRA_LIVE_SOURCES=1 pytest tests/integration/test_worldwide_live.py`.
- Candidates that refused were dropped, never worked around: robots.txt (Times of Israel, Balkan Insight,
  lemmy.ml), 403 (War on the Rocks, Atlantic Council), 429 (The Independent), a bot challenge (ReliefWeb),
  TLS/connection resets (CNN, Long War Journal, Buenos Aires Times) and a 404 (UN News feed URL).
- `import_source_registry.py` keeps YAML-only `WORLDWIDE` entries across rebuilds from `docs/source_registry.md`.
- Fix: the RSS adapter raised `AttributeError` on an empty body (feedparser omits `version`); now `InvalidFeed`.

## Gazetteer code (2026-12-17, refs #53)

- `backend/app/geo/gazetteer.py`: `Place`, `Gazetteer.lookup/find_all/countries_in/country`, `load_gazetteer()`.
  Whole words, longest first, proper nouns only (a match must start with a capital), stoplist
  (`geo/data/stoplist.txt`) for cities, case-sensitive short all-caps aliases (US, UK, U.S.), possessive 's ignored.
- `scripts/build_gazetteer.py` builds `geo/data/gazetteer.json.gz` from **hand-downloaded** GeoNames files
  (download.geonames.org robots.txt disallows automated clients, so the script never downloads). Country points are
  the centroid of the largest polygon in `shapes_simplified_low` (`countryInfo.txt` has no coordinates).
  `geo/data/demonyms.tsv` holds TRINETRA's own aliases and demonyms.
- **Pending:** the real `gazetteer.json.gz` + `SOURCE.md` (needs the three GeoNames files) and the NOTICE credit.

## Placer and record placements (2026-12-17, refs #53; plan Task 8)

- `backend/app/geo/placer.py`: pure `place(title, summary, feed_point, gaz) -> Placement`, `PLACER_VERSION =
  "gazetteer-1"`. Rules in order: feed coordinates (EXACT) → all-caps dateline on summary then title ("SRINAGAR,",
  "PORT-AU-PRINCE (AP) –", "KABUL -") → first city in title, then summary → first country (name, alias, demonym) in
  title, then summary, at the country point (precision COUNTRY, method TITLE/SUMMARY) → UNPLACED. Same-name cities:
  one in a country named in the text wins, else the largest. Evidence = span ± 40 chars, ≤ 200.
- Gazetteer: `find_countries(text)` returns spans; a hyphenated word that does not match whole is tried part by part
  ("India-Pakistan", "Israel-Hamas"), while "Port-au-Prince" still matches whole.
- Table `record_placements` (Alembic `0004_record_placements`): append-only, index `(record_id, created_at)`, CHECKs
  for method/precision values, complete and in-range points, and UNPLACED ⇔ no point. Tested on SQLite and Postgres 14.
- **Next:** Task 8b accuracy fixture (needs the real gazetteer and live-collected headlines), Task 9 ingest.

## Feed ingest (2026-12-17, refs #67 #69 #53; plan Task 9)

- `backend/app/services/feed_ingest.py`: `ingest(db, job, source, result, *, object_store, gazetteer, now) ->
  IngestSummary`. One raw object per poll (`preserve(..., adapter_type=<ADAPTER>)`), one `FEED_ENTRY` derived
  artefact per item (`canonical_json(item.raw)`), one worldwide `CanonicalRecord` (`record_type="feed_item"`,
  `watchlist_id` NULL), dedup, and a `RecordPlacement`.
- Idempotent per source: `record_id = "FEED-" + sha256(source_id, entry_id)[:40]`, so a re-delivered entry (even with
  an edited title) or an entry whose URL is already stored for the source is skipped.
- `plain_text` = clean title + clean summary (HTML stripped, entities decoded): title-only forum items would
  otherwise all share the empty-text fingerprint. `published_at` more than 1 h in the future is clamped to `now`.
- Dedup: candidates only from the same scope (same watchlist, or both worldwide), and empty text never matches.
- `preserve` takes `adapter_type` (default `RSS`) and tolerates plan-less jobs (no profile lookup).

## Worldwide worker (2026-12-17, refs #67 #69; plan Task 10)

- `backend/app/workers/worldwide.py`: `poll_due(db, *, now, fetch, object_store, gazetteer, max_polls=4, hosts, robots,
  stop) -> [PollOutcome]`, `next_delay(source, status, retry_after_s)`, `HostGate`, `run_forever`, `main`.
- Due = enabled, `WORLDWIDE`, contract adapter, `next_poll_at` unset or past. One poll per host per tick, and per host
  no sooner than its robots.txt `Crawl-delay` (`RobotsCache.crawl_delay`). Each poll is a plan-less job; health,
  `consecutive_failures`, checkpoint and `next_poll_at` are always updated; an unexpected error in one source is
  recorded as FAILED and never stops the others.
- Delays: OK/NOT_MODIFIED → interval; FAILED → interval, then from the 5th failure `interval·2^(n−4)` ≤ 21,600 s;
  RATE_LIMITED → max(Retry-After, interval); ROBOTS_BLOCKED → 86,400 s.
- Compose: `worldwide-worker` behind profile `worldwide`; exits 2 with a clear message until the gazetteer is built.

## Orodruin news feeds (2026-12-23, #99)

- 16 of Orodruin's feeds (`orodruin@a8ae009:backend/app/api/news.py` `FEEDS`) added as WORLDWIDE RSS sources, each
  verified live with `scripts/verify_feeds.py` on 2026-12-23: Le Monde, RFI (+ Moyen-Orient, Afrique), France 24 FR
  and AR, Euronews FR, Anadolu Agency, Jerusalem Post, Al Jazeera Arabic, Sky News Arabia, The Hacker News, Dark
  Reading, SecurityWeek, Infosecurity Magazine, GBHackers. Language recorded per source (fr, ar, en).
- Merged, not duplicated: 13 feeds already in the registry (Al Jazeera, BBC World, France 24 EN, DW, Guardian, NYT
  World, Middle East Eye, Arab News, BleepingComputer, Krebs, The Record; BBC and Guardian Middle East are sections of
  the world feeds already polled). Orodruin lists France 24 (AR) twice.
- Refused: Al-Monitor (HTTP 403) and Times of Israel (robots.txt disallows our agent).
- Orodruin's in-request feed fetching is not ported; the worldwide worker collects these feeds.

## GDELT 2.0 events (2026-12-23, #95, ported from Orodruin)

- Adapter `gdelt` (`backend/app/collectors/adapters/gdelt.py`): polls `lastupdate.txt` every 900 s, downloads the
  listed export ZIP through the polite hardened fetch (robots.txt, 10 MB cap), checks its MD5 against the listing,
  refuses archives over 100 MB uncompressed, and parses the 61-column TSV. One item per article (`SOURCEURL`), placed
  at the ActionGeo point of its most-mentioned event (`FEED_COORDINATES`; precision CITY for city types 3/4, COUNTRY for
  country and first-order region types 1/2/5). The export slice is the raw evidence; each article a record and pin.
- Every event and its actors are stored in `gdelt_events` / `gdelt_actors` (Alembic `0006_gdelt_events`), keyed by
  GLOBALEVENTID, so a slice ingested twice adds nothing. `GET /api/v1/gdelt/events` lists them with CAMEO labels.
- `gdelt.backfill(spec, hours)` walks back 15 minutes per slice and records failed slices instead of stopping.
- Registry: `SRC-WW-GDELT-EVENTS` (`PUBLIC_DATABASE`, so it does not count toward the 50 news/blog/forum sources).
- Recorded slice `tests/fixtures/gdelt/20261223064500.export.CSV.zip`: 912 events, 161 articles, 151 actors.

## Hazard layers (2026-12-23, #96, ported from Orodruin)

- Four worldwide `ALERT` sources, ported from Orodruin `a8ae009` (`api/quakes.py`, `ingest/gdacs.py`, `api/eonet.py`,
  `ingest/firms.py`). They replace the GDACS and USGS adapters planned in the live news map plan (Tasks 6/6b).
  - `usgs`: the M2.5+ past-day GeoJSON, every 5 min. One record per quake at its epicentre (EXACT); the magnitude,
    depth and PAGER alert are in the summary.
  - `gdacs`: the EVENTS4APP JSON, every 10 min. One record per episode (`{type}{event}-{episode}`), so a raised alert
    is new evidence. Green/Orange/Red is in the title. Dates are UTC.
  - `eonet`: open events, every 30 min. One record per position (`{id}@{date}`): a storm that moves gets a new pin.
    Points are EXACT; polygon centres are CITY. The URL carries `#{id}@{date}` because sources are shared.
  - `firms`: VIIRS NOAA-20, world, past day, every hour. Needs `FIRMS_MAP_KEY`. Without it `due_sources` skips the
    source: no job, no request, no failure. The key fills `{MAP_KEY}` per request and is redacted from the evidence's
    URLs, the redirect chain and error messages.
- FIRMS detections are not records (tens of thousands a day). The CSV is kept as evidence. Each detection is a row of
  `fire_detections` (Alembic `0007_fire_detections`) with its `evidence_id`, keyed so a re-polled day adds nothing. Rows
  are pruned 14 days before the newest detection. `GET /api/v1/hazards/fires` lists them.
- Recorded fixtures: `tests/fixtures/hazards/` (see its README). Suomi-NPP's keyless file was empty on 2026-12-23,
  which is why the source uses NOAA-20.
- `/news/map` now also accepts `source_class=PUBLIC_DATABASE` (GDELT).

## Hotspots and the alert feed (2026-12-23, #102, ported from Orodruin)

- `GET /api/v1/hotspots`: ported from `api/hotspots.py`. The formula `hotspots-v1` is documented in the service:
  - Events are weighted by quad class (5 / 2 / 1 / 0.6), times `1 + min(mentions, 30) / 30`, in cells of `cell`
    degrees.
  - Fires add `0.3 + min(frp, 100) / 100`, only to cells that already have events.
  - Ties are ordered by latitude, then longitude.
- `GET /api/v1/alerts`: ported from `api/alerts.py`.
  - What it lists: GDELT material conflicts (severity 5/4/3 by mentions), GDACS and USGS records at red (5) or orange
    (4), and FIRMS fires of 100 MW or more (3).
  - Order and paging: by severity, newest first, then kind and id; paged with `offset` (at most 1000).
  - Visibility is filtered in SQL, and only http(s) links are returned.
  - Orodruin's emergency-aircraft alerts wait for #97.
- `FeedItem.alert_level` (GDACS level, USGS PAGER) is stored in `processing_quality.alert_level`.
- Overview (#44): `AlertTicker` (ported from `NewsTicker.jsx`; typed, links only through `safeExternalUrl`, #77) and
  `HotspotsPanel`. The web proxy forwards `alerts` and `hotspots`. The frontend `tsconfig` allows `.ts` import paths,
  so `lib/` modules can import each other under both Node's test runner and Next.

