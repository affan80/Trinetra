# TRINETRA Defence Intelligence OS — Master Implementation Roadmap

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the approved TRINETRA Defence Intelligence OS incrementally without replacing working evidence and collection foundations.

**Architecture:** Modular domain boundaries over the existing FastAPI/Next.js application, with PostgreSQL as the authoritative store and existing Redis/Celery/object storage reused until measured requirements justify alternatives.

**Tech Stack:** Python, FastAPI, SQLAlchemy, Alembic, PostgreSQL, Redis, Celery, Next.js, React, TypeScript, Leaflet; optional Neo4j and dedicated search only after validation.

**Spec:** `docs/superpowers/specs/2026-12-12-trinetra-defence-intelligence-os-design.md`

## Global Constraints

- Preserve the existing Layer 1–5 collection/evidence workflows unless a tested migration replaces them.
- Keep original evidence immutable; store extracted/AI-derived artefacts separately.
- All collection is limited to authorised public or analyst-supplied sources and documented source policies.
- All object access is authorised server-side at user, workspace and investigation boundaries.
- All intelligence claims, links and reports must retain evidence provenance.
- AI output is a suggestion/assessment, never an automatically verified fact.
- No autonomous targeting, weapon control, tactical route planning or operational engagement functionality.
- Do not add Kafka, new graph/search infrastructure or microservices without a demonstrated requirement.
- Every schema change requires reversible Alembic migrations and upgrade/downgrade tests.
- Every workstream must pass focused tests plus the existing regression suite.

## Review Focus

- Duplicate or conflicting records: preserve both source records and make deduplication reversible; test same-text/different-source records.
- Cross-workspace object identifiers: deny reads, updates, exports and graph traversal across boundaries; add IDOR regression tests.
- Malformed or hostile uploaded documents: quarantine/reject safely without executing embedded content; test MIME spoofing and oversized files.
- Unavailable or policy-blocked sources: record a bounded failure and do not retry indefinitely; test robots/policy/HTTP failures.
- AI prompt injection and unsupported assertions: treat source text as untrusted and require evidence references; test malicious instructions embedded in documents and unsupported answer claims.

---

## Workstream plans

Execute these plans in dependency order; later workstreams may start only after their required contracts are accepted.

1. [Platform foundation and command environment](./2026-12-12-trinetra-01-platform-command.md)
2. [Collection and source management](./2026-12-12-trinetra-02-collection.md)
3. [Evidence and data foundation](./2026-12-12-trinetra-03-evidence-data.md)
4. [Intelligence analysis and knowledge model](./2026-12-12-trinetra-04-intelligence-analysis.md)
5. [Investigation management](./2026-12-12-trinetra-05-investigations.md)
6. [Geospatial and temporal context](./2026-12-12-trinetra-06-geospatial-temporal.md)
7. [AI intelligence assistant](./2026-12-12-trinetra-07-ai-assistant.md)
8. [Collaboration and reporting](./2026-12-12-trinetra-08-collaboration-reporting.md)
9. [Security, governance and compliance](./2026-12-12-trinetra-09-security-governance.md)
10. [Platform operations and infrastructure](./2026-12-12-trinetra-10-operations.md)

## Dependency order

`01 Platform baseline → 02 Collection + 03 Evidence → 04 Intelligence model → 05 Investigations → 06 GEOINT/temporal → 07 AI → 08 Collaboration/reporting → 09 Governance hardening → 10 Operations`.

Security requirements apply from the first task; Workstream 09 consolidates and verifies them rather than postponing basic security.

## Program-level completion gates

- Gate 0: inventory and baseline are reproducible; active and legacy paths are identified.
- Gate 1: ingestion and evidence preserve original content, provenance and access controls.
- Gate 2: canonical entities/events/relationships have stable IDs and evidence links.
- Gate 3: analyst investigations can be created, searched, reviewed and closed.
- Gate 4: map/timeline views show contextual information without implying operational targeting.
- Gate 5: AI outputs are evidence-grounded, labelled and reviewable.
- Gate 6: reports cite evidence and have auditable approvals/exports.
- Gate 7: governance and retention controls pass negative-access tests.
- Gate 8: backup, restore, observability and deployment checks are verified.

## Execution rule

Each workstream is independently reviewable. Do not start implementation from this roadmap alone: read the approved design and the specific workstream plan. Do not mark a task complete without its stated test command and expected result. Commit small, coherent changes after each verified task.
