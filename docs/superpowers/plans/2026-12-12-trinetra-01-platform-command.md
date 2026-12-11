# Platform Foundation and Command Environment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Establish a reliable platform shell and command workspace that exposes verified system, collection and investigation status without duplicating domain logic.

**Architecture:** Extend the existing Next.js shell and FastAPI overview APIs. Build command-center views from bounded read models owned by their domain services; do not create a second source of truth.

**Tech Stack:** Next.js, React, TypeScript, FastAPI, Pydantic, SQLAlchemy, PostgreSQL.

**Spec:** `docs/superpowers/specs/2026-12-12-trinetra-defence-intelligence-os-design.md`

## Global Constraints

- Preserve current `frontend/components/shell`, `overview`, `pipeline`, `evidence`, `graph`, `map` and `timeline` components where sound.
- API overview responses must be bounded, paginated where appropriate and authorised server-side.
- Dashboard values must be derived from authoritative domain data, not hard-coded demo values.
- The command environment is informational and analyst-led; it must not issue operational commands.

## Review Focus

- Empty/new installation: show a useful empty state, not fabricated activity; test no-data response.
- Partial service outage: show stale/unavailable status per section; test one failed dependency.
- Large activity volume: enforce bounded queries; test pagination/limits.
- Viewer role: render read-only controls and deny write endpoints; test role matrix.
- Cross-workspace aggregation: include only authorised workspaces; test isolation.

---

### Task 1: Establish the platform baseline

**Files:**
- Inspect: `frontend/components/shell/AppShell.tsx`, `frontend/components/overview/OverviewWorkspace.tsx`, `frontend/components/overview/OperationalMetrics.tsx`, `frontend/data/overview.ts`, `frontend/types/overview.ts`
- Inspect: `backend/app/routes/dashboard_routes.py`, `backend/app/services/overview.py`, `backend/app/main.py`
- Create: `docs/architecture/platform-read-models.md`
- Test: existing frontend lint, backend overview tests

**Interfaces:**
- Consumes: current overview endpoint and existing frontend overview types.
- Produces: documented ownership and freshness semantics for command-center metrics.

- [ ] Inventory each displayed metric and identify its authoritative table/service.
- [ ] Add tests proving the overview does not return fabricated data for empty stores.
- [ ] Document each metric's definition, permission scope, query bound and freshness.
- [ ] Run existing backend and frontend checks; record baseline failures separately.
- [ ] Commit the verified baseline document and tests.

### Task 2: Define a stable command-center read model

**Files:**
- Modify: `backend/app/services/overview.py`
- Modify: `backend/app/routes/dashboard_routes.py`
- Modify: `backend/app/schemas.py`
- Test: `backend/tests/test_overview_read_model.py` (create if absent)

**Interfaces:**
- Consumes: authenticated user and current domain repositories.
- Produces: `GET /api/v1/overview` response with summary counts, recent activity, collection health and investigation summaries, each scoped to authorised objects.

- [ ] Write tests for ADMIN, ANALYST and VIEWER visibility and cross-workspace denial.
- [ ] Add schema validation for optional/unavailable sections and timestamps.
- [ ] Implement bounded queries with explicit limits and deterministic ordering.
- [ ] Test no-data, partial-data and large-data behavior.
- [ ] Commit the read model independently.

### Task 3: Evolve the frontend command environment

**Files:**
- Modify: `frontend/components/overview/OverviewWorkspace.tsx`
- Modify: `frontend/components/overview/OperationalMetrics.tsx`
- Modify: `frontend/components/pipeline/PipelineHealth.tsx`
- Modify: `frontend/types/overview.ts`
- Test: frontend component tests and lint

**Interfaces:**
- Consumes: typed overview response.
- Produces: command-center sections for platform status, collection pipeline, evidence activity and investigations.

- [ ] Add tests for loading, empty, partial-error and populated states.
- [ ] Render freshness timestamps and distinguish stale from current data.
- [ ] Add links into existing collection, evidence, graph, map, timeline and investigation routes.
- [ ] Ensure role-appropriate controls and keyboard-accessible navigation.
- [ ] Run frontend lint/build and commit.

### Task 4: Common operating picture and alerts

**Files:**
- Create: `backend/app/services/situation_read_model.py`
- Create: `backend/app/routes/situation_routes.py`
- Modify: `backend/app/main.py`
- Create: `frontend/pages/situation.tsx`
- Create: `frontend/components/overview/SituationFeed.tsx`
- Test: `backend/tests/test_situation_read_model.py`

**Interfaces:**
- Consumes: reviewed event records and alert rules only.
- Produces: read-only situation feed with source, time, confidence/review state and evidence links.

- [ ] Test that unreviewed hypotheses are visibly labelled and not promoted to confirmed events.
- [ ] Implement bounded, permission-scoped feed queries.
- [ ] Add UI filters for time, source and review state.
- [ ] Verify no map or feed interaction exposes unauthorised investigation data.
- [ ] Commit the independently testable situation feed.
