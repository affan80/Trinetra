# Intelligence Analysis and Knowledge Model Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Introduce a traceable intelligence model for entities, events, claims and relationships, all linked to evidence and analyst review.

**Architecture:** PostgreSQL owns canonical identities and review state. Graph storage, if enabled, is a derived projection and can be rebuilt. Entity matching creates candidates; it never silently merges records.

**Tech Stack:** Python, FastAPI, SQLAlchemy, Pydantic, PostgreSQL; optional Neo4j projection only after contract tests.

**Spec:** `docs/superpowers/specs/2026-12-12-trinetra-defence-intelligence-os-design.md`

## Global Constraints

- Every entity/event/claim/relationship must retain evidence references and provenance.
- Distinguish source claims, extracted observations, analyst assessments and AI suggestions.
- Confidence is descriptive/model-assessed unless calibrated with a documented evaluation.
- Candidate matches are reviewable and non-destructive.
- Do not add operational targeting, person tracking or engagement workflows.

## Review Focus

- Ambiguous entity names: create separate candidates; test homonyms.
- Conflicting source claims: preserve both and surface conflict; test contradiction.
- Low-confidence extraction: mark for review; test missing/weak evidence.
- Deleted or restricted evidence: prevent stale graph/search leakage; test projection invalidation.
- Graph store outage: core PostgreSQL records remain usable; test projection unavailable.

---

### Task 1: Define canonical intelligence schema

**Files:**
- Create: `backend/app/intelligence/models.py`, `schemas.py`, `repository.py`
- Modify: `backend/app/db/models.py` and Alembic migrations
- Create: `docs/architecture/intelligence-data-model.md`
- Test: `backend/tests/intelligence/test_models.py`

**Interfaces:**
- Consumes: evidence IDs and normalized canonical records.
- Produces: typed Entity, Event, Claim and Relationship records with provenance, time fields and review status.

- [ ] Define stable IDs, source references, temporal semantics and review states.
- [ ] Add schema tests for required evidence links and valid state transitions.
- [ ] Add migration tests and uniqueness/index constraints.
- [ ] Commit the model before implementing extraction.

### Task 2: Entity and event extraction candidates

**Files:**
- Create: `backend/app/intelligence/extraction/`
- Reuse/inspect: `services/processing/parser/pipelines_ner.py`
- Test: `backend/tests/intelligence/test_extraction_candidates.py`

**Interfaces:**
- Consumes: versioned derived text and evidence metadata.
- Produces: candidate entities/events with offsets, extractor version, evidence reference and review status.

- [ ] Add deterministic fixture-based extraction tests.
- [ ] Store extracted candidates separately from confirmed canonical entities/events.
- [ ] Record language, offsets and extraction version.
- [ ] Ensure unsupported media extraction is reported unavailable rather than fabricated.
- [ ] Commit candidate extraction.

### Task 3: Entity resolution and claim correlation

**Files:**
- Create: `backend/app/intelligence/resolution/` and `correlation/`
- Modify: existing graph loader only after canonical contract exists
- Test: `backend/tests/intelligence/test_resolution.py`, `test_claim_correlation.py`

**Interfaces:**
- Consumes: candidate entities, events, claims and source/evidence metadata.
- Produces: ranked match candidates and related-claim groups with explicit reasons and review state.

- [ ] Test exact match, homonyms, transliteration variants and contradictory attributes.
- [ ] Implement conservative candidate generation with explainable match reasons.
- [ ] Preserve competing candidates and prohibit automatic destructive merge.
- [ ] Add source diversity and evidence sufficiency metadata without asserting truth.
- [ ] Commit resolution/correlation.

### Task 4: Knowledge graph projection and search

**Files:**
- Modify: `services/storage/shared/graph_loader.py`, `neo4j_client.py` only if retained after review
- Create: `backend/app/intelligence/graph_projection.py`
- Modify: `backend/app/routes/analysis_routes.py`
- Test: `backend/tests/intelligence/test_graph_projection.py`

**Interfaces:**
- Consumes: authoritative PostgreSQL entity/event/relationship records.
- Produces: rebuildable graph projection and permission-filtered graph query response.

- [ ] Test projection replay, idempotency and stale-edge removal.
- [ ] Ensure every returned node/edge passes the same investigation/workspace access checks as its source record.
- [ ] Benchmark graph queries before making Neo4j mandatory.
- [ ] Keep a PostgreSQL fallback for core entity/relationship reads.
- [ ] Commit projection and API contract.
