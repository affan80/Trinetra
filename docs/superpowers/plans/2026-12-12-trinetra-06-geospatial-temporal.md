# Geospatial and Temporal Context Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give analysts contextual map and timeline views of evidence-linked events and places, with clear uncertainty and provenance.

**Architecture:** PostgreSQL remains authoritative for event/location records. Extend the existing Leaflet map and timeline UI. Add spatial database capabilities only after the location model and query patterns are measured.

**Tech Stack:** FastAPI, SQLAlchemy, PostgreSQL, Leaflet, Next.js, React, TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-12-trinetra-defence-intelligence-os-design.md`

## Global Constraints

- Map and timeline data is contextual and evidence-linked.
- Location precision and time uncertainty must be preserved.
- No live person tracking, target selection, tactical route planning or engagement recommendations.
- Do not infer precise locations from weak metadata or present approximate coordinates as exact.
- Enforce investigation/workspace access on every map/timeline query.

## Review Focus

- Missing/ambiguous timestamp: show unknown/approximate; test null and timezone-less values.
- Approximate geolocation: display uncertainty radius/label; test low-precision location.
- Duplicate/conflicting event time: retain competing records; test conflicts.
- Antimeridian and invalid coordinates: validate safely; test boundary coordinates.
- Restricted event: omit it from map clusters and timeline aggregates; test cross-scope leakage.

---

### Task 1: Canonical location and time semantics

**Files:**
- Create: `backend/app/intelligence/temporal.py`, `geospatial.py`
- Modify: intelligence models and Alembic migrations
- Create: `docs/architecture/location-time-model.md`
- Test: `backend/tests/intelligence/test_location_time.py`

**Interfaces:**
- Consumes: evidence-linked event/location candidates.
- Produces: validated coordinates, precision/uncertainty, event-time interval, timezone and provenance.

- [ ] Test coordinate bounds, missing precision and invalid values.
- [ ] Define observed time, source-published time and collection time separately.
- [ ] Preserve time intervals and timezone offsets; do not coerce unknown time to exact UTC.
- [ ] Add migrations and commit the contract.

### Task 2: Permission-filtered spatial and temporal APIs

**Files:**
- Create: `backend/app/routes/geospatial_routes.py`, `temporal_routes.py`
- Create: focused query services under `backend/app/intelligence/`
- Test: API scope, bounds and aggregation tests

**Interfaces:**
- Consumes: bounding box/time range, filters and authenticated principal.
- Produces: bounded event/location features with precision, evidence references and review state.

- [ ] Test bounding box validation, date range limits and pagination.
- [ ] Add server-side access filtering before clustering or aggregation.
- [ ] Return explicit approximate/unknown location and time metadata.
- [ ] Benchmark Postgres queries before adding PostGIS.
- [ ] Commit APIs and tests.

### Task 3: Analyst map and timeline views

**Files:**
- Inspect/modify: `frontend/components/map/LeafletMap.tsx`, `OperationalMap.tsx`
- Inspect/modify: `frontend/components/timeline/OperationalTimeline.tsx`
- Modify: `frontend/pages/graph.tsx` or add dedicated map/timeline pages
- Test: frontend map/timeline component tests

**Interfaces:**
- Consumes: typed spatial and temporal API responses.
- Produces: filterable contextual map and timeline linked to evidence and investigations.

- [ ] Test loading, empty, partial and invalid-data states.
- [ ] Visually distinguish approximate locations and uncertain dates.
- [ ] Link each feature to its evidence/case detail subject to access checks.
- [ ] Avoid route-planning and target-oriented interactions.
- [ ] Run frontend lint/build and commit.

### Task 4: Correlation and change summaries

**Files:**
- Create: bounded event-correlation service and tests
- Modify: situation read model from Workstream 01
- Test: `backend/tests/intelligence/test_temporal_correlation.py`

**Interfaces:**
- Consumes: reviewed events and configured date/location filters.
- Produces: descriptive clusters and change summaries with supporting records.

- [ ] Test that correlation output is labelled as a pattern/candidate, not proof of causation.
- [ ] Add source diversity and missing-data context.
- [ ] Ensure no automated operational recommendation is generated.
- [ ] Commit correlation summaries.
