# Requirements Catalogue

- **Issue:** #27
- **Status:** draft
- **Baseline:** code at `2dc7bc8` (`dev`), evidence from the [#25 inventory](../architecture/inventory/2026-12-12-repository-baseline.md)

**Status key:**
- **Exists:** verified working; the evidence is given.
- **Partial:** code exists, but a cited defect or gap means the requirement isn't met.
- **Not started:** no working implementation.

**Release:** see the [release plan](2026-12-12-release-plan-and-gates.md).
**Depends on:** the requirements (short IDs, without the `FR-` prefix) and ADRs that must be met first. A script checks
that every dependency exists, that there are no cycles, and that nothing depends on a requirement planned for a later release.
**Personas:** AN analyst, INV investigator, ADM administrator, OPS operator, VIEW viewer.

## Functional requirements by product area

Area numbers follow the spec, §5.

### Area 1: Intelligence command environment

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-CMD-01 | The command center shows counts, recent evidence, collection status and watchlist/case summaries, **all derived from authoritative data**, each with a freshness timestamp | AN, INV, VIEW | R1 | **Partial.** `/overview` and the UI exist (`backend/tests/test_overview.py`), but they write demo data on read (R-10) and show no freshness | API tests for no-data, partial and populated states; a test that no data is fabricated | #44 | EVD-01, COL-04, SEC-02, PLT-01 |
| FR-CMD-02 | Empty, stale and partially failed sections are labelled as such; activity is never invented | AN, VIEW | R1 | **Not started.** The demo seeder fills empty databases (R-10) | Tests with an empty database and with one dependency down | #44 | CMD-01 |
| FR-CMD-03 | Lineage view from an evidence record to its source, feed and entry | AN | R1 | **Partial.** `GET /overview/lineage/{id}` and `graph.tsx` exist, without tests | API and component tests | #44, #45 | EVD-02 |
| FR-CMD-04 | Pipeline and source health visible, with the last success and failure reason | AN, ADM, OPS | R1 | **Partial.** `PipelineHealth` UI and `SourceHealth` exist, but any analyst can write health data (R-08) | Role-matrix tests | #44, #69 | COL-04, SEC-03 |
| FR-CMD-05 | Situation feed of reviewed events, keeping source claims, observations, assessments and AI suggestions distinct | AN, INV | R2 | **Not started** | Labelling tests (epic #14) | #44 | INT-01 |

### Area 2: Intelligence collection

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-COL-01 | Watchlist CRUD, validation, compilation to a versioned monitoring profile, query preview, and lifecycle (activate, pause, archive) | AN, ADM | R1 | **Exists** (`backend/tests/test_layer1.py`). Gap: PATCH leaves orphaned entity and location rows (R-09) | Existing test plus a PATCH regression test | #41 | SEC-02 |
| FR-COL-02 | Every source is registered with a policy (allowed domains, robots, rate limit, schedule) before any collection | ADM | R1 | **Partial.** The registry, importer and audit exist (`tests/test_layer3.py`). Robots isn't enforced in discovery (R-27); rate limits are unused | Policy denial tests | #67 | SEC-03 |
| FR-COL-03 | Hardened fetch: SSRF-safe, size-bounded, redirect-validated, HTTP-status-aware | ADM | R1 | **Partial.** The SSRF guard exists (`tests/test_layer3.py`), with gaps: DNS rebinding and an empty allowlist allow any host (R-12, R-13); HTTP status is ignored (R-14) | SSRF and status regression tests | #67 | COL-02 |
| FR-COL-04 | Scheduled collection runs repeatedly, through registered workers, with idempotent retries, and is observable | AN, ADM, OPS | R1 | **Partial.** Plans and jobs exist, but scheduling never repeats (R-16), the Celery task is a stub (R-17) and the queue has no consumer (R-18) | Scheduler and worker integration tests | #69 | COL-02, COL-03 |
| FR-COL-05 | Authorised RSS and web adapters, with the outcome recorded and failures bounded (no retrying forever) | ADM | R1 | **Partial.** The RSS endpoint exists, but network errors return 500 (R-15) and the web adapter is unused | Adapter fixture tests | #68 | COL-03, COL-04 |
| FR-COL-06 | Document, API and media adapters behind the same contract | ADM | R2 | **Not started** | Adapter contract tests | #68 | COL-05 |
| FR-COL-07 | Desktop can monitor, pause and cancel authorised jobs, with server-side authorization | AN, ADM | R1 | **Not started** | Authorization tests | #69 | COL-04, SEC-02, DSK-01 |

### Area 3: Evidence and data foundation

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-EVD-01 | Original bytes are preserved, never overwritten, and SHA-256 hashed, with read-after-write verification | AN, INV | R1 | **Exists** for RSS evidence (`tests/test_layer3.py`, `backend/tests/test_evidence_store.py`, `test_evidence_integrity.py`; #45). Gap: empty 304 bodies are stored as evidence (R-14) | Hash and integrity tests | #45 | COL-05 |
| FR-EVD-02 | Provenance on every item: source, collector and version, collection time, URL and redirect chain | AN | R1 | **Exists** (`collection_provenance` table, multi-source references; `tests/test_layer3.py`, `backend/tests/test_evidence_lineage.py`) | Contract test | #45 | COL-05 |
| FR-EVD-03 | Exact deduplication into reversible clusters that keep every source's provenance | AN | R1 | **Partial.** `tests/test_layer5.py` passes, but `/similarities` returns 500 (R-02), dedup has an IDOR and isn't scoped per tenant (R-03), and representative selection is N+1 (R-21) | Regression tests for R-02 and R-03 | #47 | EVD-01, SEC-02 |
| FR-EVD-04 | Evidence vault view: search and filter by source, time, watchlist and case, with bounded pagination | AN, INV | R1 | **Partial.** The collection page lists raw outputs; there is no case filter or search | API and UI tests | #45, #44 | EVD-02, SEC-02, PLT-01 |
| FR-EVD-05 | Quality annotations shown as data quality, not as intelligence confidence | AN | R1 | **Exists** (`/records/{id}/quality`; `tests/test_layer5.py`) | Existing test | #47 | EVD-01 |
| FR-EVD-06 | Secure upload: type validation, quarantine, safe preview, size limits | AN, INV | R2 | **Not started.** The V1 upload is unsafe and is not counted (R-24) | MIME-spoofing and oversized-file tests | #46 | EVD-01, SEC-02 |
| FR-EVD-07 | Reversible, tested Alembic migrations from an empty database and from a representative existing database | OPS | R1 | **Partial.** Real baseline plus `0002`, upgrade/downgrade tested on SQLite and PostgreSQL, including adopting a pre-#45 database (`backend/tests/test_migrations.py`; #45). Gap: not yet run in CI (#63) | Upgrade and downgrade tests in CI | #47 | PLT-06 |
| FR-EVD-08 | Near-duplicate detection (SimHash, MinHash) that never merges automatically | AN | R2 | **Not started** | Tests with the same text from different sources | #47 | EVD-03 |

### Area 4: Intelligence analysis (including geospatial and temporal)

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-INT-01 | Canonical entities, events, claims and relationships, each linked to supporting evidence | AN, INV | R2 | **Not started.** The `entities` table serves watchlists only | Schema and contract tests | #48 | EVD-02, EVD-07 |
| FR-INT-02 | Explainable entity-resolution candidates with an analyst review step; never a destructive merge | AN | R2 | **Not started** | Homonym and conflict tests | #49 | INT-01 |
| FR-INT-03 | A graph view and link analysis that respects authorization and can be rebuilt from PostgreSQL | AN, INV | R2 | **Not started.** The Neo4j helpers are dead code | Graph IDOR tests | #50 | INT-01, SEC-02 |
| FR-INT-04 | Permission-filtered search across evidence, entities and cases | AN, INV | R2 | **Not started** | Search IDOR tests | #50 | INT-01, SEC-02 |
| FR-INT-05 | Map of evidence and watchlist locations, with provenance and uncertainty; approximate locations never shown as exact | AN, INV | R1 | **Partial.** A Leaflet map of watchlist locations exists, and source links are scheme-checked (#77, `npm test`). Gaps: the tile proxy is open (R-32); no uncertainty model | Component tests; R-29 fix | #53 | EVD-02, COL-01, SEC-02 |
| FR-INT-06 | Timeline with time semantics (observed, reported, collected) and bounded windows | AN, INV | R1 (evidence); R2 (events) | **Partial.** The `OperationalTimeline` component exists, without time semantics or tests | API and UI tests | #53 | EVD-02 |
| FR-INT-07 | Multilingual text handling and translation as reviewable derivatives | AN | R3 | **Not started.** `models/ocr` is experimental and sends text to a third party (R-34) | Derivative-provenance tests | #55 | EVD-01, AI-01 |

### Area 5: Investigation management

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-INV-01 | Durable cases with a lifecycle (open, active, closed, archived) | INV | R1 | **Not started.** The V1 in-memory demo is not counted (R-25) | Lifecycle tests | #51 | SEC-03, PLT-01 |
| FR-INV-02 | Case membership; revoking it takes effect on the next request | INV, ADM | R1 | **Not started** | Revocation tests | #51, #58 | INV-01, SEC-02 |
| FR-INV-03 | Link evidence to cases without copying or changing it | INV | R1 | **Not started** | Evidence-immutability tests | #51 | INV-01, EVD-01 |
| FR-INV-04 | Notes and hypotheses stored and shown separately from source evidence | INV, AN | R1 | **Not started** | Labelling tests | #51, #52 | INV-01 |
| FR-INV-05 | Case timeline, map and graph workspace | INV | R2 | **Not started** | UI tests | #52 | INV-03, INT-03, INT-05, INT-06 |
| FR-INV-06 | Case tasks, an activity history and conflict handling for concurrent edits | INV | R2 | **Not started** | Concurrency tests | #51, #56 | INV-01, SEC-04 |

### Area 6: Risk and situation assessment

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-RSK-01 | Analyst-authored assessments (situation, risk, confidence), labelled as assessments and linked to evidence | AN, INV | R2 | **Not started** | Labelling tests | #48, #51 | INT-01, INV-03 |
| FR-RSK-02 | Source reliability and information-gap notes, without uncalibrated probability claims | AN | R3 | **Not started** | Review | #48 | RSK-01 |
| FR-RSK-03 | Change and early-warning indicators from watchlist rules; informational only | AN | R3 | **Not started** (`alert_rules` table only) | Rule tests | #44 | COL-01, CMD-05 |

### Area 7: AI intelligence assistant

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-AI-01 | Provider-neutral AI service; model and configuration recorded on every output | AN | R3 | **Not started** | Contract tests | #54, #71 | PLT-01, SEC-02 |
| FR-AI-02 | Retrieval only from evidence the user is authorised to see | AN | R3 | **Not started** | Context-leak tests | #54 | AI-01, INT-04 |
| FR-AI-03 | Every factual answer cites evidence, or the assistant abstains; source text is treated as untrusted (prompt-injection tests) | AN, INV | R3 | **Not started** | Evaluation set; injection tests | #55 | AI-02 |
| FR-AI-04 | Suggestions stay unconfirmed until an analyst accepts them; the review is audited | AN | R3 | **Not started** | Review-flow tests | #55 | AI-03, SEC-04 |

### Area 8: Collaboration and reporting

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-RPT-01 | Report builder in which every factual statement cites accessible evidence | INV | R3 | **Not started** | Citation tests | #57 | INV-04, SEC-02 |
| FR-RPT-02 | AI-generated text is labelled and needs analyst approval | INV | R3 | **Not started** | Labelling tests | #57 | RPT-01, AI-04 |
| FR-RPT-03 | Review, approval and export workflow, audited; exports exclude inaccessible or unapproved evidence | INV, ADM | R3 | **Not started** | Export tests | #57, #60 | RPT-01, SEC-04 |
| FR-RPT-04 | Annotations, assignments and team activity on cases | INV, AN | R3 | **Not started** | UI and API tests | #56 | INV-02 |

### Area 9: Security, governance and compliance

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-SEC-01 | Authentication with secure password storage, short-lived tokens and rate-limited login | all | R1 | **Partial.** JWT auth exists, but all users share one password salt (R-04), the secret defaults are insecure (R-05) and login has no rate limit (R-07) | Security tests | #58 | SEC-06, ADR-0010 |
| FR-SEC-02 | Server-side object authorization on every read, write, search, export, graph and map path | all | R1 | **Partial.** Ownership checks exist (`tests/test_security_audit.py`), but `/deduplicate` has an IDOR (R-03), health and heartbeat writes are open (R-08) and lists filter after `LIMIT` (R-11) | An IDOR test matrix | #58 | SEC-01 |
| FR-SEC-03 | Role model of ADMIN, INVESTIGATOR, ANALYST and VIEWER; viewers are read-only | ADM | R1 | **Partial.** ADMIN, ANALYST and VIEWER exist; there is no investigator role | Role-matrix tests | #58 | SEC-01 |
| FR-SEC-04 | Audit log of sensitive reads, writes, permission changes and exports | ADM | R1 (core); R4 (complete) | **Partial.** `audit_logs` covers watchlists only (R-23) | Audit coverage tests | #60 | SEC-01 |
| FR-SEC-05 | Classification, retention and legal hold, configurable with no hard-coded taxonomy, and dry-runnable | ADM | R4 | **Not started** | Retention dry-run tests | #60 | SEC-04, EVD-07 |
| FR-SEC-06 | Secrets never stored in plaintext or written to logs; no insecure defaults accepted outside development | OPS | R1 | **Partial.** Default secrets are accepted (R-05); a YouTube key can leak (R-26); `.env.local` leaks into images (R-06) | Startup-guard and log-scan tests | #58, #59 | — |

### Area 10: Platform and infrastructure

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-PLT-01 | Versioned API contracts (OpenAPI) with error and pagination semantics, shared by the desktop and web clients | — | R1 | **Partial.** `/api/v1` contract pinned: OpenAPI snapshot `contracts/openapi/v1.json`, error envelope, request IDs, `/meta` version endpoint, pagination on 3 lists (`backend/tests/test_api_contract.py`, #41). Gaps: untyped response schemas; R-11 lists unpaginated; domains not yet modularised | Contract tests | #41 | PLT-02 |
| FR-PLT-02 | One canonical runtime path per domain; legacy paths deprecated or removed | — | R1 | **Not started.** The duplicate-path map is in #25 §5 | Reference audit | #42 | PLT-06 |
| FR-PLT-03 | Deployment profiles: connected server (Compose) and standalone (Podman/Quadlet) | OPS | R1 (server); R2 (standalone) | **Partial.** Compose works (verified natively); there is no standalone profile | Deployment smoke tests | #43 | PLT-06 |
| FR-PLT-04 | Backup and restore of the database and evidence objects, with consistency checks | OPS | R1 | **Not started** | A restore drill | #64 | EVD-07 |
| FR-PLT-05 | Observability: structured logs, health and readiness for every service, metrics, alerts | OPS | R1 | **Partial.** Only `/health` on the API | Health tests | #64 | — |
| FR-PLT-06 | CI on every PR: tests, lint, build, dependency and vulnerability scans | — | R0 | **Not started.** There is no CI (R-38) | CI run | #63 | — |
| FR-PLT-07 | A secure extension and plugin framework | ADM | Later (R4+) | **Not started** | — | #70 | PLT-01, SEC-02 |

### Desktop surface (epics #10, #11)

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-DSK-01 | A native desktop app on macOS and Linux (x86_64, arm64), connected to a TRINETRA server | AN, INV | R1 | **Not started** (ADR-0002 accepted, evidence pending) | #32 criteria; #65 | #29, #32 | PLT-01, SEC-01, ADR-0002 |
| FR-DSK-02 | Workspace navigation, a command palette, notifications, and session restore after restart | AN, INV | R1 | **Not started** | UI tests | #29, #30, #31 | DSK-01 |
| FR-DSK-03 | Credentials in the OS keychain only | all | R1 | **Not started.** The web build uses `sessionStorage` | Secret-scan test | #33 | DSK-01 |
| FR-DSK-04 | Restricted IPC: web content can't invoke host commands outside an allowlist | — | R1 | **Not started** | IPC security tests | #32, #33 | DSK-01 |
| FR-DSK-05 | Signed, notarized installers and signed self-updates with rollback | OPS | R1 | **Not started** | Update tests (ADR-0007) | #34 | DSK-01, ADR-0007 |
| FR-DSK-06 | Long-running work never freezes the UI; loading, cancel and failure states are visible | AN | R1 | **Not started** | UI tests | #29 | DSK-01 |

### TRINETRA OS surface (epic #12)

| ID | Requirement | Personas | Release | Current status (evidence) | Verification | Owner | Depends on |
|---|---|---|---|---|---|---|---|
| FR-OS-01 | Reproducible bootable image from versioned source (x86_64 first) | OPS | R2 | **Not started** (ADR-0003 accepted, evidence pending) | Reproducibility check | #35, #36 | ADR-0003 |
| FR-OS-02 | Installer with mandatory LUKS2 encryption and Secure Boot on | OPS | R2 | **Not started** | Install tests | #37 | OS-01 |
| FR-OS-03 | First-run setup (connect to a server, or standalone) with no public internet needed | OPS | R2 | **Not started** | Offline first-run test | #37, #38 | OS-01, PLT-03 |
| FR-OS-04 | A locked-down TRINETRA analyst session and an optional kiosk mode | AN, OPS | R2 | **Not started** (ADR-0004 accepted, evidence pending) | Lockdown tests | #38 | OS-01, DSK-01, ADR-0004 |
| FR-OS-05 | Signed atomic updates with automatic rollback after a failed boot | OPS | R2 | **Not started** | Rollback test | #40 | OS-01, DSK-05, ADR-0007 |
| FR-OS-06 | Recovery mode that preserves evidence or warns explicitly | OPS | R2 | **Not started** | Recovery test | #37, #40 | OS-02 |
| FR-OS-07 | Least-privilege service accounts, managed services and a system control center | OPS | R2 | **Not started** | Security review | #39, #73 | OS-01, PLT-03 |
| FR-OS-08 | Local OS user profiles with per-user data isolation | OPS, ADM | R3 | **Not started** | Isolation tests | #72 | OS-04 |

## Non-functional requirements

Targets marked *(proposed)* need product-owner confirmation.

### Accessibility

| ID | Requirement | Release | Verification |
|---|---|---|---|
| NFR-ACC-01 | Core journeys (J-AN-1 to 4, J-INV-1, J-ADM-1) meet **WCAG 2.2 AA** | R1 | Automated checks (axe) plus a manual audit |
| NFR-ACC-02 | Every core journey works keyboard-only, with visible focus | R1 | Scripted keyboard walkthrough |
| NFR-ACC-03 | Usable with VoiceOver (macOS) and Orca (Linux) | R1 (macOS, Linux); R2 (TRINETRA OS) | Manual screen-reader test |
| NFR-ACC-04 | Works at 200% scaling and on HiDPI screens; respects reduced motion; colour is never the only signal (map, health) | R1 | Visual test matrix |

### Offline and connectivity

From ADR-0006.

| ID | Requirement | Release | Verification |
|---|---|---|---|
| NFR-OFF-01 | When the server is unreachable, the desktop says so clearly. Recently viewed data may be shown read-only and marked stale. **No writes while offline.** | R1 | Disconnect test |
| NFR-OFF-02 | The local cache exists only on encrypted disks, is bounded, and is cleared on logout or a server/account change | R1 | Cache tests |
| NFR-OFF-03 | Standalone mode gives full functionality with no server and no internet (Linux, TRINETRA OS) | R2 | Standalone smoke test |
| NFR-OFF-04 | Offline evidence packages for export and import between installs, with provenance kept | R3 | Round-trip test |

### Data handling

| ID | Requirement | Release | Verification |
|---|---|---|---|
| NFR-DATA-01 | Original evidence is immutable; derivatives (parsed, translated, AI) are stored separately and traced to their source and processor version | R1 | Contract tests. Implemented in #45: `derived_artefacts`, ORM immutability guards (`backend/tests/test_evidence_lineage.py`) |
| NFR-DATA-02 | TLS for all client-server traffic; encryption at rest via mandatory full-disk encryption on desktops and encrypted volumes on servers *(proposed)* | R1 | Config audit |
| NFR-DATA-03 | PostgreSQL is the single authority; no feature may silently fork records | R1 | Architecture review |
| NFR-DATA-04 | Map tiles and other third-party calls don't leak analyst areas of interest (tiles served through the server) | R1 | Network capture test |
| NFR-DATA-05 | Exports and sensitive reads are audited | R1 (core); R4 | Audit tests |

### Performance

Targets apply on reference hardware and a reference dataset *(proposed)*: 100,000 evidence records, 1,000 watchlist
locations, 20 concurrent users per server.

| ID | Requirement | Target *(proposed)* | Release |
|---|---|---|---|
| NFR-PERF-01 | Desktop cold start to an interactive command center | ≤ 3 s | R1 |
| NFR-PERF-02 | Desktop idle memory | ≤ 400 MB | R1 |
| NFR-PERF-03 | API list and search endpoints, p95 latency | ≤ 500 ms | R1 |
| NFR-PERF-04 | Map pan/zoom and table scroll | frames ≤ 50 ms | R1 |
| NFR-PERF-05 | All list endpoints are bounded and paginated; no N+1 queries on hot paths | 100% of list endpoints | R1 |
| NFR-PERF-06 | Time from new evidence collected to visible in the command center | ≤ 60 s | R1 |

### Reliability

| ID | Requirement | Target *(proposed)* | Release |
|---|---|---|---|
| NFR-REL-01 | Connected server availability (excluding announced maintenance) | 99.5% monthly | R1 |
| NFR-REL-02 | Backups: recovery point and recovery time objectives | RPO ≤ 24 h, RTO ≤ 4 h, with a quarterly restore drill | R1 |
| NFR-REL-03 | Upgrades are reversible (migrations with downgrade) or explicitly forward-only with a mandatory backup | 100% of releases | R1 |
| NFR-REL-04 | A failed source or worker never stops other collection; retries are bounded and idempotent | — | R1 |
| NFR-REL-05 | Disk exhaustion stops ingestion safely before evidence integrity is at risk | — | R2 |

### Support

| ID | Requirement | Target *(proposed)* | Release |
|---|---|---|---|
| NFR-SUP-01 | Published support matrix: OS versions, architectures, hardware | Per `../architecture/desktop-os/support-matrix.md` | R1 |
| NFR-SUP-02 | Release channels `stable` and `beta`; each stable release supported until the next one plus 3 months | — | R1 |
| NFR-SUP-03 | Critical security fixes released within 7 days of confirmation; high within 30 days | — | R1 |
| NFR-SUP-04 | Each release ships notes, an SBOM, checksums, and upgrade and recovery instructions | 100% of releases | R1 |
| NFR-SUP-05 | Operator runbooks for install, upgrade, backup and restore, incidents and key rotation | — | R1 (server); R2 (OS) |

### Safe use

| ID | Requirement | Release | Verification |
|---|---|---|---|
| NFR-SAFE-01 | Collection only from registered, policy-approved sources; no bypass of CAPTCHAs, paywalls, logins or robots | R1 | Policy tests (#67) |
| NFR-SAFE-02 | No targeting, weapon-control, route-planning or engagement features; map and timeline are informational only | all | Design review at every gate |
| NFR-SAFE-03 | AI output is always labelled and never promoted to fact without analyst review | R3 | Labelling tests |

## Traceability summary

| Release | Functional requirements | Non-functional requirements |
|---|---|---|
| R0 | FR-PLT-06 | — |
| R1 | CMD-01–04, COL-01–05/07, EVD-01–05/07, INT-05/06, INV-01–04, SEC-01–04/06, PLT-01–05, DSK-01–06 | ACC-01–04, OFF-01–02, DATA-01–05, PERF-01–06, REL-01–04, SUP-01–05, SAFE-01–02 |
| R2 | CMD-05, COL-06, EVD-06/08, INT-01–04/06, INV-05/06, RSK-01, PLT-03 (standalone), OS-01–07 | ACC-03, OFF-03, REL-05, SUP-05 |
| R3 | INT-07, RSK-02/03, AI-01–04, RPT-01–04, OS-08 | OFF-04, SAFE-03 |
| R4 | SEC-04 (complete), SEC-05, PLT-07 | DATA-05 (complete) |

**Counts at baseline** (counted from the tables above):

| Status | Count |
|---|---|
| **Exists**, verified | 4. FR-EVD-02 and FR-EVD-05 are clean; FR-COL-01 and FR-EVD-01 each have a noted gap. |
| **Partial** | 20 |
| **Not started** | 47 |
| **Total functional requirements** | 71 |

This baseline is the reason R0 and R1 focus on fixing what already exists.
