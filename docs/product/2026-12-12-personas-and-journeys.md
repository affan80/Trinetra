# Personas and Journeys

- **Issue:** #27
- **Status:** draft

## 1. Personas

| ID | Persona | Goal | Typical environment | Maps to today's role |
|---|---|---|---|---|
| **P-AN** | **Analyst** | Monitor authorised sources for watchlist topics, triage new evidence, and understand where each item came from | Desktop app on a TRINETRA OS workstation or a Mac, connected to the team server; long sessions; keyboard-heavy; often two monitors | `ANALYST` |
| **P-INV** | **Investigator** (case lead) | Run an investigation: collect the relevant evidence, record notes and hypotheses, build a timeline, and later produce a cited report | Same as the analyst, plus coordinating teammates; needs a clear separation between evidence and assessment | No role yet (proposed new role, #51/#58) |
| **P-ADM** | **Administrator** | Manage users, roles and case membership; approve sources and collection policies; review audit history | Web admin surface or desktop app; occasional, high-impact actions | `ADMIN` |
| **P-OPS** | **Operator** | Install, update, back up, restore and monitor the TRINETRA server, standalone installs and TRINETRA OS workstations | Shell access on servers; the TRINETRA OS admin account; release notes; runbooks | No in-app role (host level) |
| P-VIEW | Viewer (secondary) | Read dashboards and approved outputs without changing anything | Web or desktop, read-only | `VIEWER` |

**Not personas (out of scope by policy):** anyone selecting targets, directing operations, or covertly collecting
non-public data.

## 2. Journeys

Each journey lists its steps and the requirements it depends on (see the [catalogue](2026-12-12-requirements-catalogue.md)).
"Release" is the earliest release in which the journey must work end to end
(see the [release plan](2026-12-12-release-plan-and-gates.md)).

### Analyst

| ID | Journey | Steps | Requirements | Release |
|---|---|---|---|---|
| **J-AN-1** | Monitor a watchlist and triage new evidence | Sign in → open the command center → see new evidence for the active watchlists, with its freshness → filter by source and time → open an item | FR-DSK-01, 02, 06; FR-CMD-01, 02; FR-EVD-01, 04; FR-COL-04 | R1 |
| **J-AN-2** | Check provenance before trusting an item | Open an evidence item → see its original bytes, hash, source, collector version, collection time and duplicate cluster → open the lineage view | FR-EVD-02, 03, 05; FR-CMD-03 | R1 |
| **J-AN-3** | Create and tune a watchlist | Create a watchlist → add subjects, keywords and locations → validate → preview the generated queries → activate | FR-COL-01, 02 | R1 |
| **J-AN-4** | See evidence in place and time | Open the map and timeline for a watchlist or case → filter by time window → see uncertainty for approximate locations | FR-INT-05, 06 | R1 (evidence locations); R2 (events) |
| **J-AN-5** | Explore entities and relationships | Open an entity → see aliases, linked evidence, events and relationships → review a suggested match | FR-INT-01 to 04 | R2 |
| **J-AN-6** | Ask a cited question | Ask the assistant about a case → get an answer with evidence citations, or an abstention → accept or reject suggestions | FR-AI-01 to 04 | R3 |

### Investigator

| ID | Journey | Steps | Requirements | Release |
|---|---|---|---|---|
| **J-INV-1** | Open and work a case | Create a case → add members → link evidence → write notes and hypotheses, clearly separate from evidence → assign tasks | FR-INV-01 to 04 | R1 (basic); R2 (tasks) |
| **J-INV-2** | Build a case timeline and map | Add evidence and events to the case timeline → view the case on the map → export a view | FR-INV-05; FR-INT-05, 06 | R2 |
| **J-INV-3** | Produce a cited report | Draft a report from case material → every factual statement cites evidence → submit for approval → export | FR-RPT-01 to 04 | R3 |
| **J-INV-4** | Close and archive a case | Resolve tasks → record the outcome → close the case → the history stays auditable | FR-INV-06; FR-SEC-04 | R2 |

### Administrator

| ID | Journey | Steps | Requirements | Release |
|---|---|---|---|---|
| **J-ADM-1** | Onboard and offboard users | Invite or create a user → assign a role → add them to cases → later revoke access, which takes effect on their next request and clears their caches | FR-SEC-01, 02, 03 | R1 |
| **J-ADM-2** | Approve a source | Register a source → set its policy (allowed domains, robots, rate, schedule) → the collection plan runs → monitor its health → pause or retire it | FR-COL-01, 03, 04, 05 | R1 |
| **J-ADM-3** | Review audit history | Filter the audit log by user, object, action and time → export the audit records | FR-SEC-04, 05 | R1 (core); R4 (export and retention) |

### Operator

| ID | Journey | Steps | Requirements | Release |
|---|---|---|---|---|
| **J-OPS-1** | Deploy and upgrade the server | Install from signed images → configure secrets (no defaults accepted) → upgrade with reversible migrations → roll back | FR-PLT-01, 02, 03; NFR-REL-03 | R1 |
| **J-OPS-2** | Back up and restore | Scheduled backup of the database and evidence objects → verify integrity → restore onto a clean host | FR-PLT-04; NFR-REL-02 | R1 |
| **J-OPS-3** | Install a TRINETRA OS workstation | Boot the installer → encrypted install → first-run setup (connect to a server or choose standalone) with no public internet → reach the locked TRINETRA session | FR-OS-01 to 04 | R2 |
| **J-OPS-4** | Update and recover an OS workstation | Signed atomic update → automatic rollback on a failed boot → recovery mode that preserves or warns about evidence | FR-OS-05, 06 | R2 |
| **J-OPS-5** | Monitor health | See the health of services, workers, queues and sources; alerts on failure; structured logs | FR-PLT-05; FR-CMD-04 | R1 |
