# News sources: one registry, verified feeds, GDELT leads — design

Date: 2026-12-14. Piece 2 of the collection work (Piece 1: #89, PR #91).
Refs #15, #67. Branch `feat/news-sources`, stacked on `fix/89-collection-baseline`
(the spider `start()` fix is a prerequisite; rebase onto `dev` once #91 merges).

## Intent

Trinetra watches security-relevant news about India (defence, borders, aviation,
maritime, cargo, government). Today it misses most of it. The owner wants news
collected in two ways at once (their choice "C"):

1. **Trusted outlets, fully.** A curated list of news sites; every article from
   their real feeds is collected in full.
2. **GDELT on watchlist topics.** Search the GDELT news index with the keywords of
   active watchlists, to catch stories from outlets that are not on the list.

For GDELT hits from sites **not** on the list, the owner chose "A": keep only
headline, link, site and date as a **lead**, without fetching the site. Full
articles come only from listed sites.

Backend only. Built test-first with integration tests; no test touches the internet.

## What exists today (findings)

- Two registries. `config/source_registry.yaml` (221 sources, used by the backend
  and the source check) and `config/scraper/source_registry.json` (6 entries, used
  by the crawler and discovery). The crawler never sees the 221. #67 already names
  this: "Generate the scraper policy from the canonical registry."
- The YAML has 4 NEWS sources (Al Jazeera, NDTV, Indian Express, Scroll) and 2
  blogs (CSIS, Alt News), and no feed URLs: feeds are guessed at check time
  (`rss_discovery.FEED_PATHS`). On 2026-12-13 17 distinct guessed feeds worked.
- `DiscoveryRunner` (`services/ingestion/scraper/discovery/run_discovery.py`) reads
  `rss_urls`, `sitemap_urls`, `discovery_queries` from the JSON registry. Default
  connectors: `rss`, `sitemap`. `GdeltConnector` exists, is off by default and is
  fed only registry `discovery_queries` (4 phrases).
- `SourcePolicy.is_allowed` allows **every** domain when `SCRAPER_ALLOW_DOMAINS` is
  empty, so today any discovered URL from any site would be crawled.
- `services/ingestion/scraper/news_collector.py` is broken (`async with client.get`)
  and nothing imports it.
- Crawled items go through `OsintPipeline` to the Redis queue `raw_items`.

## Goals

1. **One registry.** The crawler and discovery load `config/source_registry.yaml`.
   The JSON registry and its README go away. `SOURCE_REGISTRY_PATH` still overrides.
2. **Crawl only listed sites.** The frontier and frontier spider allow a URL only
   when its host matches an enabled registry entry's `allowed_domains` (plus
   `SCRAPER_ALLOW_DOMAINS` if set; deny list still wins). No allow-all fallback.
3. **Verified feeds in the registry.** New optional YAML fields `rss_urls` and
   `discovery_queries` per source. Every `rss_urls` entry is a feed that was
   verified live: 2xx, parses as RSS/Atom with at least one entry, final URL inside
   the source's `allowed_domains`, robots.txt allows it.
4. **More trusted outlets.** Add news outlets as NEWS sources with verified feeds.
   Candidate list (builder adds those that verify; drops those that don't and
   records why): The Hindu, Hindustan Times, Times of India, India Today,
   ThePrint, The Wire, Deccan Herald, Economic Times, Business Standard, PIB,
   BBC News, DW, France 24, The Guardian, The Diplomat, Defense News,
   Breaking Defense, Naval News. Plus feeds for the existing 4 news + 2 blogs.
5. **GDELT on by default**, queried with: keywords of ACTIVE watchlists (from the
   backend database) + registry `discovery_queries`, deduplicated case-insensitively.
6. **Split GDELT results.**
   - Host on the list → URL candidate to the frontier (full crawl, as RSS today).
   - Host not on the list → **news lead** to the Redis queue `news_leads`; the site
     is never fetched.
7. Delete `news_collector.py`.

## Non-goals

- Reddit and other social sources (Pieces 3 and 4). The JSON registry's
  "Reddit Public Monitoring" entry is dropped, not migrated; the `reddit` connector
  is unchanged and not on by default.
- Frontend display of leads, or promoting a lead's site into the registry from the UI.
- Scheduling (how often discovery runs) — unchanged.
- Backend `/collect-rss` job and `rss_discovery` — unchanged, except they may read
  the new `rss_urls` field later.

## Anti-goals (failure even if it "works")

- Any request to a site not on the list (feed, page or lead).
- Paywall, robots, CAPTCHA or ToS bypass (#68).
- A test that needs the internet, or a live GDELT call in the test suite.
- A GDELT outage or bad answer crashing discovery: it is recorded as an error and
  RSS/sitemap discovery still runs.

## Approaches considered

- **What to collect** — A: known outlets only; B: GDELT topic search only;
  C: both. **Owner chose C.**
- **Unlisted-site GDELT hits** — A: lead only (headline, link, site, date);
  B: fetch full article from any site obeying robots; C: drop them.
  **Owner chose A**: safest under #68, least noise, keeps GDELT's reach.
- **Where to build** — current Scrapy/discovery pipeline (owner's earlier choice
  for the collection work) vs. backend jobs. Current pipeline: it already has the
  frontier, GDELT and RSS connectors, and the Piece 1 tests.

## Design

### Registry loading (`services/ingestion/scraper/policy/source_registry.py`)

`SourceRegistry.from_file()` defaults to `config/source_registry.yaml` and maps
each **enabled** YAML source to a `SourceRegistryEntry`:

| YAML | Entry |
|---|---|
| `name` | `source_name` |
| `base_url` | `base_url` |
| `allowed_domains` | domains used for matching and the allow policy |
| `source_class` NEWS / BLOG / other | `source_type` `news` / `blog` / `web` |
| `priority` HIGH / MEDIUM / LOW | 80 / 60 / 40 |
| `rss_urls`, `discovery_queries` (new, optional) | same names |
| `country`, `sector` | `country_tags`, `topic_tags` (sector lower-cased) |

`robots_policy: CHECK` → `robots_obey: true`. Disabled sources are excluded from
discovery and from the allow policy. A JSON path passed explicitly still loads (tests).

### Allow policy

New `SourcePolicy.from_registry(registry)` whose `allow_domains` is the union of
enabled entries' `allowed_domains` (+ `SCRAPER_ALLOW_DOMAINS`). `UrlFrontier` and
`FrontierSpider` default to it. Matching: exact host or subdomain, case-insensitive,
`www.` ignored (as today). Empty union → nothing allowed (no allow-all).

### Feed verification

`scripts/verify_feeds.py <source-id>...` (network, run by hand, not in tests):
fetches each candidate feed with the hardened client, applies the rule in Goal 3,
prints a table, and with `--write` adds passing URLs to the YAML `rss_urls`.
Unit-tested core: `verify_feed(response, allowed_domains) -> (ok, reason)`.

### GDELT queries

`watchlist_queries(session) -> list[str]`: values of `WatchlistKeyword` rows whose
watchlist status is ACTIVE. `DiscoveryRunner` takes an optional `query_source`
callable; `main()` passes one backed by the backend DB (`DATABASE_URL`), and a
DB failure is recorded in `summary["errors"]` and discovery continues with registry
queries. Caps: at most `DISCOVERY_MAX_QUERIES` (default 20) queries per run,
`timespan` `1d`, at most 1 GDELT request per 5 s (GDELT's published guidance).
`GDELT_ENDPOINT` env overrides the URL (tests point it at a local server).
A non-JSON GDELT answer (GDELT returns plain-text errors) is an error, not a crash.

### Split and leads

In `DiscoveryRunner.run`, a candidate with `discovered_from == "gdelt"` whose host
is not allowed by the registry policy becomes a lead instead of a frontier entry:

```json
{"item_type": "news_lead", "url": "...", "title": "...", "domain": "...",
 "published_at": "...", "language": "...", "source_country": "...",
 "query": "...", "discovered_from": "gdelt", "discovered_at": "<UTC ISO>"}
```

Pushed to Redis queue `news_leads` (`RedisQueue("news_leads")`), deduplicated by
URL with `RedisDedupe` (source `gdelt_lead`). Summary gains `leads` and
`lead_duplicates`. Dry run lists leads in `summary["leads"]` instead of pushing.
Leads use a separate queue so nothing downstream mistakes them for collected
articles. (my call)

### Defaults

`DEFAULT_CONNECTORS = ["rss", "sitemap", "gdelt"]`.

## Testing

- Unit: YAML mapping (classes, priorities, disabled sources, new fields), allow
  policy (listed / subdomain / unlisted / disabled / empty registry), feed rule
  (2xx, not a feed, empty feed, redirect off-domain), query building (ACTIVE only,
  dedupe, cap), GDELT split (listed → frontier, unlisted → lead, duplicate lead),
  GDELT non-JSON and HTTP error.
- Integration: local HTTP server serving a fake feed, fake article pages and a fake
  GDELT endpoint; run `DiscoveryRunner` with a fake frontier and fake lead sink and
  assert the split; a subprocess crawl from a registry YAML fixture showing a listed
  feed's article collected and an unlisted URL never requested (server request log).
- Watchlist queries against a real SQLite session with seeded watchlists.
- The live `verify_feeds.py` run is a separate step whose output goes into
  `PROJECT_STATE.md`.

## Builder-check answers (my calls)

1. **"The list" is every enabled source in the registry (all 221, any class).**
   They are all approved sources, so a GDELT hit on any of their hosts is fully
   crawled; everything else is a lead. `from_registry()` does not filter by class.
2. **Queries are one per ACTIVE watchlist.** INCLUDE keywords are OR-ed
   (`("a" OR "b")`, quoted when they contain spaces); EXCLUDE keywords become `-"term"`.
   A watchlist with no INCLUDE keywords yields no query. Watchlist queries
   are ordered by watchlist priority (CRITICAL, HIGH, MEDIUM, LOW), then come the registry
   `discovery_queries`; deduplicated case-insensitively; capped at
   `DISCOVERY_MAX_QUERIES` (20). Signature: `watchlist_queries(session) -> list[str]`.
3. **`docs/source_registry.md` stays the source of truth for which sources exist.**
   New outlets are added there under a News heading. `scripts/import_source_registry.py`
   carries `rss_urls` and `discovery_queries` over from the existing YAML by source
   `id`, so a rebuild does not wipe them (tested). `--seed` then puts the new outlets
   in the DB as today.
4. **Where discovery runs is out of scope** (as scheduling is). It stays a CLI
   (`python -m services.ingestion.scraper.discovery.run_discovery`). Reading the
   watchlists through `backend.app.db` with `DATABASE_URL` is acceptable: the
   source-check script already imports backend code. One discovery process at a
   time is assumed, so the 5 s GDELT spacing is held in-process; documented in
   the runner's help text.
5. **Lead retention:** the `news_leads` list is capped at 10,000 newest
   (LPUSH then LTRIM). Lead dedupe keys expire after 7 days. A consumer
   (backend import and UI) is later work.

## Left to the builder

File layout inside the named modules, helper names, exact fixture shape, the
table format of `verify_feeds.py`, and which candidate outlets end up listed
(by the verification rule).
