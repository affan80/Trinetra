# Live worldwide news map Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace demo data with real news, blog, forum and alert items from ≥ 50 free sources, collected continuously,
placed by GeoNames matching (or feed coordinates), and shown on the overview map to every signed-in user.

**Architecture:**
- A backend worker polls `WORLDWIDE` sources through small adapters behind one polite fetch helper. It preserves each
  fetch as evidence and each item as a `FEED_ENTRY` derived artefact plus an unscoped canonical record. It runs the
  existing dedup and stores a placement.
- A read endpoint serves placed cluster representatives, and a Leaflet layer draws them.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, feedparser, httpx (via `security/http_client.py`),
pytest; Next.js 16 pages router, Leaflet, `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-17-live-news-map-design.md`

> **Note (2026-12-17):** Orodruin integration (#93) changes two tasks. Task 6 (GDACS/USGS adapters) is delivered by #96 instead, and GDELT event points from #95 join the map as `FEED_COORDINATES`. Do not build Task 6 separately.

## Global Constraints

- Every PR targets `dev`, squash-merged, Conventional Commit title; `Refs #67 #68 #69 #53` (not `Closes`) unless a PR fully meets an issue.
- Outbound HTTP only via `backend/app/security/http_client.fetch` (wrapped by `collectors/polite.py`); no direct `httpx`/`requests` in adapters.
- Schema changes in `backend/app/db/models.py` **and** an Alembic revision; downgrade must work.
- Default tests offline and deterministic. Live checks only under `tests/integration/`, skipped without network.
- No synthetic data in product paths; demo seed only with `TRINETRA_DEMO_SEED=true`.
- Never delete raw objects, records, provenance or placements; a better placement is a new row.
- Honour robots.txt, HTTP 429/403 and `Retry-After`. Poll interval default 600 s. Backoff starts after 5 consecutive failures, doubling, cap 21,600 s.
- Rate limits: Hacker News (Algolia) ≤ 1 req/s; GDACS/USGS no more often than every 300 s; Lemmy/Discourse per instance, honour 429.
- Visibility rule: `watchlist_id IS NULL` **and** source `scope = 'WORLDWIDE'` → visible to every authenticated user. Applied before `LIMIT`.
- `/news/map`: `since` default now − 24 h, max 7 days; `limit` 1–2,000, default 1,000; newest first.
- Placement: `placer_version = "gazetteer-1"`; `evidence` ≤ 200 chars; GeoNames `cities15000` + `countryInfo.txt`; credit "Place names: GeoNames (CC BY 4.0)".
- Accuracy gate: ≥ 80% correct over placeable headlines in a ≥ 200-headline fixture. If below, the map layer (Task 13) is held.
- 50-source count: distinct delivering `NEWS` + `BLOG` + `FORUM` sources only.

## Review Focus

1. **Titles and summaries containing HTML or entities** (`<p>`, `&amp;`, `&#8217;`): the stored `plain_text` and the placer must see clean text, and the popup must not render markup. Pinned in Task 9 (`test_ingest_strips_html`).
2. **A source answering 200 with an HTML error or login page instead of a feed:** the poll is a failure, no records are created, and health is updated. Pinned in Task 4 (`test_rss_html_page_is_invalid`) and Task 10 (`test_invalid_feed_counts_as_failure`).
3. **The same entry seen again in a later poll with an edited title:** no second record and no second pin. Pinned in Task 9 (`test_ingest_skips_seen_entry_even_if_title_changed`).
4. **Missing, unparseable or future publish dates:** `published_at` is `None`, or clamped to `retrieved_at` if more than 1 h in the future, and ordering falls back to `retrieved_at`. Pinned in Task 9 (`test_ingest_date_edge_cases`) and Task 12 (`test_news_map_orders_by_effective_time`).
5. **Headlines naming several places, or only countries** ("Delhi police arrest man from Mumbai", "India–Pakistan talks"): the result is deterministic (the first title match wins; a country-only text gives the first country's centroid). Pinned in Task 8 (`test_first_title_match_wins`, `test_country_only`).

---

## PR 0 — prerequisite

### Task 0: Merge PR #91

- [ ] **Step 1:** `gh pr checks 91` and `gh pr view 91 --json mergeable` → mergeable, no failing checks.
- [ ] **Step 2:** In a worktree of `fix/89-collection-baseline`, run `PYTHONPATH=. python -m pytest -q` → all pass.
- [ ] **Step 3:** `gh pr merge 91 --squash --delete-branch`. Then `git fetch` and branch every later PR from the new `origin/dev`.

## PR 1 — no demo data (`fix/no-demo-seed`)

### Task 1: Demo seeding is opt-in and demo rows are hidden

**Files:**
- Modify: `backend/app/main.py` (lifespan), `backend/app/services/overview.py` (`_visible_watchlists`, record queries)
- Modify: `backend/tests/test_seeder.py`
- Test: `backend/tests/test_no_demo_data.py`

**Interfaces:**
- Produces: `demo_seed_enabled() -> bool` in `backend/app/db/seed.py` (reads `TRINETRA_DEMO_SEED`, default `false`); `DEMO_URI_PREFIX = "test://"`.

- [ ] **Step 1: Write failing tests** in `backend/tests/test_no_demo_data.py`:
  - `test_startup_does_not_seed_by_default`: run the app lifespan with `TESTING` unset and `TRINETRA_DEMO_SEED` unset on an empty SQLite DB → `sources`, `canonical_records` and `watchlists` are all empty.
  - `test_startup_seeds_when_opted_in`: with `TRINETRA_DEMO_SEED=true` → at least 1 source.
  - `test_overview_does_not_create_watchlist_for_new_user`: `build_overview(db, new_analyst)` → the `watchlists` table is still empty.
  - `test_demo_records_hidden_from_overview`: insert a record whose raw object has `object_uri="test://x"` in a watchlist the user owns → `build_overview(...)["records"]` excludes it; the row still exists in the DB.
- [ ] **Step 2:** `PYTHONPATH=. python -m pytest backend/tests/test_no_demo_data.py -q` → 4 FAIL.
- [ ] **Step 3: Implement.**
  - Gate both seed calls with `demo_seed_enabled()`.
  - In `services/overview.py`, exclude records whose evidence raw object `object_uri` starts with `DEMO_URI_PREFIX`, in the overview, incident and lineage builders.
  - Update `test_seeder.py` to set `TRINETRA_DEMO_SEED=true` via `monkeypatch`.
- [ ] **Step 4:** Full suite `PYTHONPATH=. python -m pytest -q` → all pass.
- [ ] **Step 5:** Add `TRINETRA_DEMO_SEED` to `.env.example` and `README.md`, then commit `fix(backend): no demo data unless TRINETRA_DEMO_SEED=true`. Open the PR.

## PR 2 — worldwide sources (`feat/worldwide-sources`)

### Task 2: Schema for worldwide sources and plan-less jobs

**Files:**
- Modify: `backend/app/db/models.py`
- Create: `backend/alembic/versions/0003_worldwide_sources.py`
- Test: `backend/tests/test_migrations.py` (extend)

**Interfaces:**
- Produces:
  - `Source.scope: str` (`"WATCHLIST"` default, `"WORLDWIDE"`);
  - `Source.registry_id: str | None` (unique);
  - `Source.poll_interval_s: int` (default 600);
  - `Source.next_poll_at: datetime | None`;
  - `Source.consecutive_failures: int` (default 0);
  - `Source.config: dict` already exists and holds the adapter `url` and options.
  - `CollectionJob.plan_id` and `CollectionJob.profile_id` become nullable.
  - Revision id `"0003_worldwide_sources"`, down `"0002_derived_artefacts"`.

- [ ] **Step 1: Write failing tests:**
  - `test_0003_upgrade_downgrade`: on a fresh DB, upgrade to head and downgrade to `0002_derived_artefacts`, with no error. After the upgrade, `sources` has columns `scope, registry_id, poll_interval_s, next_poll_at, consecutive_failures`.
  - `test_0003_existing_sources_default_watchlist`: a row inserted at 0002 reads `scope == "WATCHLIST"` after the upgrade.
  - `test_job_without_plan`: a `CollectionJob(plan_id=None, profile_id=None, ...)` commits.
- [ ] **Step 2:** Run `PYTHONPATH=. python -m pytest backend/tests/test_migrations.py -q` → the new tests FAIL.
- [ ] **Step 3:** Implement the model fields and the revision. Use `batch_alter_table` for the SQLite nullability changes. Downgrade drops the columns and restores NOT NULL; a downgrade with plan-less job rows present raises a clear error and changes nothing.
- [ ] **Step 4:** Run the migration tests and the full suite → pass.
- [ ] **Step 5:** Commit `feat(db): worldwide source fields and plan-less collection jobs`.

### Task 3: Registry fields and database sync

**Files:**
- Modify: `config/source_registry.yaml` (add `scope`, `adapter`, `poll_interval_s` to entries; `scope` defaults to `WATCHLIST`), `docs/source_registry.md`
- Create: `scripts/sync_sources.py`
- Test: `tests/test_sync_sources.py`

**Interfaces:**
- Consumes: Task 2 fields.
- Produces: `sync(db, registry_path: Path) -> SyncReport(created: int, updated: int, unchanged: int)`. It upserts by `registry_id` = YAML `id`. It sets `name`, `source_class`, `adapter_name` (= YAML `adapter`, default `rss`), `allowed_domains`, `enabled`, `scope`, `poll_interval_s` and `config` (`{"url": <first rss_url or api url>, ...adapter options}`). It never deletes; a source missing from the YAML gets `enabled=False`.

- [ ] **Step 1: Write failing tests:**
  - `test_sync_creates_then_is_idempotent`: two runs → `(n, 0, 0)` then `(0, 0, n)`.
  - `test_sync_updates_changed_scope`.
  - `test_sync_disables_removed_entry_without_deleting`.
  - `test_sync_rejects_unknown_adapter`: raises `ValueError` naming the entry id.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement. The valid adapters are the keys of `collectors.registry.ADAPTERS` (Task 4). CLI: `python -m scripts.sync_sources [--registry PATH]`.
- [ ] **Step 4:** Run → pass.
- [ ] **Step 5:** Commit `feat(registry): scope and adapter fields, sync registry into sources`.

### Task 4: Adapter contract, polite fetch, RSS adapter

**Files:**
- Create: `backend/app/collectors/types.py`, `backend/app/collectors/polite.py`, `backend/app/collectors/registry.py`
- Modify: `backend/app/collectors/adapters/rss.py`, `backend/app/services/adapter_registry.py` (names come from `collectors.registry.ADAPTERS`)
- Test: `tests/collectors/test_polite.py`, `tests/collectors/test_rss_adapter.py`, `tests/fixtures/feeds/` (real samples, trimmed)

**Interfaces:**
- Produces:
  - `@dataclass FeedItem(entry_id: str, title: str, url: str | None, published: datetime | None, summary: str, author: str | None, point: tuple[float, float] | None, raw: dict)`. `point` is `(lat, lon)`.
  - `@dataclass SourceSpec(name: str, adapter: str, url: str, allowed_domains: list[str], options: dict)`, with `SourceSpec.from_source(source: Source)`.
  - `@dataclass AdapterResult(fetch: FetchResult | None, items: list[FeedItem], checkpoint_before: dict, checkpoint_after: dict, not_modified: bool)`.
  - Every adapter is `collect(spec: SourceSpec, checkpoint: dict | None, *, fetch: Callable = polite_fetch) -> AdapterResult`. It raises `InvalidFeed(reason)` for a non-feed body.
  - `polite_fetch(url: str, allowed_domains: list[str], *, headers: dict | None = None, fetch: Callable = http_client.fetch) -> FetchResult` checks robots.txt (cached per host for 24 h, fetched with the same `fetch`). It raises `RobotsDisallowed`, `RateLimited(retry_after_s: int)` on 429 or 503 with `Retry-After` (default 600), and `HttpError(status)` for other ≥ 400. A 304 is returned as-is.
  - `ADAPTERS: dict[str, Callable]` with keys `rss`, `hackernews`, `lemmy`, `discourse`, `gdacs`, `usgs`.

- [ ] **Step 1: Write failing tests.** Use stub `fetch` callables returning `FetchResult`:
  - `test_robots_disallow_raises`
  - `test_robots_fetched_once_per_host`
  - `test_429_retry_after_seconds`
  - `test_429_retry_after_http_date`
  - `test_403_is_http_error`
  - `test_304_not_modified`: the adapter returns `not_modified=True` and no items
  - `test_rss_parses_fixture`
  - `test_rss_html_page_is_invalid`: an HTML 200 page raises `InvalidFeed`
  - `test_rss_sends_conditional_headers`
- [ ] **Step 2:** Run `PYTHONPATH=. python -m pytest tests/collectors -q` → FAIL.
- [ ] **Step 3:** Implement. RSS reuses feedparser. `entry_id = id or link`. `published` is parsed from `published_parsed` or `updated_parsed` as UTC; otherwise `None`.
- [ ] **Step 4:** Run the tests and `tests/test_layer3.py` → pass.
- [ ] **Step 5:** Commit `feat(collectors): adapter contract, polite fetch with robots and Retry-After`.

### Task 5: Forum adapters — Hacker News, Lemmy, Discourse

**Files:**
- Create: `backend/app/collectors/adapters/{hackernews,lemmy,discourse}.py`
- Test: `tests/collectors/test_forum_adapters.py`, fixtures `tests/fixtures/feeds/{hn_search.json,lemmy_posts.json,discourse_latest.json}` (recorded once from the live endpoints, trimmed to ≤ 5 items)

**Interfaces:**
- Consumes: Task 4 contract.
- Endpoints (`spec.url`):

  | Adapter | `spec.url` | Items |
  |---|---|---|
  | hackernews | `https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=50` | `hits[]`: `entry_id=objectID`, `title`, `url` (or `https://news.ycombinator.com/item?id=<id>`), `published=created_at_i` |
  | lemmy | `https://<instance>/api/v3/post/list?community_name=<c>&sort=New&limit=50` | `posts[].post`: `entry_id=ap_id`, `title=name`, `url` (or `ap_id`), `summary=body`, `published` |
  | discourse | `https://<forum>/latest.json` | `topic_list.topics[]`: `entry_id=<forum>/t/<id>`, `title`, `url=<forum>/t/<slug>/<id>`, `summary=excerpt` or `""`, `published=created_at` |

- [ ] **Step 1: Write failing tests:** for each adapter, a `parses_fixture` test (count, and the first item's fields) and an `invalid_json_raises_invalid_feed` test. Plus `test_hn_falls_back_to_item_url` and `test_lemmy_missing_url_uses_ap_id`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → pass.
- [ ] **Step 5:** Commit `feat(collectors): Hacker News, Lemmy and Discourse adapters`.

### Task 6: Alert adapters — GDACS and USGS

**Files:**
- Create: `backend/app/collectors/adapters/{gdacs,usgs}.py`
- Test: `tests/collectors/test_alert_adapters.py`, fixtures `gdacs_rss.xml`, `usgs_2_5_day.geojson`

**Interfaces:**

| Adapter | `spec.url` | Mapping |
|---|---|---|
| gdacs | `https://www.gdacs.org/xml/rss.xml` | `georss:point` `"lat lon"` → `point` |
| usgs | `https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson` | `features[]`: `entry_id=id`, `title=properties.title`, `url=properties.url`, `published=properties.time` (ms), `point=(coordinates[1], coordinates[0])` |

- [ ] **Step 1: Write failing tests:**
  - `test_gdacs_point_parsed`
  - `test_gdacs_item_without_point_has_none`
  - `test_usgs_lat_lon_order`: the fixture's first feature has coordinates `[lon, lat, depth]`, so assert `point == (lat, lon)`
  - `test_usgs_ms_timestamp_utc`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → pass.
- [ ] **Step 5:** Commit `feat(collectors): GDACS and USGS alert adapters`.

### Task 6b: Register worldwide sources and live verification

**Files:**
- Modify: `config/source_registry.yaml` (new `WORLDWIDE` entries: news, blogs, HN, Lemmy communities, Discourse forums, GDACS, USGS)
- Create: `scripts/verify_worldwide_sources.py`, `tests/integration/test_worldwide_live.py`
- Modify: `.gitignore` (`artifacts/` already ignored; confirm), `PROJECT_STATE.md`

**Interfaces:**
- Produces: `verify(db) -> VerifyReport(rows: list[{registry_id, source_class, adapter, delivered: bool, items: int, error: str | None}], counted: int)`. `counted` is the number of distinct delivering `NEWS`/`BLOG`/`FORUM` sources. The CLI writes `artifacts/worldwide_sources_<UTC date>.json` and exits 1 if `counted < 50`.

- [ ] **Step 1: Write a failing offline test** `tests/test_verify_worldwide.py::test_counted_excludes_alerts_and_government`: stub adapters; 3 NEWS deliver, 1 FORUM fails, GDACS delivers → `counted == 3`.
- [ ] **Step 2:** Run → FAIL. Implement `verify`. Run → pass.
- [ ] **Step 3:** Add candidate entries, only feeds that `scripts/verify_feeds.py` accepts. Run `python -m scripts.sync_sources && python -m scripts.verify_worldwide_sources` live. Iterate until `counted ≥ 50`. Record the count and the date in `PROJECT_STATE.md`.
- [ ] **Step 4:** `tests/integration/test_worldwide_live.py` asserts `counted ≥ 50`. Use the existing `tests/integration` network-skip pattern.
- [ ] **Step 5:** Run the full suite, then commit `feat(sources): 50+ verified worldwide news, blog and forum sources`. Open PR 2 with the live report summary.

## PR 3 — placement (`feat/placement`)

### Task 7: Gazetteer

**Files:**
- Create: `scripts/build_gazetteer.py`, `backend/app/geo/__init__.py`, `backend/app/geo/gazetteer.py`, `backend/app/geo/data/gazetteer.json.gz`, `backend/app/geo/data/stoplist.txt`, `backend/app/geo/data/SOURCE.md` (download date, file hashes, CC BY 4.0 notice)
- Test: `tests/geo/test_gazetteer.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) Place(geonames_id: int | None, name: str, country_code: str, latitude: float, longitude: float, population: int, kind: Literal["CITY", "COUNTRY"])`.
  - `class Gazetteer` with:
    - `lookup(name: str) -> list[Place]` (case-insensitive, sorted by population desc);
    - `find_all(text: str) -> list[tuple[int, int, str]]` (whole-word spans of known names, longest names first, non-overlapping, stoplist excluded, in text order);
    - `countries_in(text: str) -> list[str]` (ISO2 codes in order of appearance; names and demonyms).
  - `load_gazetteer(path: Path = DEFAULT_PATH) -> Gazetteer`, cached.
  - `stoplist.txt` starts with: Nice, Mobile, Reading, Split, Bath, Male, Opportunity, Independence, Liberty, Union, Commerce, Normal, Enterprise, Marina, Florida (city), Of.
  - The build input is GeoNames `cities15000.zip` + `countryInfo.txt`. Names come from `name` and `asciiname` plus English alternate names from the `alternatenames` column, only when they are ASCII.

- [ ] **Step 1: Write failing tests:**
  - `test_lookup_new_delhi`: within 0.1° of 28.61, 77.21, country `IN`.
  - `test_longest_match_first`: "New Delhi police" → one span, "New Delhi".
  - `test_stoplist_word_ignored`: "a nice day in Paris" → only "Paris".
  - `test_countries_and_demonyms`: "Pakistani and Indian officials" → `["PK", "IN"]`.
  - `test_whole_words_only`: "Romeo" does not match "Rome".
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement. Run `python -m scripts.build_gazetteer --out backend/app/geo/data/gazetteer.json.gz` (downloads once, records hashes in `SOURCE.md`). Keep the file under 3 MB.
- [ ] **Step 4:** Run → pass.
- [ ] **Step 5:** Commit `feat(geo): GeoNames gazetteer (CC BY 4.0) and loader`.

### Task 8: Placer and `record_placements`

**Files:**
- Create: `backend/app/geo/placer.py`, `backend/alembic/versions/0004_record_placements.py`
- Modify: `backend/app/db/models.py` (`RecordPlacement`)
- Test: `tests/geo/test_placer.py`, `backend/tests/test_migrations.py`

**Interfaces:**
- Consumes: Task 7.
- Produces:
  - `@dataclass Placement(latitude: float | None, longitude: float | None, place_name: str | None, country_code: str | None, geonames_id: int | None, method: str, precision: str | None, evidence: str, placer_version: str = "gazetteer-1")`.
  - `place(title: str, summary: str, feed_point: tuple[float, float] | None, gaz: Gazetteer) -> Placement`.
  - Model `RecordPlacement`: table `record_placements`, columns per spec §7.3, plus `id`, and an index on `(record_id, created_at)`. Revision `"0004_record_placements"`, down `"0003_worldwide_sources"`.
- Placement rules, in order:
  1. A feed point gives `FEED_COORDINATES`, `EXACT`.
  2. A dateline is `^\s*([A-Z][A-Z .'\-]{1,40}?)\s*(?:,|\(|—|–|-)` on the summary, then the title, where the group is a gazetteer city. It gives `DATELINE`, `CITY`.
  3. The first city span in the title gives `TITLE`, `CITY`; otherwise the first in the summary gives `SUMMARY`, `CITY`.
  4. The first country in the title + summary gives `COUNTRY` (country centroid from `countryInfo`).
  5. Otherwise `UNPLACED`, with lat/lon `None`.
- City tie-break: among `lookup(name)`, prefer a place whose `country_code` is in `countries_in(title + " " + summary)`; otherwise the highest population. `evidence` is the matched span with up to 40 chars of context, cut to 200.

- [ ] **Step 1: Write failing tests:**
  - `test_feed_point_wins`
  - `test_dateline_srinagar`: summary "SRINAGAR, Dec 17 — ..." → Srinagar, `DATELINE`.
  - `test_first_title_match_wins`: "Delhi police arrest man from Mumbai" → Delhi.
  - `test_summary_used_when_title_has_none`
  - `test_country_tiebreak`: "Hyderabad blast, Pakistan police say" → Hyderabad `PK`.
  - `test_population_tiebreak`: "Hyderabad metro" → Hyderabad `IN`.
  - `test_country_only`: "India–Pakistan talks resume" → `IN` centroid, `COUNTRY`.
  - `test_unplaced`
  - `test_evidence_capped_200`
  - `test_0004_upgrade_downgrade`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → pass, plus the full suite.
- [ ] **Step 5:** Commit `feat(geo): deterministic placer and record_placements table`.

### Task 8b: Accuracy fixture and gate

**Files:**
- Create: `scripts/sample_headlines.py`, `scripts/spot_check_sample.py`, `tests/fixtures/placement/headlines.jsonl`, `tests/geo/test_placement_accuracy.py`

**Interfaces:**
- Fixture rows: `{"title", "summary", "source", "placeable": bool, "label_city": str | null, "label_country": str | null}`.
- A placement counts as **correct** if `label_city` is set and the placement's `place_name` matches it (case-insensitive, or within 25 km of the labelled city's gazetteer point). Or, if only `label_country` is set, the placement's `country_code` equals it.

- [ ] **Step 1:** `python -m scripts.sample_headlines --n 220` draws real headlines from the live-collected DB (PR 2 data) across all source classes.
- [ ] **Step 2:** Label all rows by hand **without running the placer**. Commit the labels alone: `test(geo): hand-labelled placement fixture (220 headlines)`.
- [ ] **Step 3:** `python -m scripts.spot_check_sample --seed 20261217 --n 50` prints 50 rows for the product owner. Apply their corrections; if they disagree with more than 5, re-review every label. Commit the corrections.
- [ ] **Step 4:** Write `test_placement_accuracy_at_least_80_percent`: assert accuracy over placeable rows ≥ 0.80 and print the score. Run it.
  - If it fails, tune only the stoplist and the tie-break (no fixture edits after the spot-check), re-run, and record each attempt.
  - If it is still below 0.80, mark the test `xfail(strict=True)` with the score, and **stop before Task 13**. Report to the product owner.
- [ ] **Step 5:** Record the score and the spot-check error rate in `PROJECT_STATE.md`. Commit, then open PR 3.

## PR 4 — continuous collection (`feat/worldwide-worker`)

### Task 9: Ingest items as evidence, records, dedup and placements

**Files:**
- Modify: `backend/app/services/evidence_service.py` (`preserve(..., adapter_type: str = "RSS")`; tolerate `job.profile_id is None`), `backend/app/dedup/services/dedup_pipeline.py` (scope guard)
- Create: `backend/app/services/feed_ingest.py`
- Test: `backend/tests/test_feed_ingest.py`

**Interfaces:**
- Consumes: Tasks 4, 8.
- Produces: `ingest(db, job: CollectionJob, source: Source, result: AdapterResult, *, object_store, gazetteer: Gazetteer, now: datetime) -> IngestSummary(new_records: int, skipped: int, placed: int, unplaced: int)`.
- For each `FeedItem` not yet stored for this `source_id` (match on `processing_quality["entry_id"]`, else `canonical_url`):
  1. `derive(snapshot, canonical_json(item.raw), kind="FEED_ENTRY", processor="feed_ingest", processor_version="1", content_type="application/json")`.
  2. Create a `CanonicalRecord` with `record_type="feed_item"`, `watchlist_id=None`, `sha256` = the artefact's SHA-256, `plain_text` = HTML-stripped and entity-unescaped summary, and `processing_quality={"entry_id": ..., "artefact_id": ...}`.
  3. Call `dedup_pipeline.process`.
  4. Add a `RecordPlacement` from `place(title, plain_text, item.point, gazetteer)`.
- Date rule: `published_at` is `None` if missing; if more than 1 h after `now`, set it to `now`.
- Dedup scope guard: `_exact_candidate` and `_same_url_changed_content` only consider candidates with the same `watchlist_id` (both `NULL`, or equal).

- [ ] **Step 1: Write failing tests:**
  - `test_ingest_creates_record_artefact_placement`
  - `test_ingest_strips_html`: the title `"Blast in <b>Kabul</b> &amp; Herat"` → stored text has no tags or entities, and the placement is Kabul.
  - `test_ingest_skips_seen_entry_even_if_title_changed`
  - `test_ingest_date_edge_cases`
  - `test_each_item_distinct_sha`
  - `test_syndicated_copy_clusters`: two sources, identical summary → one cluster.
  - `test_worldwide_never_clusters_with_watchlist_record`
  - `test_preserve_records_real_adapter_type`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → pass, plus the full suite (the existing dedup and evidence tests must stay green).
- [ ] **Step 5:** Commit `feat(collection): ingest feed items as lineage-linked records with placements`.

### Task 10: Worldwide worker, scheduling and backoff

**Files:**
- Create: `backend/app/workers/__init__.py`, `backend/app/workers/worldwide.py`
- Modify: `docker-compose.yml` (`worldwide-worker` service: same image as the API, command `python -m backend.app.workers.worldwide`), `README.md`
- Test: `backend/tests/test_worldwide_worker.py`, `tests/integration/test_worldwide_worker_local.py` (offline: local HTTP servers serving the fixtures)

**Interfaces:**
- Consumes: Tasks 3, 4, 9.
- Produces:
  - `poll_due(db, *, now: datetime, fetch: Callable, object_store, gazetteer, max_polls: int = 4) -> list[PollOutcome]`.
    - `PollOutcome(source_id, status: Literal["OK", "NOT_MODIFIED", "FAILED", "RATE_LIMITED", "ROBOTS_BLOCKED"], new_records: int, error: str | None, next_poll_at: datetime)`.
    - Due means `enabled` and `scope == "WORLDWIDE"` and (`next_poll_at is None` or `next_poll_at <= now`). At most one poll per host.
    - Each poll creates a `CollectionJob(plan_id=None, profile_id=None, source_id, fingerprint=sha256("worldwide:{source_id}:{now.isoformat()}"), query="", language="", payload={"scope": "WORLDWIDE"})`, which ends `SUCCEEDED` or `FAILED`.
    - It calls `source_health_service.record` and saves the checkpoint via `checkpoint_service.save`.
  - `next_delay(source: Source, status: str, retry_after_s: int | None) -> timedelta`:
    - OK / NOT_MODIFIED → `poll_interval_s`, and failures reset to 0;
    - FAILED → `poll_interval_s` while `consecutive_failures < 5`, else `min(poll_interval_s * 2 ** (consecutive_failures - 4), 21600)`;
    - RATE_LIMITED → `max(retry_after_s, poll_interval_s)`;
    - ROBOTS_BLOCKED → 86,400 s.
  - `run_forever(tick_s: int = 15)` loops `poll_due` with `fetch=polite_fetch`; SIGTERM stops it after the current poll.

- [ ] **Step 1: Write failing unit tests:**
  - `test_next_delay_table`: parametrised over every row above, including the cap at 21,600.
  - `test_only_due_worldwide_sources_polled`
  - `test_one_poll_per_host`
  - `test_invalid_feed_counts_as_failure`: no records, `consecutive_failures` incremented, job `FAILED`.
  - `test_rate_limited_uses_retry_after`
  - `test_robots_blocked_marks_unhealthy`
- [ ] **Step 2: Write a failing integration test** `test_worker_end_to_end_local`:
  - Start a `ThreadingHTTPServer` serving the RSS, HN, USGS fixtures and a `robots.txt`.
  - Use a test-only `fetch` that calls httpx on 127.0.0.1. This is the only SSRF bypass and it lives in `tests/`.
  - Run `poll_due` twice: the first run creates records with placements; the second run (served with `304`) creates nothing new.
  - A source returning `429 Retry-After: 120` gets `next_poll_at = now + 600 s` (the interval exceeds 120 s).
- [ ] **Step 3:** Run → FAIL.
- [ ] **Step 4:** Implement. Run both test files and the full suite → pass. Run `docker compose config -q`.
- [ ] **Step 5:** Commit `feat(worker): continuous worldwide collection with backoff`. Open PR 4.

## PR 5 — visibility and API (`feat/news-map-api`)

### Task 11: Worldwide visibility everywhere records are read

**Files:**
- Create: `backend/app/services/visibility.py`
- Modify: `backend/app/main.py` (`ensure_record_access`, records list, duplicate-cluster and raw/evidence endpoints), `backend/app/services/overview.py` (`_record_filter`, `_raw_filter`)
- Test: `backend/tests/test_worldwide_visibility.py`

**Interfaces:**
- Produces: `worldwide_record_clause()` and `worldwide_raw_clause()`. Each is a SQLAlchemy expression: `watchlist_id IS NULL AND source_id IN (SELECT id FROM sources WHERE scope = 'WORLDWIDE')`. Then:
  - `_record_filter(user)` returns `(or_(CanonicalRecord.watchlist_id.in_(owned), worldwide_record_clause()),)` for non-admins;
  - `_raw_filter` does the same with `RawObject`;
  - `ensure_record_access` allows a worldwide record for any authenticated user.
- Find every read site with `grep -n "_owned_watchlist_ids\|ensure_record_access\|RawObject.watchlist_id\|CanonicalRecord.watchlist_id" backend/app`. Each site either gets the clause or a test showing it is admin-only by design.

- [ ] **Step 1: Write failing tests**, parametrised over the ADMIN, ANALYST and VIEWER roles:
  - `test_worldwide_record_visible`
  - `test_worldwide_raw_visible`
  - `test_watchlist_record_of_other_user_hidden`
  - `test_unscoped_non_worldwide_record_admin_only`
  - `test_scope_flip_hides_again`
  - `test_visibility_applied_before_limit`: 5 hidden + 5 worldwide records, `limit=5` → 5 worldwide returned.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → pass, plus the full suite.
- [ ] **Step 5:** Commit `feat(auth): worldwide public records visible to every signed-in user`.

### Task 12: `GET /api/v1/news/map`, and removal of `/source-audit/map`

**Files:**
- Create: `backend/app/services/news_map.py`
- Modify: `backend/app/main.py` (route; delete `CITY_COORDS` and `source_audit_map`), the OpenAPI snapshot via `python -m scripts.export_openapi`
- Test: `backend/tests/test_news_map.py`

**Interfaces:**
- Consumes: Tasks 8, 9, 11.
- Produces: `news_map(db, user, *, since: datetime, bbox: tuple[float, float, float, float] | None, source_classes: list[str] | None, limit: int, cursor: str | None) -> dict` with keys `items`, `next_cursor`, `unplaced_count`.
  - Item keys are exactly `record_id, title, source, source_class, url, published, latitude, longitude, place_name, method, precision, evidence, other_sources`.
  - `url` passes through `_public_url`.
  - Only cluster representatives, or records in no cluster, are returned. `other_sources` lists the names of the other cluster members' sources.
  - The placement used is the newest `RecordPlacement` per record.
  - Effective time is `coalesce(published_at, retrieved_at)`, descending. The cursor is URL-safe base64 of `effective_time|record_id`.
- Also `placed: bool = True`: with `placed=false` it returns the unplaced items (lat/lon `null`), same paging, for the "items not placed" list.
- Validation (422): `limit` outside 1–2,000; `since` older than 7 days; `bbox` not 4 floats, or with `w >= e` or `s >= n` or values out of range; unknown `source_class`.

- [ ] **Step 1: Write failing tests:**
  - `test_requires_auth`: 401.
  - `test_viewer_sees_worldwide_pins`
  - `test_bbox_filters`
  - `test_validation_422_cases`: parametrised.
  - `test_one_pin_per_cluster_with_other_sources`
  - `test_newest_placement_used`
  - `test_news_map_orders_by_effective_time`
  - `test_cursor_pagination_no_gaps_or_repeats`
  - `test_unplaced_count`
  - `test_non_http_url_dropped`: a `javascript:` URL becomes `None`.
  - `test_source_audit_map_removed`: 404.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement. Regenerate the OpenAPI snapshot.
- [ ] **Step 4:** Run → pass, plus the full suite and `python -m scripts.export_openapi --check`.
- [ ] **Step 5:** Commit `feat(api): live news map endpoint; remove headline city-match map`. Open PR 5.

## PR 6 — map layer (`feat/news-map-layer`)

### Task 13: Live news layer on the overview map

*Held if Task 8b's gate failed.*

**Files:**
- Create: `frontend/lib/newsMap.ts`, `frontend/lib/newsMap.test.mjs`
- Modify: `frontend/lib/api.ts` (`getNewsMap`), `frontend/components/map/LeafletMap.tsx` and `OperationalMap.tsx` (replace the `reports` city-mention layer with `news`), `frontend/components/overview/OverviewWorkspace.tsx` (fetch every 60 s while `document.visibilityState === "visible"`), styles

**Interfaces:**
- Consumes: Task 12 response.
- Produces:
  - `markerStyle(precision: "EXACT" | "CITY" | "COUNTRY") -> {kind: "solid" | "ring" | "hollow"}`.
  - `locatedFrom(method: string, evidence: string, placeName: string | null) -> string`:
    - `DATELINE` → `Located from: dateline "SRINAGAR"`;
    - `TITLE` → `Located from: headline "…"`;
    - `SUMMARY` → `Located from: summary "…"`;
    - `COUNTRY` → `Located from: country mention "…"`;
    - `FEED_COORDINATES` → `Location supplied by source`.
  - `isApproximate(precision) -> boolean` (true unless `EXACT`).
  - `gridCluster(items, zoom: number) -> Array<{lat: number, lon: number, items: Item[]}>`: a pixel grid of 60 px at the given zoom, Web Mercator.
- Fixed copy:
  - tag: `Approximate location`;
  - counter: `{n} items not placed`;
  - footer: `Place names: GeoNames (CC BY 4.0)`;
  - chips: `News`, `Blogs`, `Forums`, `Alerts`, then `1 h`, `6 h`, `24 h`, `7 d`.

- [ ] **Step 1: Write failing tests** in `newsMap.test.mjs`:
  - every `markerStyle` case;
  - every `locatedFrom` case;
  - `isApproximate`;
  - `gridCluster` with two points 10 m apart → 1 cluster at zoom 5, and 2 clusters at zoom 18;
  - `gridCluster([])` → `[]`.
- [ ] **Step 2:** `cd frontend && npm test` → the new tests FAIL.
- [ ] **Step 3:** Implement. Popup links go through `safeExternalUrl` (#77). There is no `innerHTML` with item text; build popup DOM nodes with `textContent`.
- [ ] **Step 4:** `npm test && npm run lint && npm run build` → pass. Take a screenshot of the overview with live data for the PR. Ask before launching a browser.
- [ ] **Step 5:** Commit `feat(frontend): live news layer with precision markers and clustering`. Open PR 6, and update `README.md` and `PROJECT_STATE.md`.
