# Live worldwide news map — design

- **Date:** 2026-12-17
- **Status:** Draft for product-owner approval
- **Related:** #67 (registry and fetch contract), #68 (collection adapters), #69 (scheduler and source health), #53
  (location provenance), PR #91 (verified feeds, GDELT leads; must merge first). Epic #15.

## 1. Intent

The overview map should show **what is happening now, from real public reporting**, instead of demo data. Every
signed-in user opens the overview and sees current news, blog and forum items from at least 50 working free sources,
plus official disaster alerts, each pinned at the place the item is about.

Today the map shows watchlist locations, plus a pin only when a headline names one of 24 hard-coded cities
(`CITY_COORDS` in `backend/app/main.py`, fed from the offline audit report). In the last live run only 17 RSS feeds
answered with entries (PR #91 baseline).

## 2. Goals

1. **At least 50 distinct sources that deliver items in a live run.** The mix is news sites, blogs and public forums. A
   source counts only if its feed or API answered 2xx with at least one entry in the most recent run.
2. **Continuous collection.** Every enabled worldwide source is polled on its own interval (default 10 minutes; the
   floor is the source's rate limit). New items reach the map within one interval.
3. **Every item gets a location or is explicitly unplaced.** Items are placed by place-name matching against GeoNames,
   or by the coordinates their source supplies. Each placement records how it was found.
4. **Exact incident points from official alert feeds:** GDACS (global disasters) and USGS (earthquakes).
5. **A worldwide news layer on the overview map**, visible to every signed-in user (ADMIN, ANALYST, VIEWER).

## 3. Non-goals

- Reddit. New API access closed on 2026-10-31 and subreddit RSS ended on 2026-11-13. The project does not work around
  access blocks.
- Named-entity recognition, language models or machine-learned geocoding (CONTRIBUTING §1). Place matching here is a
  deterministic dictionary lookup.
- Social media (X, Facebook, Telegram channels beyond what exists), paid APIs, or APIs that need a commercial agreement.
- Fetching full article pages for the map. Titles, summaries and feed metadata are enough. Full-page collection stays
  with the existing watchlist jobs.
- Self-hosted map tiles (#53).

## 4. Anti-goals (a failure even if it "works")

- Any synthetic, seeded or sample item reaching the product map or tables. The spike seed (`spikes/desktop-runtime/seed`)
  never runs outside the spike.
- An approximate pin shown as if it were a verified incident location.
- Collection that ignores robots.txt, rate limits, HTTP 429/403 or `Retry-After`, or that retries a blocked source in a
  tight loop.
- Deleting or overwriting raw objects, canonical records or provenance to "clean up" placements. A better placement is
  a new placement row; the old one stays.
- Worldwide items leaking watchlist-scoped records: the visibility change applies only to worldwide public items.

- **No demo data by default** *(added 2026-12-17)*. The backend seeds demo sources and records at startup
  (`seed_database_if_empty` in `main.py` lifespan) and a demo watchlist for every user who has none
  (`_visible_watchlists` in `services/overview.py`). Both are switched off unless `TRINETRA_DEMO_SEED=true`. Existing
  demo rows (raw `object_uri` starting `test://`) are excluded from product views, not deleted.

## 5. Constraints

- **Project rules (CONTRIBUTING):** backend code in `backend/app/`; outbound HTTP only through
  `backend/app/security/http_client.py` (SSRF checks, timeouts, size caps, redirect validation); schema changes in
  `models.py` **and** a new Alembic revision; list endpoints paginated, bounded, and visibility-filtered before `LIMIT`;
  default tests offline and deterministic; live checks under `tests/integration/`, skipped without network; no secrets.
- **Source registry:** `config/source_registry.yaml` is the single registry (PR #91). Feeds enter it only after
  `scripts/verify_feeds.py` accepts them.
- **Evidence model:** every fetch is preserved as a raw object with provenance (`preserve()` in
  `backend/app/services/evidence_service.py`), and every item becomes a canonical record linked to it (§7.7). Worldwide
  records have `watchlist_id = NULL`. Today nothing in `backend/app` turns feed entries into canonical records, and
  `preserve()` hard-codes `adapter_type="RSS"`; both change here.
- **Licences and attribution:** GeoNames is CC BY 4.0, so the UI credits "Place names: GeoNames (geonames.org)".
  GDACS and USGS data are public, and each item links to its source page.
- **Rate limits** (from provider documentation, to be re-checked when each adapter is written): GDELT DOC ~1 request /
  5 s; Hacker News Firebase API has no stated limit, so poll ≤ 1 request/s; Lemmy and Discourse limits are
  per-instance, so honour 429 and `Retry-After`; USGS and GDACS feeds update every 1–5 minutes, so poll ≤ every 5
  minutes.

## 6. Approaches considered

| | Approach | Trade-off | Decision |
|---|---|---|---|
| A | **Place-name matching:** look up place names in title and summary against GeoNames cities (pop. ≥ 15,000, ~30k places) with country names and common aliases. | Offline, free, deterministic, testable. Sometimes wrong (homonyms, passing mentions), so pins are marked approximate. | **Chosen** |
| B | **Sources with native coordinates:** GDACS GeoRSS, USGS GeoJSON. | Exact points, but only disasters and earthquakes, not news or blogs. GDELT GEO API was considered and dropped: uncertain availability, 7-day window. | **Chosen, alongside A** |
| C | NER model + geocoder (e.g. spaCy + gazetteer) | Most accurate, but a heavy model dependency, and CONTRIBUTING requires a design issue for NER. | Rejected for now; may revisit after measuring A's error rate |

The product owner chose **A + B**.

## 7. Design

### 7.1 Sources (goal 1)

Four source kinds, all entries in `config/source_registry.yaml` with `scope: WORLDWIDE`:

| Kind | `source_class` | Adapter | Notes |
|---|---|---|---|
| News sites | `NEWS` | existing RSS adapter (`collectors/adapters/rss.py`) | From the 237 registry entries, plus new verified outlets. |
| Blogs | `BLOG` | RSS adapter | Analysis and regional blogs with working feeds. |
| Forums | `FORUM` | new adapters: `hackernews`, `lemmy`, `discourse` | Public read endpoints only, no login: HN `topstories` + `item/<id>`; Lemmy `/api/v3/post/list` for named communities on named instances; Discourse `/latest.json` on named public forums. |
| Alert feeds | `ALERT` | new adapters: `gdacs` (GeoRSS), `usgs` (GeoJSON) | Coordinates come from the feed. |

- The first implementation step is a **live verification run** that lists which candidates deliver. The 50-source goal
  is met by the run's report, not by registry entries.
- **What counts toward 50** (my call, from "news, blogs and forums"): distinct `NEWS`, `BLOG` and `FORUM` sources. Each
  Lemmy community, each Discourse forum and Hacker News count once. Government feeds, GDACS and USGS are collected but
  do not count. The live check under `tests/integration/` asserts ≥ 50 delivering sources in its own run; source
  health shows the current count.
- **Registry → database** (my call): the `sources` table gains a `scope` column (`WATCHLIST` default, `WORLDWIDE`) and
  an `adapter` column, in the Alembic revision. A new `scripts/sync_sources.py` upserts registry entries into `sources`
  by stable registry `id`. The registry YAML gains `scope` and `adapter` fields. The worker reads only the database.
- A source that fails 5 consecutive polls is marked unhealthy in `SourceHealth` and backed off (doubling up to 6 h).
  It stays in the registry and shows in source health.

### 7.2 Continuous collection (goal 2)

- A **worldwide collection worker** (`backend/app/workers/worldwide.py`, run as
  `python -m backend.app.workers.worldwide`) loops over enabled `WORLDWIDE` sources whose `next_poll_at` has passed. It
  calls the source's adapter, preserves results through `preserve()`, places new items (§7.3), and schedules the next
  poll.
- These polls are not tied to a watchlist plan. The builder decides whether they reuse `CollectionJob` with a nullable
  plan, or get a dedicated job type. Either way, each poll leaves an auditable job row (source, start, end, status, item
  count, error).
- Conditional requests (ETag / Last-Modified) and per-source checkpoints reuse `checkpoint_service`. A `304` stores
  nothing new. An entry already stored for the same source (same entry id or canonical URL) is skipped.
- **Dedup** (my call): keep the existing model (`dedup_pipeline.process`). Two records with identical raw bytes or
  identical normalised text (for example syndicated wire copy) are grouped in a `DuplicateCluster`. *(Amended: the
  existing pipeline clusters by hash, not by canonical URL.)* The map shows **one pin per cluster** (the representative record) and lists the
  other sources in the popup. Worldwide records are **never clustered with watchlist-scoped records**, so neither
  scope leaks into the other.
- **Relation to PR #91's stack** (my call): the backend worker takes over feed **polling** for `WORLDWIDE` sources.
  CONTRIBUTING marks `backend/app` as active and `services/ingestion` as optional. PR #91's GDELT discovery and Scrapy
  crawling stay in `services/ingestion` unchanged; GDELT leads are not fed to this worker in this design. No feed is
  polled by both.
- The worker is a separate process, and Docker Compose gains a `worldwide-worker` service. It runs one poll at a time
  per host, with at most 4 polls in flight overall.

### 7.3 Placement (goals 3 and 4)

A new table, **`record_placements`** (Alembic revision), holds many placements per record. The map uses the newest one.

| Column | Meaning |
|---|---|
| `record_id` | FK to `canonical_records` |
| `latitude`, `longitude` | WGS84 |
| `place_name`, `country_code`, `geonames_id` | What was matched (`geonames_id` null for feed coordinates) |
| `method` | `FEED_COORDINATES` \| `DATELINE` \| `TITLE` \| `SUMMARY` \| `UNPLACED` |
| `precision` | `EXACT` (feed coordinates) \| `CITY` \| `COUNTRY` |
| `evidence` | The matched text span, ≤ 200 chars |
| `placer_version` | e.g. `gazetteer-1`, so placements can be redone and compared |
| `created_at` | — |

**Placer rules** (`backend/app/geo/placer.py`, pure function `place(title, summary, feed_point) -> Placement`):

1. If the source supplied coordinates → `FEED_COORDINATES`, `EXACT`.
2. Else, if the text begins with a dateline (`CITY, Mon DD` / `CITY (Agency) –`) → that city, `DATELINE`.
3. Else, the first gazetteer match in the title, then the summary → `TITLE` / `SUMMARY`, `CITY`.
4. Else, a country name or demonym → the country centroid, `COUNTRY`.
5. Else → `UNPLACED`. The item is listed but not pinned.

Matching details:

- Case-insensitive, whole words; multi-word names first ("New Delhi" before "Delhi").
- Ignore a stoplist of homonyms that are common words ("Nice", "Mobile", "Reading", "Split", "Bath", "Male", …).
- Among same-name cities, prefer one in a country also named in the text; otherwise the largest population.
- Alternate names are limited to English plus the official ASCII name.

**Gazetteer data:**

- Built by `scripts/build_gazetteer.py` from GeoNames `cities15000.zip` and `countryInfo.txt`, into
  `backend/app/geo/data/gazetteer.json.gz`, checked in (expected size ~1–2 MB).
- It is re-buildable. The build script records the download date and file hash.
- No network access at runtime.

**Accuracy gate:** a hand-labelled fixture of ≥ 200 real headlines (`tests/fixtures/placement/`, collected from the
live run and labelled by hand) must place the correct city or country for ≥ 80% of the placeable headlines. A headline
is *placeable* when the labeller can name a city or country it is about from the headline and summary alone. Below
80%, PR 3 still merges (placements are stored and auditable), but the map layer (PR 6) is held and the result comes
back to the product owner. Labelling: see §11.

### 7.4 Visibility (goal 5)

- The rule: a record with `watchlist_id IS NULL` whose source has `scope = WORLDWIDE` is visible to every
  authenticated user. It applies **everywhere records are read**: `ensure_record_access`, the records list,
  `_record_filter` / `_raw_filter` in `services/overview.py`, duplicate clusters, and the raw objects and provenance
  behind worldwide records (public feed snapshots). Each SQL filter gains the same `OR` clause, applied before `LIMIT`.
- Visibility follows the source's **current** scope (my call). Flipping a source back to `WATCHLIST` hides its
  unscoped records from non-admins again. Nothing is deleted.
- Other unscoped records stay ADMIN-only. Watchlist-scoped records are unchanged.
- Tests cover all three roles, plus a VIEWER being refused a non-worldwide unscoped record.

### 7.5 API

`GET /api/v1/news/map`, authenticated (any role).

| | Detail |
|---|---|
| Query | `since` (ISO time, default now − 24 h, max 7 days), `bbox` (optional `w,s,e,n`), `source_class` (optional, repeatable), `limit` (1–2,000, default 1,000), `cursor` |
| Returns | `items[]`: `record_id`, `title`, `source`, `source_class`, `url`, `published`, `latitude`, `longitude`, `place_name`, `method`, `precision`, `evidence` |
| Also returns | `next_cursor`, `unplaced_count` |
| Ordering | Newest first. Filtered to visible records before the limit. |

The existing `/source-audit/map` and `CITY_COORDS` are removed once the new layer ships. They read an offline audit
file, not live data.

The endpoint is pinned in the `/api/v1` OpenAPI snapshot (#41).

### 7.6 Map (goal 5)

- A new **"Live news"** layer on the overview map, on by default. Pins are clustered, using the Leaflet clustering
  approach chosen by the builder (no new dependency without justification; plain grid clustering is acceptable).
- Marker styles by precision:

  ```text
  ● solid    EXACT   (GDACS / USGS)
  ◎ ring     CITY    (approximate)
  ○ hollow   COUNTRY (approximate, at country centroid)
  ```

- Popup: the title (a link, `http(s)` only, #77), the source, the published time, "Located from: dateline 'SRINAGAR'"
  (method plus evidence), and an "Approximate location" tag unless the placement is EXACT.
- Filter chips by source class (News, Blogs, Forums, Alerts) and time window (1 h, 6 h, 24 h, 7 d).
- The layer refreshes every 60 s while the page is visible.
- An "N items not placed" counter opens a list of unplaced items.
- Footer credit: "Place names: GeoNames (CC BY 4.0)".

### 7.7 Evidence and storage per item

- Each fetch stores one **feed snapshot** raw object, as now, with `adapter_type` set to the real adapter.
- Each new entry is stored as **its own object**: the entry serialized as canonical JSON (sorted keys, UTF-8), saved as
  a `DerivedArtefact` (`kind = FEED_ENTRY`) of the snapshot raw object (issue #45 lineage). *(Amended 2026-12-17: a
  derived artefact always hangs off a raw object, so the entry is a derived artefact rather than a second raw object.)*
  The entry's canonical record carries the artefact's SHA-256, so each record has a distinct hash, and exact-raw dedup
  no longer marks every item of one fetch as a duplicate.
- **Retention** (my call): unlimited, as for all evidence; nothing is deleted. Volume stays bounded because:
  - a `304` or an unchanged snapshot hash stores nothing new (the object store is content-addressed);
  - already-seen entries are skipped.
- Expected growth: a few thousand entry objects a day of a few KB each. `PROJECT_STATE.md` records the measured
  figure after a week. Archival rules belong to #60.

## 8. Testing (TDD; unit tests offline, integration tests against local servers)

- **Unit:**
  - placer rules and every tie-break;
  - the homonym stoplist;
  - gazetteer loading;
  - each adapter's parser, using recorded fixtures of real responses (HN, Lemmy, Discourse, GDACS GeoRSS, USGS
    GeoJSON);
  - backoff schedule;
  - visibility rule;
  - endpoint validation (limit bounds, bad `bbox`, `since` > 7 days → 422).
- **Integration (default run, offline):**
  - the worker runs against local HTTP servers serving the fixtures;
  - it collects, preserves, dedups and places, and the endpoint then returns the pins;
  - a 429 with `Retry-After` is honoured;
  - a robots-disallowed source is skipped.

  This follows the pattern of `tests/scraper/test_news_integration.py` from PR #91.
- **Live (`tests/integration/`, skipped without network):** one real poll per adapter kind; the verification run
  reports ≥ 50 delivering sources.
- **Migration:** upgrade and downgrade of the `record_placements` revision on a fresh DB and on a DB with existing
  records.
- **Frontend:** `node --test` for marker-style and popup text helpers; `npm run lint` and `npm run build`.

## 9. Delivery

Each item is a separate PR to `dev`, in order:

1. PR #91 merges (prerequisite).
2. Sources: forum and alert adapters, registry entries, live verification report (≥ 50).
3. Gazetteer, placer, `record_placements` migration, accuracy fixture.
4. Worldwide worker, scheduling, backoff, Compose service.
5. Visibility rule, `/news/map` endpoint, removal of `/source-audit/map`.
6. Map layer.

Docs updated in the same PRs: `README.md` (worker, attribution), `PROJECT_STATE.md` (source count, placement
accuracy), `docs/source_registry.md`.

## 10. Left to the builder

- `CollectionJob` with nullable plan vs. a dedicated job type (§7.2).
- Clustering implementation (§7.6).
- The exact list of blogs, forums, Lemmy communities and Discourse instances, chosen from what verifies live.
- Poll intervals per source within the limits in §5.

## 11. Accuracy-gate labelling (decided)

- The builder labels all ≥ 200 headlines before running the placer on them, and commits the labels first, in their own
  commit.
- The product owner then spot-checks a random 50, drawn with a recorded seed. Disagreements are corrected, and the
  spot-check error rate is reported next to the gate result.
- If the product owner disagrees with more than 5 of the 50, all labels are re-reviewed before the gate counts.
