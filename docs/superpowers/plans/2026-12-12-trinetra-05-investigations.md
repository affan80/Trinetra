# Investigation Management Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provide analysts with secure, auditable investigation workspaces that organise evidence, entities, events, notes and tasks.

**Architecture:** Extend the existing `services/investigations/` workflow and current frontend investigation components. Use PostgreSQL-backed repositories for durable production state; preserve the local repository as a development adapter behind the same interface.

**Tech Stack:** FastAPI, Pydantic, SQLAlchemy, PostgreSQL, Next.js, React, TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-12-trinetra-defence-intelligence-os-design.md`

## Global Constraints

- Every investigation is scoped to an authorised workspace and owner/team.
- Evidence is referenced, not copied into mutable case fields.
- Case status and analyst decisions are auditable.
- Local development adapters must not be mistaken for production persistence.
- Investigation features support analysis and documentation, not operational tasking.

## Review Focus

- User guesses another investigation ID: deny access; test IDOR.
- Evidence becomes restricted/deleted: hide or mark unavailable; test linked evidence lifecycle.
- Concurrent analyst edits: detect conflicts; test version/ETag behavior.
- Closed investigation: apply explicit reopen/append policy; test transitions.
- Export from mixed-access investigation: exclude inaccessible records; test export filtering.

---

### Task 1: Reconcile current investigation workflow

**Files:**
- Inspect: `services/investigations/{workflow.py,repository.py,schemas.py,collectors.py,multimodal.py}`
- Inspect: `tests/investigations/test_workflow.py`, `frontend/components/investigation/`
- Create: `docs/architecture/investigation-domain.md`
- Test: existing investigation workflow suite

**Interfaces:**
- Consumes: current V1 plan, collector, evidence and verification models.
- Produces: documented stable investigation repository contract and migration boundary.

- [ ] Map current API routes and local filesystem persistence.
- [ ] Add contract tests for create, update, list and read.
- [ ] Specify PostgreSQL repository behavior and transaction boundaries.
- [ ] Document unsupported features and legacy overlaps.
- [ ] Commit reconciliation before changing persistence.

### Task 2: Durable case and workspace lifecycle

**Files:**
- Create: `backend/app/investigations/` domain models, repository and routes
- Modify: `backend/app/main.py`
- Modify: Alembic migration files
- Test: `backend/tests/investigations/test_case_lifecycle.py`

**Interfaces:**
- Consumes: authenticated principal, workspace and permitted evidence references.
- Produces: case CRUD, lifecycle transitions, ownership/team access and audit events.

- [ ] Test case creation, status transitions, archive and reopen policy.
- [ ] Implement PostgreSQL repository and ownership checks.
- [ ] Add migration tests and bounded list pagination.
- [ ] Verify local adapter and database adapter satisfy the same contract.
- [ ] Commit lifecycle API.

### Task 3: Evidence, entity, event and note workspace

**Files:**
- Modify: `frontend/components/investigation/ActiveInvestigationPanel.tsx`
- Create: focused investigation evidence/entity/event/note components
- Create/modify: backend investigation association routes
- Test: association authorization and frontend state tests

**Interfaces:**
- Consumes: case ID and authorised domain record IDs.
- Produces: case-scoped evidence links, analyst notes, event/entity associations and history.

- [ ] Test linking/unlinking without mutating original evidence.
- [ ] Add note author, timestamp, revision and visibility metadata.
- [ ] Add optimistic concurrency for editable notes.
- [ ] Verify every association checks case access and referenced-object access.
- [ ] Commit workspace associations.

### Task 4: Tasks, activity and investigation history

**Files:**
- Create: investigation task/activity service and API routes
- Modify: `frontend/components/investigation/`
- Test: `backend/tests/investigations/test_tasks_history.py`

**Interfaces:**
- Consumes: case membership and authorised analyst actions.
- Produces: assignment, due date, status, activity history and immutable audit references.

- [ ] Test role-based assignment and task state transitions.
- [ ] Add activity feed with bounded pagination.
- [ ] Ensure history records actor, action, timestamp and object reference.
- [ ] Run regression tests for existing V1 investigation flow.
- [ ] Commit task/history workflow.
