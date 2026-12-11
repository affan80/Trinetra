# Collection and Source Management Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete a policy-controlled collection layer for approved public and analyst-supplied sources, reusing existing source registry, plans, jobs and worker dispatch.

**Architecture:** Keep the collector registry as the only execution entry point. Add adapters behind a shared bounded fetch/result contract; store raw output through the evidence service and preserve per-source policy decisions.

**Tech Stack:** FastAPI, Python, HTTPX, Redis, Celery, SQLAlchemy, existing scraper/discovery packages.

**Spec:** `docs/superpowers/specs/2026-12-12-trinetra-defence-intelligence-os-design.md`

## Global Constraints

- No bypass of authentication, CAPTCHAs, private profiles, paywalls or platform restrictions.
- Collection must be authorised, source-configured, rate-limited and bounded by size/time.
- All outbound requests use the hardened HTTP/SSRF validation contract.
- Robots, terms, source policy and provider API requirements must be respected.
- A collector may return evidence or a policy/failure result; it cannot execute arbitrary planner output.

## Review Focus

- Redirect to private/reserved IP: reject before connecting; test redirect chains.
- Robots/policy denial: record a policy block and do not retry; test policy outcome.
- Oversized or slow response: stop within configured limits; test streamed response bounds.
- Duplicate feed discovered through multiple paths: canonicalise safely; test duplicate feed URLs.
- Adapter timeout or worker retry: ensure idempotent job/evidence identity; test replay.

---

### Task 1: Unify collector contracts and registry

**Files:**
- Inspect: `backend/app/collectors/adapters/`, `backend/app/services/adapter_registry.py`, `backend/app/services/dispatch_service.py`
- Inspect: `services/ingestion/scraper/registry.py`, `services/ingestion/scraper/policy/`
- Create: `docs/architecture/collector-contract.md`
- Test: backend collector contract tests

**Interfaces:**
- Consumes: collection job, registered source and approved adapter configuration.
- Produces: typed `CollectionResult` containing status, source identity, timestamps, bounded raw payload reference, response metadata and policy outcome.

- [ ] Add contract tests for success, empty, policy-blocked, timeout and malformed responses.
- [ ] Document the canonical active registry and mark legacy entry points.
- [ ] Select one registry path; add compatibility only where existing callers require it.
- [ ] Verify planner data cannot select arbitrary modules, URLs or execution commands.
- [ ] Commit the contract and tests.

### Task 2: Harden source policies and collection controls

**Files:**
- Modify: `backend/app/security/http_client.py` or current hardened client path
- Modify: `backend/app/security/network.py`
- Modify: `services/ingestion/scraper/policy/source_policy.py`
- Modify: `services/ingestion/scraper/policy/fetch_policy.py`
- Test: SSRF, robots, rate-limit and response-bound tests

**Interfaces:**
- Consumes: canonical source policy and fetch request.
- Produces: allow/deny decision with reason, effective limits and audit metadata.

- [ ] Test DNS/IP validation, redirects, reserved address ranges and disallowed schemes.
- [ ] Test robots/policy blocks, per-source rate limits and bounded retries.
- [ ] Ensure failures are classified and never silently treated as successful collection.
- [ ] Add structured logs without secrets or sensitive payload contents.
- [ ] Commit the policy hardening.

### Task 3: Complete approved collection adapters

**Files:**
- Modify/create: `backend/app/collectors/adapters/rss.py`, `web.py`, plus focused `document.py`, `api.py` adapters as justified
- Modify: `backend/app/services/adapter_registry.py`
- Test: `backend/tests/collectors/` (create focused tests)

**Interfaces:**
- Consumes: registered source, approved job parameters and hardened fetch client.
- Produces: common `CollectionResult`; raw payload is handed to the evidence service, never discarded.

- [ ] Implement fixture-backed web-page and document adapters using the common contract.
- [ ] Implement API adapter only for documented, authorised APIs and their authentication method.
- [ ] Add source-specific tests for MIME, size, status, redirects and parse errors.
- [ ] Keep social/media connectors disabled until platform permission, terms and API constraints are documented.
- [ ] Commit each adapter family separately.

### Task 4: Scheduler, health and operational visibility

**Files:**
- Modify: `backend/app/services/scheduler_service.py`, `source_health_service.py`, `backend/app/workers/`
- Modify: `backend/app/routes/`
- Test: worker retry, idempotency, health and scheduler tests

**Interfaces:**
- Consumes: collection plan and registered adapters.
- Produces: bounded jobs with state transitions, checkpoints, retry classification and source health.

- [ ] Test duplicate dispatch and retry idempotency.
- [ ] Add queue/job metrics and health endpoints with bounded cardinality.
- [ ] Verify disabled or policy-blocked sources are not repeatedly scheduled.
- [ ] Run offline fixture suite and existing regression tests.
- [ ] Commit scheduler/health improvements.
