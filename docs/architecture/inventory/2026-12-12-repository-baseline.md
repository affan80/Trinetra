# TRINETRA Repository Inventory and Migration Baseline

**Issue:** #25 (part of epic #9, Phase 0 / Gate 0)
**Baseline commit:** `ca69a0e` (`main`, 2026-12-12)
**Change type:** documentation only. No application code was changed to produce this inventory.

This document records what the repository **actually does today**. It is based on entry points, import
graphs, test runs and code reading. It is not based on directory names, older architecture documents or
README claims. Later workstreams (#26, #27, #41, #42 and every implementation epic) should start from it.

Contents:

1. [Method and provenance](#1-method-and-provenance)
2. [Runtime entry points](#2-runtime-entry-points)
3. [Component matrix](#3-component-matrix)
4. [Dependency map](#4-dependency-map)
5. [Duplicate-path map](#5-duplicate-path-map)
6. [Test and build baseline](#6-test-and-build-baseline)
7. [Risk register](#7-risk-register)
8. [Documentation-vs-code discrepancies](#8-documentation-vs-code-discrepancies)
9. [Recommended next steps](#9-recommended-next-steps)
10. [Reproduce this inventory](#10-reproduce-this-inventory)

---

## 1. Method and provenance

| Item | Value |
|---|---|
| Commit | `ca69a0e` on `main` |
| OS | macOS 27.2.1 (darwin) |
| Python (project `.venv`) | 3.12.6 |
| Node / npm | 22.23.5 / 10.9.9 |
| Docker | 29.8.0 CLI. The daemon was **unavailable**, so images were not built or started. |
| Tracked files | 273 before this PR (`git ls-files \| wc -l`) |

**Rules used:**

- A path is **active** only if a runtime entry point reaches it (a Compose service, a Dockerfile `CMD`,
  `scrapy.cfg`, `backend/run.py`) or the active backend imports it.
- A path is **optional** if a documented, supported command reaches it but the default stack does not.
- A path is **test-only** if only tests import it.
- A path is **dead** if nothing imports it and no entry point uses it.
- A path is a **placeholder** if it is an empty file or holds no logic.
- Every issue below was confirmed by reading code, running a command, or reproducing it. Items marked
  **Verified** have file and line evidence. Claims from earlier sub-agent passes that turned out wrong
  were corrected; see R-14 and R-08.

**Classification vocabulary** (from #25):

| Term | Meaning |
|---|---|
| **reuse** | Keep as-is behind a stable contract. |
| **refactor** | Keep the behaviour, change the structure or fix defects. |
| **replace** | A new implementation takes over the responsibility. |
| **deprecate** | Mark as legacy and stop new usage; remove once usage is proven zero. |
| **remove** | No usage. Delete it under #42 once a reference audit confirms that. |

---

## 2. Runtime entry points

| Entry point | Command / module | What it loads | Works today? |
|---|---|---|---|
| `docker-compose.yml` → `backend` | `backend/Dockerfile` → `uvicorn backend.app.main:app` | `backend/app/**` | Yes (verified natively; image not built because Docker was unavailable). Startup runs `create_all` and the demo seeder (R-10). |
| `docker-compose.yml` → `celery` | `celery -A backend.app.workers.celery_app.celery_app worker` | `celery_app.py` only | **Starts, but has no tasks registered.** There is no `include` or autodiscover, and the task is a stub (R-17). |
| `docker-compose.yml` → `scheduler` | `python -m backend.app.workers.scheduler` | APScheduler `tick()` every 30 s | Runs, but creates no new jobs after the first run (R-16). |
| `docker-compose.yml` → `collector` (profile) | `python -m scripts.audit_source_registry --rss` | `scripts/` → `backend.app.*` | Yes. Audit-only path, separate from watchlist jobs. |
| `docker-compose.yml` → `frontend` | `frontend/Dockerfile` → `next start` | `frontend/**` | **Fails from a clean clone:** `frontend/lib/api.ts` is gitignored (R-01). |
| `docker-compose.yml` → `postgres`, `redis` | `postgres:16-alpine`, `redis:7-alpine` | n/a | Healthchecks are defined. The `minio_data` volume is declared but no service uses it. |
| `backend/run.py` | `uvicorn.run("backend.app.main:app")` | same as the backend | Yes. |
| `scrapy.cfg` | `default = services.processing.parser.settings` | spiders + `services/processing/parser/pipelines.py` | `scrapy list` prints `blogs, frontier, images, news, telegram`. The pipelines hard-import `kafka` (R-20). |
| `run_tests.sh` | smoke and scraper tests, then live spiders | `services/ingestion/**` | Not run for this baseline because it crawls live sites (bbc.com and others). It does not run the backend tests. |
| `docker-compose.v1.yml` → `api` | `Dockerfile.v1` → `uvicorn services.api.app:app` on `0.0.0.0:8000` | `services/api`, `services/investigations`, `services/storage/shared` | Legacy V1 stack. Unauthenticated (R-24). Uses the same port as the backend. |
| Root `Dockerfile` | `python -m services.processing.worker_service.alert_worker` | placeholder loop | No Compose or k8s file references it. Dead. |
| `k8s/base/api-deployment.yaml` | Deployment + Service | `image: api:latest` | **Broken.** The Service selects `app: trinetra-api` while the pods are `app: api`. It references `osint-kafka` and `osint-redis`, which don't exist (R-33). |
| `tui/app/main.py` | Textual app → `TRINETRA_API_URL` (default `:8000`) `/v1/...` | V1 API only | Fails against the active backend, which serves `/api/v1/...` (R-35). |
| CI | none | n/a | There is no `.github/workflows/`. Nothing runs tests on PRs. |

---

## 3. Component matrix

The import evidence comes from the commands in [§10](#10-reproduce-this-inventory).
"Owner" is the existing epic issue that should carry the work.

### 3.1 Backend (`backend/app`): the active API, Layers 1–5

| Path | Purpose | Evidence of use | Status | Classification | Owner | Notes |
|---|---|---|---|---|---|---|
| `main.py` (433 LOC, 37 routes) | Every HTTP route, auth deps, ownership helpers | Compose `backend`, `run.py` | active | **refactor** | #41, #42 | All routes are inline, with `;`-chained one-liners and `from models import *`. Split into routers behind contracts. |
| `routes/*.py` (4 files) | Intended routers | 0-byte files; never included | placeholder | **remove** | #42 | The workstream-01 plan targets `routes/dashboard_routes.py`, which is empty (§8). |
| `core/config.py` | Settings (DB, JWT, prefix) | imported by `main.py`, `security.py` | active | refactor | #58 | Insecure JWT default and no startup guard (R-05). |
| `config.py` | Kafka/Spark/Redis `Config` class | no importers | dead | **remove** | #42 | |
| `core/security.py` | scrypt password hashing, JWT | `main.py` | active | **refactor** | #58 | One salt for every user (R-04). |
| `db/database.py`, `db/base.py`, `db/enums.py` | Engine, session, enums | `main.py`, services | active | reuse | #47 | SQLite default, Postgres in Compose. |
| `db/models.py` (337 LOC) | All Layer 1–5 tables | `main.py` and services | active | refactor | #41, #45, #47 | Unused models: `CollectionAttempt`, `CollectionPolicy`, `RobotsCache`, `DuplicateOverride`. |
| `db/models/user.py` | Half-written duplicate `User` | not importable (`db/models/` has no `__init__.py`, so `models.py` takes precedence) | dead | **remove** | #42 | |
| `db/seed.py` | Demo data seeder | called by `main.py` lifespan and `/overview` | active | **refactor** | #44 | Writes fake records into real databases (R-10). |
| `schemas.py`, `layer2_schemas.py` | Pydantic I/O models | `main.py` | active | refactor | #41 | `RegisterIn.role` is accepted and then ignored (R-07). |
| `services/requirement_parser.py`, `query_expander.py`, `monitoring_profile_builder.py` | Layer 1 watchlist compilation | `main.py`, `test_layer1` | active | reuse | #41 | |
| `services/source_registry.py`, `adapter_registry.py`, `collection_planner.py`, `scheduler_service.py`, `job_generator.py`, `job_fingerprint.py` | Layer 2 planning and jobs | `main.py`, `scheduler.py` | active | **refactor** | #69 | Fingerprint has no time window (R-16). |
| `services/dispatch_service.py` | Redis `rpush` of a job | `main.py` | active | **refactor** | #69 | Nothing consumes it (R-18). Pushes before the commit (R-19). |
| `services/rate_limit_service.py`, `retry_service.py` | Rate and retry helpers | no runtime callers | dead | replace | #69 | Per-source rate limits are never enforced. |
| `services/checkpoint_service.py`, `source_health_service.py`, `evidence_service.py`, `object_store.py` | Layer 3 checkpoints, health, evidence | `main.py`, `scripts/` | active | reuse / refactor | #45, #69 | `object_store.py` defaults the MinIO secret to `change-me`. |
| `services/rss_discovery.py` | RSS autodiscovery | `scripts/discover_rss.py`, tests | active | refactor | #67 | `allowed_url` (robots) is optional (R-27). |
| `services/overview.py` (304 LOC) | Overview and incident read models | `/overview`, `/overview/lineage` | active | **refactor** | #44 | Writes on GET (R-10). Unbounded and N+1 queries (R-21). |
| `collectors/adapters/rss.py` | Layer 3 RSS collection | `/collect/rss`, tests | active | **refactor** | #68 | No HTTP status handling (R-14). |
| `collectors/adapters/web.py` | Web adapter | no route uses it | optional/incomplete | refactor | #68 | |
| `security/network.py`, `security/http_client.py` | SSRF-aware fetch | RSS adapter, discovery, audit | active | **refactor** | #67 | Gaps R-12 and R-13. This is the canonical outbound client for all collectors. |
| `dedup/**` | Layer 5 quality, fingerprints, clusters | `/deduplicate`, `test_layer5` | active | refactor | #47 | Not scoped per tenant (R-03). |
| `workers/celery_app.py`, `dispatch_tasks.py` | Celery app and task | Compose `celery` | active (no-op) | **refactor** | #69 | R-17. |
| `workers/scheduler.py` | APScheduler loop | Compose `scheduler` | active | refactor | #69 | |
| `alembic/` | Migrations | `alembic.ini` | active (stub) | **replace** | #47 | The only revision calls `create_all` / `drop_all` (R-22). |
| `backend/tests/` | 4 tests | pytest | active | refactor | #63 | |

### 3.2 Frontend (`frontend/`): Next.js 16.3.6, React 19.2.4, pages router

| Path | Purpose | Evidence of use | Status | Classification | Owner | Notes |
|---|---|---|---|---|---|---|
| `lib/api.ts` | API client; token in `sessionStorage` | imported by 8 pages and components | **active but untracked** | **reuse (track it)** | #42 | Ignored by `.gitignore:59 lib/`. A clean clone fails `next build` (R-01). |
| `pages/index.tsx` → `components/overview/OverviewWorkspace.tsx` | Command overview | route `/` | active | refactor | #44 | Uses every component below. |
| `components/shell/AppShell.tsx`, `data/overview.ts`, `types/overview.ts` | Navigation shell, labels, types | OverviewWorkspace | active | reuse | #44 | `data/overview.ts` holds navigation config, not mock data. Half the nav items are unlinked. |
| `components/map/LeafletMap.tsx`, `OperationalMap.tsx` | Leaflet map | overview, `incidents/[id]` | active | refactor | #53 | Scraped URLs went into `href` without a scheme check (R-29). Fixed in #77. |
| `components/{overview/OperationalMetrics, pipeline/PipelineHealth, evidence/RecentEvidenceTable, graph/SourceLineageGraph, timeline/OperationalTimeline, investigation/ActiveInvestigationPanel, auth/LoginPanel}.tsx` | Overview panels | OverviewWorkspace | active | reuse | #44 | `ActiveInvestigationPanel` shows a watchlist. There is no backend investigation model. |
| `pages/collection.tsx`, `graph.tsx`, `incidents/[id].tsx`, `watchlists/index.tsx`, `watchlists/new.tsx` | Feature pages | built routes | active | reuse / refactor | #44, #52 | `incidents/[id]` is a watchlist workspace, not a case. |
| `pages/api/backend/[...path].ts` | Same-origin API proxy (allowlist, GET/POST) | `lib/api.ts` | active | refactor | #41 | `..` segments pass the allowlist, though they can only reach the API root (R-31). |
| `pages/api/map-tile/[...tile].ts` | Tile proxy (2 fixed hosts) | LeafletMap | active | refactor | #53 | Open to anyone, with public caching (R-32). |
| `pages/api/hello.ts`, `public/{file,globe,next,vercel,window}.svg` | create-next-app scaffold | none | dead | **remove** | #42 | |

### 3.3 Scripts, services, models, TUI and data

| Path | Purpose | Evidence of use | Status | Classification | Owner | Notes |
|---|---|---|---|---|---|---|
| `scripts/import_source_registry.py`, `discover_rss.py`, `audit_source_registry.py` | Source registry import, discovery, audit | Compose `collector`, `backend/tests/test_overview.py`, `tests/test_layer3.py` | active | reuse / refactor | #67 | `discover_rss.py` skips robots (R-27). |
| `config/source_registry.yaml`, `config/scraper/source_registry.json` | Source manifests | scripts, ingestion policy | active | refactor | #67 | Two registries (§5). |
| `services/ingestion/crawlers/spiders/*` | Scrapy spiders | `scrapy.cfg`, tests | optional | refactor | #67, #68 | Not reachable from the backend. Telegram blocked the reactor (R-28), fixed in #76. |
| `services/ingestion/scraper/{extractors,fetchers,policy,surfaceweb}` | Spider helpers | spiders | optional | refactor | #67 | Scrapling fallback is off by default (`config.py:27`). |
| `services/ingestion/scraper/discovery/**` | Brave, GDELT, Common Crawl, Reddit, YouTube, RSS and sitemap connectors | `run_discovery.py`, tests | optional | refactor | #67 | No robots checks. The YouTube key can leak (R-26). |
| `services/ingestion/scraper/{news_collector,collection_service,base_collector,registry}.py`, `surfaceweb/reddit_scraper.py` | Older async collectors | no importers | dead | **remove** | #42 | `news_collector.py:13` would raise TypeError. |
| `services/processing/parser/{settings,pipelines}.py` | Scrapy settings and item pipelines | `scrapy.cfg` | optional | **refactor** | #42 | Hard Kafka import (R-20). `DLQPipeline` did not drop items (R-30), fixed in #78. |
| `services/processing/parser/{models,pipelines_ner}.py`, `worker_service/spark_processor.py` | Kafka, NER and Spark legacy | no importers | dead | **remove** | #42 | |
| `services/processing/worker_service/alert_worker.py` | Placeholder loop | root `Dockerfile` only (unused) | dead | **remove** | #42 | |
| `services/processing/ml_model/test.py` | empty | none | placeholder | **remove** | #42 | |
| `services/storage/common/*` | Scrapy items, text and date helpers | spiders, extractors | optional | reuse | #42 | |
| `services/storage/shared/redis_*.py`, `url_frontier.py` | Redis queue, dedupe, metrics, locks, frontier | spiders, discovery, V1 API | optional | refactor | #69 | The dedupe TTL applies to the whole set (R-36). |
| `services/storage/shared/{neo4j_client,graph_loader}.py` | Neo4j helpers | no runtime importers | dead | deprecate | #50 | Neo4j needs an ADR first (spec §6). |
| `services/investigations/*` | V1 plan → collect → analyse → verify → report | `services/api/app.py`, `tests/investigations` | legacy | **replace** | #51 | Seeded demo collector; every claim is marked "supported" (R-25). |
| `services/api/app.py` | V1 FastAPI (`/v1/...`) | `Dockerfile.v1`, TUI | legacy | **deprecate** | #42 | No auth; other issues R-24. |
| `services/api_service/app.py` | Older V1 API with an API key | no importers | dead | **remove** | #42 | Hard-coded default key `trinetra-dev-secret`. |
| `tui/app/*` | Textual terminal client | manual only | legacy | deprecate → replace | #42 | Talks to the V1 API only (R-35). |
| `models/ner`, `models/ocr`, `models/speech_to_text` | GLiNER NER, PaddleOCR + Google Translate, Whisper notebook | standalone scripts only | experimental | deprecate | #55, #71 | Outside the Layer 1–5 scope. Translation sends text to a third party (R-34). |
| `data/{backup,dataSets,processed,raw}/*.py` | empty | none | placeholder | **remove** | #42 | Git path `data/dataSets/` has a different letter case than the folder on disk. |

### 3.4 Infrastructure and repository files

| Path | Status | Classification | Owner | Notes |
|---|---|---|---|---|
| `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile` | active | refactor | #43, #59 | Default credentials (R-05). `.dockerignore` leak (R-06). No backend healthcheck. |
| `docker-compose.v1.yml`, `Dockerfile.v1`, `requirements-v1.txt` | legacy | deprecate | #42 | FastAPI pinned to 0.109.2. |
| Root `Dockerfile` | dead | remove | #42 | |
| `k8s/base/api-deployment.yaml` | broken | replace | #43 | R-33. |
| `requirements.txt` (root) | optional | refactor | #59 | Duplicates the backend requirements and adds the collection stack, Kafka, pyspark and spaCy. |
| `backend/requirements.txt` | active | refactor | #59 | Unpinned (`>=`). Ships `pytest` and `minio` in the runtime image. |
| `test_layer1.db`, two root `Screenshot *.png` (2.2 MB) | tracked junk | remove / move | #59 | R-37. |
| `.gitignore` | active | refactor | #42 | `lib/` hides `frontend/lib/api.ts` (R-01). `*.md` hides new docs. |
| Docs: `README.md`, `PROJECT_STATE.md`, `ARCHITECTURE.md`, `GRAPH_SCHEMA.md`, `Neo4j_Setup.md`, `docs/**` | mixed | refactor | #27 | Several claims don't match the code (§8). |

---

## 4. Dependency map

### 4.1 Internal import and call graph (verified)

```mermaid
flowchart LR
  subgraph Active
    FE[frontend pages/components] -->|lib/api.ts| PX[/api/backend proxy/]
    PX -->|/api/v1 allowlist| BE[backend.app.main]
    FE -->|tiles| MT[/api/map-tile/] --> TILES[(osm.fr / arcgis)]
    BE --> SVC[backend.app.services]
    BE --> DEDUP[backend.app.dedup]
    BE --> COL[backend.app.collectors.rss]
    COL --> SEC[backend.app.security]
    SCH[workers.scheduler] --> SVC
    CEL[workers.celery_app] -. no tasks registered .-> DT[dispatch_tasks stub]
    SCR[scripts/*] --> SVC
    SCR --> SEC
  end
  subgraph Optional_collection_stack
    SP[ingestion spiders] --> ING[ingestion.scraper]
    SP --> STC[storage.common]
    SP --> PIPE[processing.parser.pipelines] --> KAFKA[(Kafka)]
    PIPE --> RQ[storage.shared redis_*]
    DISC[discovery.run_discovery] --> RQ
  end
  subgraph Legacy_V1
    TUI[tui] -->|/v1/...| V1[services.api] --> INV[services.investigations]
    V1 --> RQ
  end
  BE -. no imports .- SP
  BE -. no imports .- V1
```

Key facts:

- **Nothing in `backend/` imports `services/`, `models/` or `tui/`.**
- `scripts/` imports only `backend.app.*`.
- `services.*` is imported only by itself and by these tests: `tests/test_spider_imports.py`,
  `tests/scraper/test_scrapers.py`, `tests/smoke/test_imports.py`, `tests/investigations/test_workflow.py`
  and `tests/integration/test_redis.py`.
- The Redis key the backend writes (`trinetra:collection:jobs`) and the keys the ingestion stack reads
  (`osint:queue:*`) never overlap. **The two stacks are not connected at runtime.**

### 4.2 External systems

| System | Used by | Status |
|---|---|---|
| PostgreSQL 16 | backend (Compose); SQLite by default otherwise | active |
| Redis 7 | backend dispatch, Celery broker, ingestion queues, V1 API | active |
| Local filesystem object store (`RAW_OBJECT_ROOT`) | evidence storage | active |
| MinIO | `object_store.py` (optional), `minio` in requirements | optional; no Compose service |
| Kafka | `services/processing/parser/pipelines.py` (hard import), k8s manifest | legacy, but still required by `scrapy.cfg` |
| Neo4j | `services/storage/shared/neo4j_client.py` | dead (needs an ADR) |
| Spark | `spark_processor.py`, `pyspark` in root requirements | dead |
| Telegram API (Telethon) | `telegram_spider` | optional |
| Brave, GDELT, Common Crawl, Reddit, YouTube APIs | discovery connectors | optional |
| Google Translate (`deep_translator`) | `models/ocr/translator.py` | experimental; data leaves the machine |
| OSM France / ArcGIS tiles | frontend tile proxy | active |

### 4.3 Requirement sets

| File | Installed by | Notes |
|---|---|---|
| `backend/requirements.txt` | `backend/Dockerfile` (backend, celery, scheduler, collector) | Unpinned. Includes `pytest` and `minio`. |
| `requirements.txt` | local dev / scrapers (README) | Superset of the backend list plus Scrapy, Scrapling, Kafka, pyspark, spaCy 3.8.0. Does not install the `en_core_web_sm` model or Playwright browsers. |
| `requirements-v1.txt` | `Dockerfile.v1` | `fastapi==0.109.2`, `pydantic==2.10.0`. Conflicts with the root file. |
| `models/{ner,ocr,speech_to_text}/requirements.txt` | manual | Unpinned torch. spaCy 3.8.7 here conflicts with 3.8.0 in the root file. |
| `frontend/package.json` + lockfile | `frontend/Dockerfile` | Next 16.3.6, React 19.2.4, Leaflet, Tailwind 4. |

Python versions differ: 3.12 in `backend/Dockerfile`, 3.11 in the root and V1 Dockerfiles.

---

## 5. Duplicate-path map

The canonical path below is a **proposal for #42**. Nothing has been moved yet.

| Concern | Paths that overlap | Proposed canonical path | Proposed action for the others |
|---|---|---|---|
| HTTP API | `backend/app/main.py` (`/api/v1`); `services/api/app.py` (`/v1`); `services/api_service/app.py` | `backend/app` | Deprecate `services/api` once the investigation domain (#51) exists. Remove `api_service` now. |
| Routers | inline routes in `main.py`; empty `backend/app/routes/*.py` | `main.py` split into `routes/` modules (#41) | Remove the empty files or fill them during the split. |
| Settings | `backend/app/core/config.py`; `backend/app/config.py`; `services/ingestion/scraper/config.py` | `core/config.py` (+ a scraper sub-settings object) | Remove `app/config.py`. |
| Persistence models | `backend/app/db/models.py`; `db/models/user.py`; `services/processing/parser/models.py`; `services/investigations/schemas.py` | `db/models.py` | Remove `user.py` and `parser/models.py`. Migrate investigation schemas in #51. |
| RSS fetching | `backend/app/collectors/adapters/rss.py`; `discovery/connectors/rss.py`; `scraper/news_collector.py`; `scraper/collection_service.py` | backend adapter for collection; discovery connector for discovery only | Remove `news_collector` and `collection_service`. |
| Outbound HTTP | `backend/app/security/http_client.py`; `discovery/connectors/base.py` (`requests`); Scrapy downloader; `fetchers/scrapling_client.py` | `backend/app/security/http_client.py` (#67) | Route the connectors through the hardened client. |
| Source registries | `config/source_registry.yaml` (+ DB `sources` table); `config/scraper/source_registry.json` | YAML → DB `sources` | Generate the scraper policy from the canonical registry. |
| Job queues | `dispatch_service` Redis list; Celery `dispatch_collection_job`; `storage/shared/redis_queue.py`; `url_frontier.py` | Celery (spec §6) | Remove the unconsumed Redis list. Keep the frontier for the spiders. |
| Entity extraction | `models/ner`; `models/ocr/entity_extractor.py`; `parser/pipelines_ner.py` | none yet (#48/#55) | Deprecate all three. |
| Investigations / cases | `services/investigations`; frontend `incidents/[id]` (actually a watchlist) | new #51 domain in `backend/app` | Replace. |
| Containers | `backend/Dockerfile`, `Dockerfile.v1`, root `Dockerfile`; `docker-compose.yml`, `docker-compose.v1.yml`; `k8s/` | `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml` | Remove the root `Dockerfile`, deprecate V1, replace k8s (#43). |
| Dependencies | 4 Python requirement sets | `backend/requirements.txt` + one `collection` extra | Pin with a lock file (#59). |

---

## 6. Test and build baseline

These are actual results at `ca69a0e`, from the commands in [§10](#10-reproduce-this-inventory).

| Check | Result |
|---|---|
| Active suites: `backend/tests`, `tests/test_layer3.py`, `tests/test_layer5.py`, `tests/test_security_audit.py` | **12 passed**, 2 warnings |
| Full `pytest -q -rs` | **34 passed, 0 skipped**, 2 warnings |
| `python -m compileall` over `backend/app tests scripts services tui models` | exit 0, no errors |
| `scrapy list` | `blogs`, `frontier`, `images`, `news`, `telegram` |
| `npx eslint .` (frontend) | exit 0 |
| `npm run build` (frontend, in the **working tree**) | exit 0; 10 routes |
| `next build` from a **clean clone** of `main` | **FAILS**: `Cannot find module '@/lib/api'` (R-01) |
| `docker compose config -q` (both files) | exit 0 |
| Docker image build / start | not run (daemon unavailable) |
| `run_tests.sh` | not run (it crawls live sites) |

Tests collected per file: `backend/tests/test_layer1.py` 1, `test_overview.py` 2, `test_seeder.py` 1,
`tests/test_layer3.py` 6, `test_layer5.py` 1, `test_security_audit.py` 1, `tests/scraper/test_scrapers.py` 19,
`tests/investigations/test_workflow.py` 2, `tests/test_spider_imports.py` 1.

### 6.1 Known pre-existing failures and gaps (not caused by this PR)

| ID | Problem | Evidence |
|---|---|---|
| K-1 | A clean clone cannot build the frontend. | R-01; reproduced with `git clone` + `next build`. |
| K-2 | `GET /api/v1/records/{id}/similarities` always returns 500 (`NameError: or_`). No test covers it. | R-02; reproduced with a seeded SQLite DB and FastAPI `TestClient`. |
| K-3 | `tests/smoke/test_imports.py` and `tests/integration/test_redis.py` collect **0 tests**. The smoke file calls `sys.exit(1)` at import time if an import fails. | `pytest --collect-only` |
| K-4 | `tests/scraper/test_scrapers.py` skips only when `scrapy` is missing. If `kafka` is missing it errors instead. It passes here only because `kafka-python 2.2.3` is installed in `.venv`. | `test_scrapers.py:7`, `pipelines.py:5` |
| K-5 | Nothing tests the collection plan, job and dispatch endpoints, `/collect/rss`, `/similarities`, the dedup authorization check, Celery, the scheduler, Alembic upgrade/downgrade, or anything in the frontend. | test inventory |
| K-6 | There is no CI, so none of the results above are enforced on PRs. | no `.github/workflows/` |

### 6.2 New failures introduced by this PR

None. This PR adds documentation and two `.gitignore` exceptions only.

---

## 7. Risk register

Severity reflects impact if the risk is triggered. Likelihood is for the current default deployment.
**Tracking** is the existing issue that should fix it. **UNTRACKED** means no open issue covers it yet.

| ID | Risk | Evidence | Verified | Severity | Likelihood | Tracking |
|---|---|---|---|---|---|---|
| R-01 | Frontend API client is not in git, so clean clones and Docker builds of the frontend fail. | `.gitignore:59 lib/` matches `frontend/lib/api.ts`; clean-clone build error | Reproduced | **Critical** | Certain | **UNTRACKED** |
| R-02 | `/records/{id}/similarities` always returns 500 because `or_` is never imported. | `backend/app/main.py:320`; imports at `:9` | Reproduced | High | Certain | #47 |
| R-03 | `/records/{id}/deduplicate` has no ownership check (IDOR), and dedup matching crosses tenants. | `main.py:302-305` (no `ensure_record_access`); `dedup/services/dedup_pipeline.py` | Verified | **High** | Likely | #58, #47 |
| R-04 | Every password hash uses the same salt, derived from the JWT secret. Identical passwords give identical hashes, and rotating the secret breaks every login. | `backend/app/core/security.py:14` | Verified | **High** | Certain | #58 |
| R-05 | Insecure defaults are accepted silently: JWT secret `change-me-in-development`, Compose `development-only-change-me`, MinIO `change-me`, Postgres `trinetra/trinetra`. | `core/config.py:6`; `docker-compose.yml`; `services/object_store.py:19` | Verified | High | Likely | #58, #43 |
| R-06 | The backend image includes `frontend/.env.local` (Mapbox tokens), because the root `.dockerignore` only excludes the root `.env` and `backend/Dockerfile` copies the whole repo. | `.dockerignore`; `backend/Dockerfile:8` | Verified | Medium | Certain | #59 |
| R-07 | Registration is open to anyone and there is no login rate limit. The `role` field is accepted but ignored (everyone becomes ANALYST), which is safe but misleading. | `main.py:219-223`; `schemas.py:44` | Verified | Medium | Likely | #58 |
| R-08 | Any ANALYST can overwrite any source's health and any collector worker's heartbeat. | `main.py:414-418`, `main.py:350-356` | Verified | Medium | Likely | #58, #69 |
| R-09 | Watchlist PATCH creates new Entity and Location rows and orphans the old ones. | `main.py:207-212` (`write_children`) | Verified | Low | Certain | #48 |
| R-10 | Demo data is written into real databases. The startup seeder adds Kyiv/Warsaw locations, a fake job, a fake record and raw evidence to every non-archived watchlist without records. `GET /overview` also writes, creating a demo watchlist per user (default `TRINETRA_AUTO_SEED=true`). | `main.py:24-26`; `db/seed.py:33-100`; `services/overview.py:44-45` | Verified + observed | **High** (evidence integrity) | Certain | #44 |
| R-11 | List endpoints apply `LIMIT 100` before access filtering, so non-admins can see empty pages. The jobs list also runs one query per row (N+1). | `main.py:385-395` | Verified | Medium | Likely | #41 |
| R-12 | SSRF guard gaps: (a) DNS is resolved during validation and again by httpx, leaving a rebinding window; (b) an empty `allowed_domains` allows any public host; (c) 100.64.0.0/10 is not blocked. | `security/network.py:11-14`; `http_client.py:21` | Verified | High | Possible | #67 |
| R-13 | Exact host matching rejects `www.` variants. `BLOCKED_PORTS = {80, 443}` is really an allow-list, so the name is misleading. | `network.py:5,10-11`; `seed.py:19` | Verified | Low | Certain | #67 |
| R-14 | The RSS fetch never checks HTTP status, so 304/404/500 bodies are parsed as feeds. **Correction to the earlier analysis:** a 304 does *not* fail the job. Feedparser returns `bozo=False` with 0 entries, so the job is marked SUCCEEDED and an empty body is stored as evidence. | `security/http_client.py:21-30`; `collectors/adapters/rss.py:8-10`; `main.py:427-430` | Verified (feedparser run) | Medium | Likely | #68 |
| R-15 | `/collect/rss` catches only `ValueError`. Network, DNS and timeout errors return 500 and leave the job status unchanged. | `main.py:432` | Verified | Medium | Likely | #68 |
| R-16 | Scheduled collection never repeats. The job fingerprint has no time window, and existing fingerprints are skipped. | `services/job_fingerprint.py:4`; `job_generator.py:10` | Verified | High | Certain | #69 |
| R-17 | The Celery worker has no registered tasks (no `include`), and the task is a stub. | `workers/celery_app.py:4`; `dispatch_tasks.py:4-6` | Verified | High | Certain | #69 |
| R-18 | The dispatch Redis list `trinetra:collection:jobs` has no consumer anywhere. | `services/dispatch_service.py:11` | Verified | Medium | Certain | #69 |
| R-19 | `/collection-jobs/{id}/dispatch` pushes to Redis before the DB commit. `/celery-dispatch` never updates the DB. | `main.py:403`, `main.py:406-412` | Verified | Low | Possible | #69 |
| R-20 | Scrapy pipelines hard-import Kafka. Every spider run needs `kafka-python`, which contradicts PROJECT_STATE. | `services/processing/parser/pipelines.py:5`; `scrapy.cfg` | Verified | Medium | Certain | #42 |
| R-21 | Unbounded and N+1 queries: `build_incident` loads every record in a watchlist with 3 queries per record; representative selection makes up to 2,000 queries. | `services/overview.py:230-242`; `dedup/clusters/representative.py` | Verified (code) | Medium | Likely at scale | #44, #47 |
| R-22 | No real migrations. Alembic revision 0001 calls `create_all`/`drop_all`, and startup runs `create_all`, so schema changes never reach existing databases. | `alembic/versions/0001_layer1.py:6-7`; `main.py:23` | Verified. **Fixed in #45:** real baseline and `0002`; `create_all` at startup only for SQLite | **High** | Certain | #47 |
| R-23 | Celery dispatch, the scheduler and source-health writes are not audited, and `audit_logs` covers watchlists only. | `main.py` | Verified (code) | Medium | Certain | #60 |
| R-24 | V1 API: no authentication; dead-letter `limit` has no cap; uploads are read fully into memory before the 100 MB check; stored files are served with the client-supplied MIME type (possible stored XSS); intake leaves investigations RUNNING so `/run` returns 409; published on `0.0.0.0:8000`. | `services/api/app.py:51,96,163,196-202,221`; `docker-compose.v1.yml:7` | Verified | High (if deployed) | Possible | #42, #46 |
| R-25 | The V1 investigation workflow marks every claim "supported", and the default collector produces made-up records (labelled `demo_data`). | `services/investigations/workflow.py:65,76`; `collectors.py:24-49` | Verified | Medium | Certain | #51 |
| R-26 | The YouTube API key can leak to stdout and logs when a request fails: it sits in the request params, the params are copied into error metadata, and the summary is printed. | `discovery/connectors/youtube.py:30-41`; `base.py:41,143,155,181`; `run_discovery.py:203,255` | Verified | High | Possible | #67 |
| R-27 | robots.txt is not checked by `scripts/discover_rss.py` (`allowed_url` is omitted) or by any discovery connector (sitemap, RSS, Reddit). | `scripts/discover_rss.py:14`; `services/rss_discovery.py:14,29` | Verified | Medium | Likely | #67 |
| R-28 | The Telegram spider uses synchronous Telethon and `time.sleep` inside a Scrapy callback, which blocks the reactor. `*.session` files are not gitignored. | `surfaceweb/telegram_scraper.py:4,42`; `telegram_spider.py:53-64` | Verified | Medium | Possible | #76: **fixed** (async Telethon, bounded FloodWait, `tests/scraper/test_telegram.py`) |
| R-29 | Possible XSS: scraped URLs are assigned to `href` through the DOM with no scheme check, bypassing React's protections. `graph.tsx` and `collection.tsx` do check the scheme. | `frontend/components/map/LeafletMap.tsx:106-107` | Verified | Medium | Possible | #77: **fixed** (shared `safeExternalUrl` helper, `frontend/lib/safeUrl.test.mjs`) |
| R-30 | `DLQPipeline` returns `None` instead of raising `DropItem`, so items are not dropped and later stages receive `None`. | `services/processing/parser/pipelines.py:217` | Verified | Low | Certain | #78: **fixed** (dead-letter write + `DropItem`, `tests/scraper/test_dlq_pipeline.py`) |
| R-31 | API proxy: `..` segments pass the allowlist regex and normalise to `/api/v1/`. The impact is low because the base URL is fixed. The body is forwarded without content validation. | `frontend/pages/api/backend/[...path].ts:11-26` | Verified | Low | Possible | #41 |
| R-32 | The tile proxy is open to anyone and sends `Cache-Control: public`, so it could be abused as a free tile relay (OSM usage policy). | `frontend/pages/api/map-tile/[...tile].ts:19` | Verified | Low | Possible | #53 |
| R-33 | The k8s manifest is broken: the Service selector doesn't match the pods, the image is `api:latest`, and it points to `osint-kafka`/`osint-redis`, which aren't defined. | `k8s/base/api-deployment.yaml:9-32` | Verified | Low (unused) | Certain | #43 |
| R-34 | `models/ocr` sends text to Google Translate (data leaves the machine), hides failures with a bare `except`, and leaves temp frames behind. NER and OCR paths only line up when run from `models/ocr`. | `models/ocr/translator.py:1,16`; `video_ocr.py:26-28`; `models/ner/main.py:7` | Verified | Medium (privacy) | Possible | #55, #71 |
| R-35 | The TUI only talks to the V1 API (`/v1/...`), not the active backend (`/api/v1`). | `tui/app/main.py:80-138`; `core/config.py:9` | Verified | Low | Certain | #42 |
| R-36 | Redis dedupe TTL is applied to the whole set, so each new URL extends every URL's expiry. | `services/storage/shared/redis_dedupe.py` (`is_new_url`, `is_new_content`) | Verified | Low | Certain | #69 |
| R-37 | Repository hygiene: `test_layer1.db` (405 KB) and 2.2 MB of root screenshots are tracked; 5 empty placeholder modules; create-next-app scaffold; three conflicting requirement files; `pytest` and `minio` in the runtime image. | `git ls-files` | Verified | Low | Certain | #59, #42 |
| R-38 | No CI. Tests, lint and build are not enforced on PRs. | no `.github/workflows/` | Verified | High | Certain | #63 |

**Severity summary:** 1 critical (R-01); 12 high (R-02, R-03, R-04, R-05, R-10, R-12, R-16, R-17, R-22, R-24, R-26, R-38);
the rest medium or low. **Untracked:** R-01, R-28, R-29, R-30.

---

## 8. Documentation-vs-code discrepancies

| Document claim | Reality |
|---|---|
| PROJECT_STATE: "removed legacy NER/Kafka pipelines from default spider startup so collection does not require … Kafka" | `pipelines.py:5` imports Kafka at module level, and `scrapy.cfg` loads that module (R-20). |
| PROJECT_STATE: "Full `.venv` regression suite: 29 passed" | 34 passed at `ca69a0e`. |
| README: MinIO volume "retained for recovery" and "legacy" | `minio` is still a runtime dependency and `object_store.py` defaults to MinIO credentials. No Compose service uses it. |
| README: latest audit result is in `artifacts/source_audit_217_final.json` | `artifacts/*.json` is gitignored, so the cited evidence is missing from every clone. |
| README / PROJECT_STATE: "Frontend production build passes" | Only in a working tree that has the untracked `frontend/lib/api.ts` (R-01). |
| Workstream plan 01, Task 1/2: modify `backend/app/routes/dashboard_routes.py` | That file is empty and never included. Overview routes live in `main.py`. |
| Spec §2: "frontend investigation/graph/map/timeline … components" are an existing foundation | There is no backend investigation model. The "investigation" UI shows a watchlist, and the V1 investigation service uses seeded demo data (R-25). |
| README "Security boundaries": "Ownership and role checks protect … Layer 5 record reads" | Reads are protected, but the Layer 5 **write** `/deduplicate` is not (R-03). |
| `ARCHITECTURE.md`, `GRAPH_SCHEMA.md`, `Neo4j_Setup.md` | They describe Neo4j/graph infrastructure, which is dead code (`neo4j_client.py` has no importers). |

---

## 9. Recommended next steps

1. **Fix R-01 immediately.** Un-ignore and commit `frontend/lib/api.ts`. Until this is done, nobody can build the frontend
   from a clone. It is a one-file change, separate from this documentation PR.
2. **#63 CI first.** A minimal workflow that runs the §6 commands on PRs, so the baseline cannot regress silently.
3. **#41 → #42.** Use §3 and §5 as the input. Split `main.py` into routers, delete the items classified
   **remove**, and deprecate the V1 stack. Start with the zero-reference removals listed in §3.
4. **Security quick wins (#58, #47):** R-02, R-03, R-04, R-05. Each fix needs a regression test first.
5. **Collection correctness (#68, #69):** R-14, R-15, R-16, R-17 before any adapter expansion.
6. **#44:** remove demo seeding from runtime paths (R-10) before building more command-center read models.
7. **#47:** replace the `create_all` migration with a real, reversible Alembic baseline (R-22).
8. **File issues for the UNTRACKED risks** R-01, R-28, R-29, R-30, if the maintainers agree.

---

## 10. Reproduce this inventory

Run from the repository root with the project virtualenv. Every command is read-only, except that tests
write temporary SQLite files under `/tmp`.

```bash
git rev-parse --short HEAD
.venv/bin/python --version; node --version; npm --version

# Entry points
grep -nE "command:|dockerfile:|image:" docker-compose.yml docker-compose.v1.yml
grep -nE "^(FROM|CMD|COPY)" Dockerfile Dockerfile.v1 backend/Dockerfile frontend/Dockerfile
cat scrapy.cfg backend/run.py

# Import graph (who imports what)
grep -rln --include='*.py' -E "^\s*(from|import) services(\.|\s)" backend scripts tests tui models
grep -rln --include='*.py' -E "^\s*(from|import) backend\." scripts tests services tui models
grep -rn  --include='*.py' "trinetra:collection:jobs\|:queue:" backend services

# Untracked-but-needed and empty tracked files
git ls-files --others --ignored --exclude-standard | grep -E "\.(py|ts|tsx)$" | grep -v node_modules
git ls-files -z | xargs -0 -I{} sh -c '[ -s "{}" ] || echo "{}"'

# Tests and builds
PYTHONPATH=. TESTING=true .venv/bin/python -m pytest -q backend/tests tests/test_layer3.py tests/test_layer5.py tests/test_security_audit.py
PYTHONPATH=. .venv/bin/python -m pytest -q -rs
PYTHONPATH=. .venv/bin/python -m pytest --collect-only -q | grep "::" | cut -d: -f1 | sort | uniq -c
PYTHONPATH=. .venv/bin/python -m compileall -q backend/app tests scripts services tui models
PYTHONPATH=. .venv/bin/scrapy list
(cd frontend && npx eslint . && npm run build)
docker compose config -q && docker compose -f docker-compose.v1.yml config -q

# Clean-clone frontend build (R-01)
git clone -q --depth 1 "file://$PWD" /tmp/trinetra-clean
ln -s "$PWD/frontend/node_modules" /tmp/trinetra-clean/frontend/node_modules
(cd /tmp/trinetra-clean/frontend && npx next build --webpack)   # expect: Cannot find module '@/lib/api'
```

**R-02 reproduction**, as run for this baseline:

1. Point `DATABASE_URL` at an empty SQLite file and open `backend.app.main:app` with FastAPI `TestClient`.
2. Register a user and call `GET /api/v1/overview`. This creates a demo watchlist (R-10).
3. Call `backend.app.db.seed.seed_database_if_empty(db)` to attach a demo `CanonicalRecord`.
4. Call `GET /api/v1/records/{record_id}/similarities` as that user.

Observed: HTTP 500.
