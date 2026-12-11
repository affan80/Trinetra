# Security, Governance and Compliance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Establish consistent identity, object-level authorisation, audit, classification, retention and export governance across TRINETRA.

**Architecture:** Centralise reusable policy checks while keeping enforcement at every API/repository boundary. Use deny-by-default access and immutable audit events for sensitive actions.

**Tech Stack:** FastAPI, existing JWT/RBAC, SQLAlchemy, PostgreSQL, Alembic, structured logging and tests.

**Spec:** `docs/superpowers/specs/2026-12-12-trinetra-defence-intelligence-os-design.md`

## Global Constraints

- Deny by default; enforce authorization server-side for every object and derived view.
- Apply workspace and investigation scopes to search, graph, maps, dashboards and exports.
- Do not log credentials, tokens, raw sensitive evidence or secrets.
- Retention and deletion must be policy-driven, dry-runnable and auditable.
- Classification labels and ABAC attributes are configurable; do not invent official classification taxonomies.

## Review Focus

- IDOR through nested API or graph IDs: deny; test all resource families.
- Revoked roles/membership: invalidate effective access; test stale tokens/cache.
- Audit store unavailable: sensitive write/export must fail closed or follow an explicitly approved durable queue policy; test outage.
- Retention race with active case: preserve records under hold; test legal/administrative hold.
- Search/map/graph cache leakage: re-check permission before response; test revocation.

---

### Task 1: Unified authorization policy contract

**Files:**
- Inspect: `backend/app/core/security.py`, `backend/app/security/`, route dependencies and repositories
- Create: `backend/app/security/policy.py`
- Test: `backend/tests/security/test_object_authorization.py`

**Interfaces:**
- Consumes: principal, action, resource and workspace/case context.
- Produces: allow/deny decision with policy reason and audit context.

- [ ] Inventory existing ADMIN/ANALYST/VIEWER checks and IDOR fixes.
- [ ] Define shared policy interface and deny-by-default behavior.
- [ ] Add tests across evidence, collection jobs, records, cases, graph and exports.
- [ ] Ensure frontend hiding is never treated as authorization.
- [ ] Commit policy contract.

### Task 2: Audit events and sensitive access history

**Files:**
- Create/modify: `backend/app/audit/` models, service and routes
- Modify: evidence, identity, case and export services
- Test: `backend/tests/security/test_audit_events.py`

**Interfaces:**
- Consumes: actor, action, resource reference, timestamp and outcome.
- Produces: append-only audit event with bounded metadata and correlation ID.

- [ ] Test audit records for permission changes, evidence access, report approval and exports.
- [ ] Redact secrets and avoid copying evidence payloads into logs.
- [ ] Define failure behavior for audit-store outage.
- [ ] Add access-history query with strict authorization.
- [ ] Commit audit service.

### Task 3: Classification, retention and data handling

**Files:**
- Create: `backend/app/governance/` policy schemas and services
- Modify: evidence/case/report models and migrations
- Test: `backend/tests/governance/test_retention_classification.py`

**Interfaces:**
- Consumes: configurable labels, retention policy and record metadata.
- Produces: policy evaluation, retention dry-run and auditable disposition request.

- [ ] Test default classification, inherited labels and denied downgrade.
- [ ] Implement retention simulation before deletion.
- [ ] Support preservation/hold state and prevent deletion while held.
- [ ] Keep policy values configurable and document administrator ownership.
- [ ] Commit governance policy.

### Task 4: Security verification and threat model

**Files:**
- Create: `docs/security/TRINETRA_THREAT_MODEL.md`
- Modify: tests for all sensitive routes and derived read models
- Test: complete backend security suite and dependency/storage checks

**Interfaces:**
- Consumes: architecture and all platform trust boundaries.
- Produces: threat model, security regression suite and prioritised remediation list.

- [ ] Review SSRF, uploads, authentication, authorization, AI prompt injection and export boundaries.
- [ ] Add negative tests for each trust boundary.
- [ ] Verify dependency and secret scanning in CI.
- [ ] Record unresolved risks; do not label the platform production-secure until resolved.
- [ ] Commit threat model and tests.
