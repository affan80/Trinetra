# Domain Boundaries and API Contracts

- **Issue:** #41 (epic #13)
- **Status:** **Accepted** for implemented domains, whose contract is pinned by `contracts/openapi/v1.json` and
  `backend/tests/test_api_contract.py`. The resource paths for not-started domains are **proposed**, and each owning issue
  finalises its own by adding it to the OpenAPI snapshot.
- **Conventions:** [api-conventions.md](api-conventions.md): errors, pagination, authentication, request IDs, versioning
- **Compatibility:** [compatibility-and-versioning.md](../compatibility-and-versioning.md)
- **Baseline:** [repository baseline](../inventory/2026-12-12-repository-baseline.md) (#25)

## 1. Ownership rules

1. **Each table has exactly one owning domain.** Only that domain's code writes it. Other domains read through the
   owner's service functions or read models, never with their own SQL against the owner's tables.
2. **One canonical API.** All clients (desktop, web, local services, CLI) use the same `/api/v1` contract. There are no
   client-private endpoints. The legacy `/v1` API is deprecated (compatibility policy §3).
3. **The modular monolith stays.** Domains are modules inside `backend/app`, not separately deployed services. Splitting
   one out, or adding a message broker, needs an accepted ADR ([ADR log](../adr/README.md)).
4. **Cross-domain side effects use domain events** (§4). An event is published in the same transaction as the change.
   An outbox table is added only when a consumer outside the request exists (#69).
5. **Authorization belongs to the owning domain.** Every read model filters by what the caller may see **before**
   limiting and paginating (R-11 is the counter-example).

Today all routes are inline in `backend/app/main.py`. Each domain moves to `backend/app/domains/<domain>/` (router,
service, models) when its owning issue next changes it. Moves are refactors that must leave
`contracts/openapi/v1.json` unchanged. Duplicate legacy paths are consolidated in #42.

## 2. Domain map

**Status key:**
- **Exists:** endpoints exist with tests.
- **Partial:** endpoints exist, but known defects or gaps remain.
- **Not started:** no endpoints.

| # | Domain | Responsibility | Owned tables (today) | Current endpoints (`/api/v1`) | Status | Owner issue |
|---|---|---|---|---|---|---|
| 1 | **Identity** | Accounts, credentials, sessions, roles | `users` | `POST /auth/register`, `POST /auth/login` | Partial: R-04, R-05, R-07; open registration ([ADR-0010](../adr/0010-identity-and-accounts.md)) | #58 |
| 2 | **Workspace** | Command center read models, saved views, preferences, notifications | — (read models only) | `GET /overview` | Partial: writes demo data on read (R-10) | #44, #29, #31 |
| 3 | **Collection** | Watchlists (intelligence requirements), monitoring profiles, sources and policies, plans, schedules, jobs, workers, source health | `watchlists`, `watchlist_*`, `alert_rules`, `monitoring_profiles`, `generated_queries`, `sources`, `collection_policies`, `collection_plans`, `collection_schedules`, `collection_jobs`, `collection_attempts`, `collector_workers`, `source_checkpoints`, `source_health`, `robots_cache` | `/watchlists…` (12 operations), `/sources` (GET, POST), `POST /sources/{id}/health`, `/collectors`, `POST /collectors/heartbeat`, `/collection-plans` (GET, POST), `GET /collection-jobs`, `POST /collection-jobs/{id}/dispatch`, `…/celery-dispatch`, `…/collect/rss`, `/source-audit`, `/source-audit/outputs` | Partial: R-08, R-11, R-14 to R-17 | #67, #68, #69 |
| 4 | **Evidence** | Immutable raw objects, provenance, canonical records, fingerprints, quality, deduplication, lineage | `raw_objects`, `collection_provenance`, `canonical_records`, `record_fingerprints`, `record_quality`, `record_similarities`, `duplicate_clusters`, `duplicate_cluster_members`, `duplicate_overrides`, `derived_artefacts` | `GET /evidence/{evidence_id}`, `…/integrity`, `GET /records/{id}/quality`, `…/duplicates`, `…/similarities`, `POST /records/{id}/deduplicate`, `GET /duplicate-clusters/{id}/members`, `GET /overview/lineage/{record_id}` | Partial: R-02, R-03. Evidence contract: [evidence/README.md](../evidence/README.md) | #45, #46, #47 |
| 5 | **Intelligence** | Canonical entities, events, claims, relationships, resolution, graph, search | `entities` and `entity_aliases` exist but serve watchlists only (Collection uses them until #48 migrates them) | — | Not started | #48, #49, #50 |
| 6 | **Investigations** | Cases, membership, evidence links, notes, hypotheses, tasks | — | — | Not started. The V1 demo is not counted (R-25). | #51, #52 |
| 7 | **Geospatial** | Locations, uncertainty, map and timeline read models | `locations`, `watchlist_locations` (shared with Collection until #53) | `GET /incidents/{wid}`, `GET /source-audit/map` | Partial: no uncertainty model; open tile proxy (R-32) | #53 |
| 8 | **AI** | Provider-neutral inference, retrieval, cited answers, suggestions | — | — | Not started | #54, #55, #71 |
| 9 | **Collaboration** | Annotations, assignments, activity | — | — | Not started | #56 |
| 10 | **Reporting** | Report drafts, citations, approval, export | — | — | Not started | #57 |
| 11 | **Audit** | Append-only record of security-relevant actions; retention and legal hold | `audit_logs` | `GET /watchlists/{id}/audit` | Partial: watchlists only (R-23) | #60 |
| 12 | **System status** | Liveness, readiness, version, worker and adapter status | — (reads Collection's `collector_workers`, `source_health`) | `GET /health` (unversioned), `GET /meta`, `GET /collectors` | Partial: no readiness probe | #64 |

## 3. Proposed resource paths for domains not yet built

These are **proposed**. Each owning issue may refine them, but must follow [api-conventions.md](api-conventions.md) and
add the result to the OpenAPI snapshot. They are listed so the desktop shell (#29, #31) can plan its navigation.

| Domain | Proposed resources | Read models |
|---|---|---|
| Identity | `/users` (admin), `/users/{id}/disable`, `/auth/refresh`, `/auth/logout`, `/me` | — |
| Workspace | `/me/preferences`, `/me/saved-views`, `/notifications` | Command center summary with freshness (FR-CMD-01) |
| Intelligence | `/entities`, `/entities/{id}/candidates`, `/events`, `/claims`, `/relationships`, `/search` | Graph neighbourhood, search index (rebuildable from PostgreSQL) |
| Investigations | `/cases`, `/cases/{id}/members`, `/cases/{id}/evidence`, `/cases/{id}/notes`, `/cases/{id}/tasks` | Case timeline and map |
| Geospatial | `/map/layers`, `/timeline` | Evidence and watchlist locations, with precision and uncertainty |
| AI | `/ai/questions`, `/ai/suggestions`, `/ai/suggestions/{id}/review` | — |
| Collaboration | `/cases/{id}/annotations`, `/cases/{id}/activity` | Team activity feed |
| Reporting | `/reports`, `/reports/{id}/approve`, `/reports/{id}/export` | — |
| Audit | `/audit` (admin, filterable) | — |
| System status | `/ready`, `/status/workers` | — |

## 4. Domain events

There is **no event bus today**. Audit rows are the only record of changes. This is the contract new code follows:

```json
{
  "event_id": "uuid",
  "type": "collection.watchlist.activated",
  "version": 1,
  "occurred_at": "2026-12-12T10:00:00Z",
  "actor_id": "uuid or null for system",
  "subject_id": "id of the changed object",
  "payload": {}
}
```

| Rule | Detail |
|---|---|
| Naming | `<domain>.<aggregate>.<past-tense verb>` |
| Versioning | `version` increments only for breaking payload changes. Consumers ignore fields they don't know. |
| Delivery | In-process, in the same transaction as the change. A transactional outbox is added when an out-of-process consumer exists (#69). **No broker without an ADR.** |
| Content | Events carry IDs and the minimum payload, **never raw evidence or credentials**. Consumers re-read through the owning domain and its authorization. |

| Event (planned) | Producer | Consumers |
|---|---|---|
| `identity.user.created`, `.disabled`, `.role_changed`, `identity.login.failed` | Identity | Audit |
| `collection.watchlist.activated`, `.paused`, `.archived`, `collection.profile.compiled` | Collection | Audit, Workspace |
| `collection.job.succeeded`, `.failed` | Collection | Evidence, System status, Workspace |
| `evidence.record.preserved`, `evidence.cluster.changed` | Evidence | Intelligence, Workspace |
| `investigations.case.member_removed` | Investigations | Audit, Workspace |
| `reporting.report.approved`, `.exported` | Reporting | Audit |

## 5. Contract tests

`backend/tests/test_api_contract.py` covers:

| Test | Guarantees |
|---|---|
| `test_openapi_snapshot_is_current` | The committed contract matches the code |
| `test_every_api_route_is_versioned` | No unversioned routes, apart from `/health` |
| `test_protected_routes_reject_anonymous_requests` | **Every** protected route returns 401 in the error envelope |
| Error tests (`not_found`, unknown route, `validation_failed`, `conflict`, `internal_error`, unlisted status) | The error envelope, with `detail` kept and no internals leaked |
| `test_valid_request_id_is_echoed_and_invalid_one_replaced` | Request-ID echo and anti-injection |
| `test_meta_is_public_and_reports_versions` | Version negotiation endpoint |
| Pagination tests | `limit`/`offset` bounds, `X-Total-Count`, no overlap between pages |
| `test_compat_checker_flags_breaking_changes_only` | The breaking-change checker |

## 6. Security, privacy and rollback notes

| Topic | Note |
|---|---|
| `/meta` is public | It reveals only the product name, version and API versions, which version negotiation needs before login. It contains no build hashes, hostnames or dependency versions. |
| Error responses | Unhandled errors return a generic message in the envelope. The exception text goes only to the server log, tagged with the request ID. A test checks that internals don't leak. |
| Request IDs | Validated, to prevent header and log injection |
| Migrations | None. No schema change. |
| Rollback | Reverting the PR is safe. The changes are additive: `detail` is kept, the list bodies are unchanged, and `limit` and `offset` are optional with the previous default of 100. |
