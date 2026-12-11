# Collaboration and Reporting Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let authorised teams coordinate investigations and produce reviewable intelligence reports whose claims link back to evidence.

**Architecture:** Collaboration records are case-scoped and backed by PostgreSQL. Reports are versioned derived artefacts; approvals and exports create audit events.

**Tech Stack:** FastAPI, SQLAlchemy, PostgreSQL, Pydantic, Next.js, React, TypeScript, PDF/export tooling selected after repository audit.

**Spec:** `docs/superpowers/specs/2026-12-12-trinetra-defence-intelligence-os-design.md`

## Global Constraints

- Collaboration is limited to authorised workspace/case members.
- Report statements must be classified as source claim, observation, analyst assessment or AI suggestion.
- Every factual report statement must cite one or more evidence records.
- Report approval and export are auditable and permission-checked.
- Exports must not include inaccessible or restricted evidence.

## Review Focus

- Member removed during active session: deny subsequent access; test membership revocation.
- Report with missing citations: block final approval or label clearly; test citation validation.
- Mixed-access evidence: exclude or flag inaccessible items; test export filtering.
- Concurrent edits: detect version conflicts; test stale revision.
- PDF/export payload injection: escape untrusted content; test hostile titles and text.

---

### Task 1: Collaboration and membership model

**Files:**
- Create: `backend/app/collaboration/` models, schemas, repository and routes
- Modify: workspace/investigation models and Alembic migrations
- Test: `backend/tests/collaboration/test_membership.py`

**Interfaces:**
- Consumes: workspace/case and authenticated principal.
- Produces: member roles, invitations/assignment records and revocable membership state.

- [ ] Test role grant, revoke and cross-workspace isolation.
- [ ] Add server-side membership checks to collaboration routes.
- [ ] Record membership changes in audit history.
- [ ] Commit membership contract.

### Task 2: Analyst annotations, tasks and activity

**Files:**
- Extend: investigation notes/tasks from Workstream 05
- Create: collaboration activity service and API
- Modify: investigation frontend components
- Test: collaboration task/activity tests

**Interfaces:**
- Consumes: authorised case membership and domain object references.
- Produces: comments, annotations, assignments and activity events.

- [ ] Test edit ownership, assignment permissions and state transitions.
- [ ] Add pagination and concurrency control.
- [ ] Keep annotations separate from original evidence.
- [ ] Commit collaboration workflows.

### Task 3: Evidence-linked report builder

**Files:**
- Create: `backend/app/reporting/` schemas, service, renderer and routes
- Create: `frontend/components/reporting/ReportEditor.tsx`
- Test: `backend/tests/reporting/test_report_citations.py`

**Interfaces:**
- Consumes: case, reviewed evidence, entities/events and analyst-authored sections.
- Produces: versioned report with typed statements and evidence citations.

- [ ] Test citation existence, access and statement classification.
- [ ] Add report templates and draft/version lifecycle.
- [ ] Escape untrusted source text in HTML/PDF output.
- [ ] Ensure generated summaries are labelled and require analyst approval.
- [ ] Commit report builder.

### Task 4: Review, approval and export

**Files:**
- Modify: reporting service/routes
- Create: report approval UI and export audit tests
- Test: `backend/tests/reporting/test_approval_export.py`

**Interfaces:**
- Consumes: report revision and authorised approver.
- Produces: approval/rejection decision, immutable revision reference and export record.

- [ ] Test approval permissions, stale revision and rejected report.
- [ ] Add export watermark/handling metadata as configured by policy.
- [ ] Verify export contains only accessible, approved content.
- [ ] Commit approval/export flow.
