# Platform Operations and Infrastructure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make TRINETRA observable, recoverable and deployable with a verified operational footprint.

**Architecture:** Stabilise the existing Docker Compose deployment first. Keep optional Kubernetes manifests aligned only when there is a real deployment target. Add health, metrics, backup and restore around the authoritative PostgreSQL and evidence stores.

**Tech Stack:** Docker Compose, FastAPI, Next.js, PostgreSQL, Redis, Celery, structured logs, metrics and existing Kubernetes manifests where applicable.

**Spec:** `docs/superpowers/specs/2026-12-12-trinetra-defence-intelligence-os-design.md`

## Global Constraints

- Docker Compose remains the first reproducible deployment target.
- Do not claim Kubernetes readiness from manifests alone.
- Backups must include database and evidence-object consistency metadata.
- Secrets must be injected at runtime and excluded from source control/logs.
- Every deployment change needs health checks, rollback instructions and tested recovery.

## Review Focus

- Database unavailable at startup: bounded retry and clear unhealthy state; test dependency outage.
- Redis/Celery unavailable: API read path remains available where possible; test degraded mode.
- Backup corruption: restore verification detects it; test checksum failure.
- Disk exhaustion: ingestion stops safely before evidence integrity is compromised; test quota threshold.
- Configuration drift: fail fast on invalid/missing required settings; test environment validation.

---

### Task 1: Deployment and configuration baseline

**Files:**
- Inspect: `docker-compose.yml`, `docker-compose.v1.yml`, Dockerfiles, `.env.example`, `k8s/`
- Create: `docs/operations/deployment-matrix.md`
- Test: Compose config, image build and runtime smoke tests

**Interfaces:**
- Consumes: documented deployment target and environment configuration.
- Produces: supported local/staging deployment profile with explicit optional services.

- [ ] Identify active Compose stack and legacy services.
- [ ] Validate environment variables, secret handling, ports and persistent volumes.
- [ ] Add startup health checks and readiness semantics.
- [ ] Run Compose config and image build in an environment with Docker available.
- [ ] Commit deployment matrix and baseline fixes.

### Task 2: Observability and background job operations

**Files:**
- Modify: `backend/app/workers/`, API health routes and logging configuration
- Create: metrics/trace instrumentation modules only where required
- Test: health, queue backlog, retry and log-redaction tests

**Interfaces:**
- Consumes: API, worker, scheduler and dependency health.
- Produces: health/readiness, bounded metrics and structured logs with correlation IDs.

- [ ] Test health semantics when each dependency is unavailable.
- [ ] Add queue depth, job age, failure and retry metrics with bounded labels.
- [ ] Redact secrets and sensitive payloads.
- [ ] Document operator runbooks for stuck jobs and failed collectors.
- [ ] Commit observability.

### Task 3: Backup, restore and disaster recovery

**Files:**
- Create: `scripts/backup/` and `scripts/restore/` utilities as justified
- Create: `docs/operations/backup-restore.md`
- Test: backup verification and restore integration tests

**Interfaces:**
- Consumes: PostgreSQL database, evidence object store and configuration manifest.
- Produces: versioned backup set with checksums and a verified restore procedure.

- [ ] Define backup consistency and retention requirements with the operator.
- [ ] Test backup creation and checksum verification.
- [ ] Restore into an isolated environment and verify evidence/object references.
- [ ] Document recovery point/time objectives as measured values, not guesses.
- [ ] Commit scripts and runbook.

### Task 4: Release readiness and scale evaluation

**Files:**
- Create: `docs/operations/release-readiness.md`
- Modify: CI workflows and deployment manifests only after validation
- Test: end-to-end smoke, load, migration and recovery checks

**Interfaces:**
- Consumes: verified application build, database migration and operational telemetry.
- Produces: release checklist, benchmark results, rollback procedure and known-risk register.

- [ ] Benchmark representative collection, evidence, graph/search and map queries.
- [ ] Use measurements to decide whether Neo4j, OpenSearch, Kafka or Kubernetes are justified.
- [ ] Test deployment rollback and migration compatibility.
- [ ] Record unresolved operational risks and owner.
- [ ] Commit readiness report.
