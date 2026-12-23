# TRINETRA

Evidence-centric OSINT platform with a staged, auditable pipeline:

~~~text
Layer 1  Watchlists and monitoring profiles
   ↓
Layer 2  Collection planning, scheduling, jobs, policies, dispatch
   ↓
Layer 3  Raw evidence collection, hashing, storage, provenance
   ↓
Layer 4  Canonical-record input seam
   ↓
Layer 5  Data quality, exact deduplication, clustering, representative selection
~~~

## Screenshots

| Overview & Workspace | Operations & Map |
|---|---|
| ![Dashboard 1](Screenshot%202026-09-24%20at%2021.08.58.png) | ![Dashboard 2](Screenshot%202026-09-24%20at%2021.09.27.png) |

The active repository preserves source observations and adds deterministic operational metadata. Intelligence analysis is intentionally outside the current Layer 1–5 path: no NER, event extraction, credibility scoring, knowledge graph, RAG, or LLM analysis.

## Current status

Implemented:

- JWT authentication with ADMIN, ANALYST, and VIEWER access control.
- Watchlist CRUD, lifecycle validation, deterministic requirement parsing, query expansion, and versioned monitoring profiles.
- Source registry, collection plans, schedules, jobs, Redis handoff, Celery dispatch, retry/rate/checkpoint/health foundations.
- Hardened HTTP/SSRF validation, RSS discovery fixtures, explicit RSS collection, SHA-256 preservation, persistent local object storage, and provenance records.
- Layer 5 first slice: canonical record → quality → raw/text fingerprints → exact duplicate lookup → cluster → representative → annotation.
- Ownership checks for watchlists, plans, jobs, and record endpoints.
- An analyst overview backed by live counts, recent records, watchlist locations, provenance, activity, and pipeline status.

Current limits:

- Layer 4 is represented by the minimal canonical_records input seam in this checkout.
- Layer 3 currently exposes the explicit RSS execution path; WEB/API/document/media adapters are incomplete.
- Layer 5 currently implements exact raw/text deduplication and basic record-to-source lineage. SimHash, MinHash/LSH, full provenance visualization, media fingerprints, and queue routing remain future work.
- Alembic has an initial local scaffold; production migrations still need to replace metadata-based creation.

## Repository layout

~~~text
backend/
  app/
    main.py                 FastAPI application and current API routes
    core/                   configuration and security
    db/                     SQLAlchemy database, enums, and models
    services/               Layer 1/2/3 service logic
    collectors/             Layer 3 adapters
    security/               SSRF-aware network and HTTP helpers
    dedup/                  Layer 5 quality, fingerprints, clusters, pipeline
    workers/                Celery and scheduler entry points
  alembic/                  database migration scaffold
  requirements.txt          minimal active backend/container dependencies
  Dockerfile

frontend/
  pages/                    Next.js pages for the overview, watchlists, and collection control
  package.json

config/                     source registry and scraper configuration
docs/                       source registry and architecture documentation
scripts/                    source import and RSS discovery commands
tests/                      Layer 3/5/security and fixture-based tests
PROJECT_STATE.md            compact implementation state
docker-compose.yml          local PostgreSQL/Redis/API/worker stack
~~~

The canonical collection code is under `services/ingestion/`: Scrapy spiders, RSS discovery, fetchers, extractors, and source policy. The old top-level `services/crawlers`, `services/scraper`, `services/common`, and `services/shared` aliases were removed. Layer 1–5 API services remain under `backend/`; legacy Kafka/ML processing is not part of the collector command path.

Collection has three deliberate entry points, not duplicate crawlers:

- `services/ingestion/scraper/discovery/connectors/rss.py` discovers candidate URLs.
- `backend/app/collectors/adapters/rss.py` performs the hardened Layer-3 RSS fetch and evidence preservation.
- `services/ingestion/crawlers/spiders/*.py` performs bounded Scrapy page crawling for approved URLs.

They have different responsibilities and share the canonical source/item contracts.

## Docker quick start

Prerequisites:

- Docker Desktop or another Docker Engine with Compose support.

Start from the repository root:

~~~bash
cp .env.example .env
docker compose up --build
~~~

Services:

| Service | Address | Purpose |
|---|---|---|
| backend | http://localhost:8000 | FastAPI API |
| frontend | http://localhost:3000 | Next.js UI |
| postgres | localhost:5432 | System of record |
| redis | localhost:6379 | Queue/cache handoff |
| raw_data volume | internal | Content-addressed raw evidence storage |
| celery | internal | Collection job worker |
| scheduler | internal | Collection schedule process |
| worldwide-worker | internal | Continuous worldwide news/blog/forum collection (opt-in profile `worldwide`) |

Run continuous worldwide collection (live news map). It needs the GeoNames gazetteer data
(`backend/app/geo/data/gazetteer.json.gz`, built by `scripts/build_gazetteer.py` from hand-downloaded GeoNames files)
and refuses to start without it:

~~~bash
docker compose exec -T backend python -m scripts.sync_sources   # registry -> sources table
docker compose --profile worldwide up -d worldwide-worker
~~~

Every 15 s it polls up to 4 due `WORLDWIDE` sources, at most one per host and never sooner than a host's robots.txt
`Crawl-delay`. It honours robots.txt, HTTP 429 and `Retry-After`, polls every 600 s, and backs off after 5 consecutive
failures (doubling, at most 6 h; 24 h for a robots block). Each item becomes evidence, a worldwide record and a placement.

Run the opt-in public-source audit after starting the stack:

~~~bash
docker compose exec -T backend python scripts/import_source_registry.py --seed
docker compose run --rm collector
~~~

The collector checks robots rules, enforces source-domain and response-size limits, stores raw homepage/RSS captures in `raw_data`, and publishes progress to `artifacts/source_audit_live.json`. The authenticated Overview and Collections pages update every 3–10 seconds. Failed or blocked sources are reported rather than silently skipped. This source audit is separate from watchlist collection jobs and does not claim that a fetched page is verified or canonical intelligence.

Development Compose credentials are intentionally local-only. Change them in .env before sharing or deploying.

~~~bash
curl http://localhost:8000/health
~~~

Expected response:

~~~json
{"status":"healthy"}
~~~

Stop the stack:

~~~bash
docker compose down
~~~

Named PostgreSQL and raw-evidence volumes are retained. A legacy MinIO volume is also retained for recovery. Reset local data only when intentional:

~~~bash
docker compose down -v
~~~

## Configuration

Copy .env.example to .env:

~~~env
DATABASE_URL=postgresql+psycopg://trinetra:trinetra@postgres:5432/trinetra
REDIS_URL=redis://redis:6379/0
RAW_OBJECT_ROOT=./data/raw-evidence
JWT_SECRET=replace-with-a-long-random-secret
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60
APP_ENV=development
API_V1_PREFIX=/api/v1
~~~

Never commit real secrets. The backend defaults to SQLite for lightweight local tests when DATABASE_URL is unset; Docker uses PostgreSQL.

## API

Base path: /api/v1

Authentication:

~~~text
POST /auth/register
POST /auth/login
~~~

Watchlists and monitoring profiles:

~~~text
POST   /watchlists
GET    /watchlists
GET    /watchlists/{id}
PATCH  /watchlists/{id}
POST   /watchlists/{id}/validate
POST   /watchlists/{id}/compile
POST   /watchlists/{id}/activate
POST   /watchlists/{id}/pause
POST   /watchlists/{id}/archive
GET    /watchlists/{id}/preview-queries
GET    /watchlists/{id}/monitoring-profile
GET    /watchlists/{id}/audit
~~~

GDELT events (#95; any signed-in role, newest first):

~~~text
GET /gdelt/events?since=&root_code=&quad_class=&country=&actor=&bbox=w,s,e,n&limit=
~~~

Hazard layers (#96): USGS earthquakes, GDACS alerts and NASA EONET events arrive as records with EXACT pins on
`/news/map` (`source_class=ALERT`). NASA FIRMS fire detections are listed separately (any signed-in role, newest first,
kept 14 days; `confidence` is the minimum kept). FIRMS needs `FIRMS_MAP_KEY` in the environment; without it the worker
never polls FIRMS.

~~~text
GET /hazards/fires?since=&bbox=w,s,e,n&confidence=low|nominal|high&limit=
~~~

Command center read models (#102; any signed-in role). Hotspots are scored grid cells of recent GDELT events,
reinforced by FIRMS fires (formula `hotspots-v1`, documented in `backend/app/services/hotspots.py`). The alert feed
lists GDELT material conflicts, red and orange GDACS/USGS alerts, and fires of 100 MW or more, most severe and newest
first, paged with `offset`. The overview shows both: a live alert ticker and a hotspots panel.

~~~text
GET /hotspots?window_hours=48&cell=2&limit=12&include_fires=true
GET /alerts?hours=24&limit=40&offset=0
~~~

Layer 2 collection control:

~~~text
POST /sources
GET  /sources
GET  /collectors
POST /collectors/heartbeat

POST /collection-plans
GET  /collection-plans
GET  /collection-jobs
POST /collection-jobs/{id}/dispatch
POST /collection-jobs/{id}/celery-dispatch
POST /sources/{id}/health
~~~

Layer 3 explicit RSS path:

~~~text
POST /collection-jobs/{id}/collect/rss
~~~

Layer 5 processing and reads:

~~~text
POST /records/{id}/deduplicate
GET  /records/{id}/quality
GET  /records/{id}/duplicates
GET  /records/{id}/similarities
GET  /duplicate-clusters/{id}/members
~~~

Protected endpoints require a bearer token from registration or login. Non-admin users can access only records and collection resources connected to their own watchlists. VIEWER is read-only.

The Overview UI at `http://localhost:3000` uses the same auth token and a same-origin API proxy. Create an account from the sign-in screen, then create a watchlist with optional coordinates. The map, counts, recent evidence, and lineage show database records only; a new database correctly starts with empty states. The current backend has no investigation or confidence model, so the right panel focuses on a watchlist and record quality is not presented as intelligence confidence.

~~~text
GET /overview
GET /overview/lineage/{record_id}
~~~

## Typical workflow

1. Register or log in.
2. Create a watchlist as ANALYST.
3. Validate it, compile a monitoring profile, and activate it.
4. Register enabled sources as ADMIN.
5. Create collection plans for the active profile.
6. Dispatch a generated job.
7. For a trusted configured RSS source, run the explicit RSS collection endpoint.
8. Submit a Layer 4 canonical record to the Layer 5 deduplication endpoint.
9. Read its quality annotation, cluster membership, and representative assignment.

Collection and deduplication are non-destructive: raw evidence, canonical records, provenance, and duplicate observations remain preserved.

## Source registry tools

The approved source document is docs/source_registry.md. Import it into the version-controlled manifest:

~~~bash
python scripts/import_source_registry.py docs/source_registry.md
~~~

The importer writes config/source_registry.yaml and reports parsed, merged, missing, and invalid entries. Tracking parameters are removed and URLs are canonicalized; missing URLs are disabled rather than guessed.

RSS discovery supports bounded runs:

~~~bash
python scripts/discover_rss.py --source SRC-PIB
python scripts/discover_rss.py --sector NEWS --limit 20
python scripts/discover_rss.py --all-enabled --limit 20
~~~

Audit and preserve every enabled registry base URL, including discovered RSS feeds:

~~~bash
PYTHONPATH=. python scripts/audit_source_registry.py --rss
~~~

The command writes `artifacts/source_audit.json` and content-addressed raw objects under `/tmp/trinetra-registry-evidence` by default. It checks robots policy, uses the hardened SSRF-aware client, caps workers, and records failures without aborting the full run.

The current supplied registry contains 218 parsed links, merged into 217 unique canonical sources (one duplicate merged; no invalid or missing URLs). The latest bounded audit result is recorded in `artifacts/source_audit_217_final.json`: 167 collected, 12 HTTP-forbidden, 4 robots/policy blocked, and 34 transport/configuration failures. Forbidden, robots-blocked, TLS, DNS, timeout, oversized-response, and unapproved-redirect results are reported rather than bypassed.

Tests use local RSS and autodiscovery fixtures. Check robots and usage policies before broad discovery against third-party sites.

## Running Trinetra (Local vs Docker)

Trinetra can be run in two modes: **Locally** (ideal for active development and instant hot-reloading of code changes) or **via Docker** (ideal for production-like containerized deployment).

---

### Method 1: Running Locally (Recommended for Development)

Running locally without Docker allows instant hot-reloading of both backend and frontend changes.

#### Prerequisites
- Python 3.10+
- Node.js 18+ & npm
- PostgreSQL (optional; defaults to local SQLite if `DATABASE_URL` is unset)

#### Step 1: Configure Environment Variables
```bash
cp .env.example .env
```
*(Ensure `DATABASE_URL` is configured if using PostgreSQL, or leave unset for SQLite).*

#### Step 2: Set up Python Virtual Environment & Install Backend Dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
pip install -r requirements.txt
```

#### Step 3: Start the Backend API Server
```bash
export PYTHONPATH=.
uvicorn backend.app.main:app --reload --port 8000
```
*(The backend starts with no demo data. To load the old demo watchlists, sources, jobs, raw evidence and map locations for local experiments, set `TRINETRA_DEMO_SEED=true` before starting it. Demo rows (raw evidence stored under `test://`) are hidden from the overview, incident and lineage views unless that flag is on; they are never deleted.)*
- Backend API: `http://localhost:8000`
- API Docs: `http://localhost:8000/docs`

#### Step 4: Start the Frontend Development Server
Open a new terminal window/tab:
```bash
cd frontend
npm ci
# If connecting to a custom backend API URL:
export API_INTERNAL_URL=http://127.0.0.1:8000
npm run dev
```
- Frontend Dashboard: `http://localhost:3000`
- **Hot-Reloading:** Any changes made to React components (`frontend/components/`), pages (`frontend/pages/`), or styles will reflect instantly in your browser on save.

---

### Method 2: Running on Docker

Running via Docker Compose spins up PostgreSQL, Redis, Celery workers, Scheduler, Backend API, and Frontend in containerized services.

#### Prerequisites
- Docker Desktop or Docker Engine with Compose support.

#### Step 1: Configure Environment Variables
```bash
cp .env.example .env
```

#### Step 2: Build and Start the Stack
```bash
docker compose up --build
```

#### Services & Ports
| Service | Address | Purpose |
|---|---|---|
| frontend | http://localhost:3000 | Next.js UI |
| backend | http://localhost:8000 | FastAPI API |
| postgres | localhost:5432 | System of record |
| redis | localhost:6379 | Queue/cache handoff |

#### Important Note on Frontend Changes in Docker
The default production Dockerfile for the frontend builds a static production bundle (`npm run build` and `next start`). Because the container does not mount your host's `frontend/` directory as a live volume, **code changes made on your host machine will not automatically appear in the browser** when running via `docker compose up`.

To see frontend changes when using Docker, you have two choices:
1. **Rebuild the container:**
   ```bash
   docker compose up --build frontend
   ```
2. **Switch to Local Dev Mode (Recommended for development):**
   Stop the frontend container (`docker compose stop frontend`), then run the frontend locally via `cd frontend && npm run dev`.

## Local scraper and RSS collection

Install the optional collection stack from the repository root:

~~~bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export PYTHONPATH=.
~~~

Run deterministic checks and bounded sample spiders:

~~~bash
./run_tests.sh
~~~

Run one canonical spider:

~~~bash
.venv/bin/scrapy runspider \
  services/ingestion/crawlers/spiders/news_spider.py \
  -a urls=https://www.bbc.com/ -a max_pages=10 \
  -O artifacts/test_output/news.jsonl
~~~

Run RSS discovery or the source registry audit:

~~~bash
PYTHONPATH=. .venv/bin/python scripts/discover_rss.py --source SRC-PIB
PYTHONPATH=. .venv/bin/python scripts/audit_source_registry.py --workers 4 --rss
~~~

The audit is bounded, respects robots and source policy, validates redirects/SSRF, hashes collected bytes, and records failures. It does not bypass HTTP 403, TLS errors, or robots blocks.

## Docker collection

Start the supported application stack:

~~~bash
docker compose up --build
~~~

The Compose API image intentionally installs only `backend/requirements.txt`. Scrapy is an optional collection dependency and is not silently added to the API runtime. To run a spider in Docker, use a temporary collector container with the repository mounted:

~~~bash
docker run --rm -it \
  -v "$PWD:/app" -w /app \
  -e PYTHONPATH=/app \
  python:3.12-slim bash -lc \
  "pip install --no-cache-dir -r requirements.txt && \
   scrapy runspider services/ingestion/crawlers/spiders/news_spider.py \
   -a urls=https://www.bbc.com/ -a max_pages=10 \
   -O artifacts/test_output/news-docker.jsonl"
~~~

Use Docker Compose for PostgreSQL/Redis/MinIO/API and the bounded collector command for Scrapy. Keep robots, domain, URL-budget, and redirect checks enabled.

## Verification

Run the active Layer 1–5 regression and security tests:

~~~bash
PYTHONPATH=. python -m pytest -q \
  backend/tests/test_layer1.py \
  tests/test_layer3.py \
  tests/test_layer5.py \
  tests/test_security_audit.py
~~~

Other checks:

~~~bash
PYTHONPATH=. python -m compileall -q backend/app tests scripts
cd frontend && npm run lint
cd frontend && npm run build
cd .. && docker compose config
~~~

The tests cover watchlist CRUD, RSS fixtures, hashing/storage paths, exact deduplication, idempotent reruns, ownership checks, and security-oriented URL behavior. Docker image startup additionally requires a running Docker daemon.

Collection smoke verification: `PYTHONPATH=. .venv/bin/scrapy list` loads `blogs`, `frontier`, `images`, `news`, and `telegram`. Network crawling still depends on DNS, outbound network access, source robots policy, and the target site being available; use local fixtures for CI.

## Security boundaries

- Passwords are hashed and JWTs expire using ACCESS_TOKEN_EXPIRE_MINUTES.
- Active API paths use ORM/parameterized database operations.
- Ownership and role checks protect watchlists, plans, jobs, and Layer 5 record reads.
- Outbound HTTP helpers validate schemes, DNS/IP destinations, redirects, ports, timeouts, and response sizes.
- HTTP bodies are bounded before buffering; API lists and cluster scans are bounded and paginated.
- Raw evidence is SHA-256 hashed and stored through the object-store abstraction with provenance.
- The current React UI uses normal rendering; no dangerouslySetInnerHTML, innerHTML, or eval sink is present.

This is a development platform, not a production security certification. Run dependency scanning, backups, secret rotation, container hardening, and external penetration testing before deployment.

## Design constraints

Layer 1–5 deliberately does not include:

~~~text
Kafka, Kubernetes, Neo4j, OpenSearch, Qdrant, ML/LLM analysis,
NER, OCR, ASR, translation, claim/event extraction, credibility scoring,
knowledge graphs, evidence graphs, RAG, or intelligence alert detection.
~~~

The active backend image installs only backend/requirements.txt. The root requirements.txt remains for legacy scraper/model experiments and is not used by the Docker backend image.

## Project state

PROJECT_STATE.md is the compact source of truth for implementation milestones, schema status, thresholds, tests, and known issues. Update it whenever a meaningful layer milestone changes.

## Contributing

All pull requests target the **`dev`** branch; `main` only receives release and hotfix PRs. Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. It covers the branching model, branch naming, Conventional Commits, the required test and lint checks, the security checklist, and repository hygiene rules. Pull requests use the template in `.github/pull_request_template.md`.

## License

TRINETRA is licensed under the **GNU Affero General Public License v3.0** (AGPL-3.0-only); see [LICENSE](LICENSE).
You may use, study, modify and self-host it. If you run a modified version as a network service, you must offer its
users the corresponding source code under the same licence.

TRINETRA includes code ported from [Orodruin](https://github.com/Dev-next-gen/orodruin) (AGPL-3.0, © Léo Camus /
NextGen Labs). [NOTICE](NOTICE) lists the pinned upstream commit and every ported file.
