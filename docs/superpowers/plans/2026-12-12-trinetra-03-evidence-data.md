# Evidence and Data Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make evidence, provenance, normalisation, quality and deduplication a dependable foundation for every downstream intelligence capability.

**Architecture:** PostgreSQL stores authoritative metadata and relations; immutable original bytes live behind the existing object-store interface. Derived text, thumbnails, OCR and analysis outputs are separate versioned artefacts.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, PostgreSQL, local object storage/MinIO-compatible interface, Redis/Celery.

**Spec:** `docs/superpowers/specs/2026-12-12-trinetra-defence-intelligence-os-design.md`

## Global Constraints

- Original evidence is immutable and content-addressed.
- Store source URL/identifier, collector version, collection time, hash and provenance.
- Derived artefacts never overwrite original bytes.
- Deduplication and similarity clusters are reversible and non-destructive.
- Uploads are bounded, validated and quarantined before parsing.

## Review Focus

- Same content from distinct sources: preserve both provenance records; test multi-source hash reuse.
- Hash mismatch or corrupted object: fail integrity verification; test read-after-write verification.
- MIME spoofing and archive bombs: reject/quarantine within resource limits; test hostile fixtures.
- Concurrent duplicate ingestion: create one canonical blob with multiple provenance links; test race.
- Retention expiry: delete only under approved policy and preserve required audit metadata; test retention simulation.

---

### Task 1: Formalise evidence and provenance contracts

**Files:**
- Inspect: `backend/app/services/evidence_service.py`, `object_store.py`, `backend/app/db/models.py`
- Create: `backend/app/evidence/contracts.py`, `backend/app/evidence/service.py` only if current service boundaries require extraction
- Create: `docs/architecture/evidence-contract.md`
- Test: `backend/tests/test_evidence_contract.py`

**Interfaces:**
- Consumes: typed collector result and original byte stream.
- Produces: evidence record with immutable object reference, SHA-256, media type, size, source and provenance references.

- [ ] Test exact hash, byte preservation, duplicate payload and multiple source provenance.
- [ ] Document authoritative evidence identity and current compatibility paths.
- [ ] Keep current API compatibility while routing through one evidence contract.
- [ ] Commit contract and tests.

### Task 2: Secure upload, quarantine and parsing boundary

**Files:**
- Create: `backend/app/evidence/upload_validation.py`
- Create: `backend/app/evidence/quarantine.py`
- Modify: intake/upload routes and object-store service
- Test: `backend/tests/test_upload_security.py`

**Interfaces:**
- Consumes: uploaded stream, declared media type and configured size limits.
- Produces: accepted/quarantined/rejected outcome; only accepted objects reach parsers.

- [ ] Test extension/MIME/signature disagreement, oversized stream and malformed archives.
- [ ] Add optional malware-scanner interface; scanner absence must be explicit policy, not silently reported as clean.
- [ ] Ensure parsers run with bounded resources and no execution of embedded scripts/macros.
- [ ] Verify access control on upload, download and evidence metadata.
- [ ] Commit secure intake boundary.

### Task 3: Complete canonical records, quality and deduplication

**Files:**
- Modify: `backend/app/dedup/quality/`
- Modify: `backend/app/dedup/fingerprints/`
- Modify: `backend/app/dedup/clusters/`
- Modify: `backend/app/dedup/services/dedup_pipeline.py`
- Modify: `backend/app/db/models.py` and Alembic versions
- Test: `tests/test_layer5.py` and focused dedup tests

**Interfaces:**
- Consumes: normalized canonical record with source/evidence references.
- Produces: quality assessment, exact fingerprint, optional similarity candidate and reversible cluster membership.

- [ ] Replace the temporary canonical-record seam only after a migration-compatible canonical contract is approved.
- [ ] Add tests for exact duplicate, same URL new version, near-duplicate and unrelated similar text.
- [ ] Keep approximate similarity as a candidate requiring review; never auto-merge entities or claims.
- [ ] Add deterministic cluster representative selection and provenance links.
- [ ] Commit schema and pipeline changes.

### Task 4: Production migrations, lineage and retention

**Files:**
- Modify: `backend/alembic/`, `backend/alembic.ini`
- Create: focused lineage/retention services and tests under `backend/app/`
- Test: migration-from-empty, upgrade-from-current-schema, downgrade and retention tests

**Interfaces:**
- Consumes: evidence, provenance, derived artefacts and retention policy.
- Produces: repeatable schema migrations, lineage queries and auditable retention outcomes.

- [ ] Replace metadata-based initial scaffold with explicit production migration after schema inventory.
- [ ] Test fresh database and upgrade from a representative existing database.
- [ ] Add lineage traversal from derived artefact to original evidence and collector.
- [ ] Add dry-run retention report before any deletion action.
- [ ] Commit migrations and lineage/retention tests.
