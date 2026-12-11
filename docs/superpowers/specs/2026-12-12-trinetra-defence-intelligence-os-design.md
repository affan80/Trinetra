# TRINETRA Defence Intelligence Operating System — Product Design

**Status:** Approved by product owner on 2026-12-12  
**Repository:** `affan80/Trinetra`  
**Reference product:** Palantir Gotham  
**Architecture choice:** Modular platform with incremental migration

## 1. Intent

Evolve the existing TRINETRA repository into an evidence-centric Defence Intelligence Operating System for authorised analysts. The platform brings approved collection, evidence preservation, data quality, entity and event analysis, investigations, geospatial and temporal context, analyst-reviewed AI assistance, reporting, collaboration, governance and operations into one coherent workspace.

TRINETRA is inspired by the intelligence-analysis workflow of Palantir Gotham. It is not a reproduction of proprietary software or a claim of feature parity.

## 2. Current repository baseline

The repository already contains two active foundations that must be reconciled rather than discarded:

- The Layer 1–5 FastAPI backend: authentication/RBAC, watchlists, source registry, collection planning and jobs, Redis/Celery dispatch, explicit RSS collection, raw evidence, SHA-256 storage, provenance, canonical-record seam, quality checks, exact deduplication and clustering.
- Existing investigation and UI work: `services/investigations/`, a lightweight V1 API and TUI, frontend investigation/graph/map/timeline/evidence/overview components, legacy scraper/discovery packages, Neo4j/Redis storage helpers and deployment manifests.

The repository also contains overlapping/legacy stacks and documentation that describe architecture beyond what is verified as operational. The first implementation task must inventory the actual code and tests; documentation or directory names are not proof of production capability.

## 3. Product goals

1. Preserve original evidence and make its provenance inspectable.
2. Collect only from authorised, public or explicitly supplied sources under documented source policies.
3. Normalise records without losing the original source representation.
4. Represent entities, events, claims, locations and relationships with explicit evidence links.
5. Support analyst-led investigations, timelines, graph exploration and contextual maps.
6. Distinguish source claims, extracted observations, analyst assessments and AI-generated suggestions.
7. Provide evidence-grounded search and AI assistance with human review.
8. Support collaboration, reporting, approval and audit workflows.
9. Enforce least privilege, investigation-level access, retention and export controls.
10. Operate incrementally on the existing repository, with measurable tests and reversible migrations.

## 4. Non-goals and anti-goals

- No autonomous weapon, weapons-system or force-control functions.
- No target selection, engagement recommendations, tactical route planning or operational targeting workflows.
- No bypass of authentication, CAPTCHAs, private profiles, paywalls or platform restrictions.
- No unauthorised access, covert collection or credential acquisition.
- No presentation of model-generated claims as verified facts.
- No wholesale rewrite or premature microservice/Kafka/Kubernetes expansion.
- No infrastructure component is adopted without a measured requirement and operational owner.

## 5. Approved product areas

The long-term catalogue is grouped into ten operating areas:

1. Intelligence command environment: command center, common operating picture, workspace, dashboards, situation monitoring and alerts.
2. Intelligence collection: source registry, authorised OSINT/news/web/social/document/media/API adapters, scheduler and collection health.
3. Evidence and data foundation: evidence vault, integrity, provenance, ingestion, normalisation, quality, deduplication, entity resolution, lineage, classification and export.
4. Intelligence analysis: entities, knowledge graph, link analysis, events, temporal/geospatial context, document/media analysis, multilingual processing, correlation, contradiction handling and search.
5. Investigation management: workspaces, cases, timelines, graphs, notes, evidence links, tasks and history.
6. Risk and situation assessment: analyst-led situation/risk/confidence assessments, source reliability, information gaps, early-warning indicators and change detection.
7. AI intelligence assistant: evidence-grounded Q&A, extraction, relationship suggestions, summarisation, translation, reporting assistance, model management and output verification.
8. Collaboration and reporting: team collaboration, annotations, tasks, reports, templates, evidence citations, approval and export.
9. Security, governance and compliance: identity, RBAC/ABAC, workspace isolation, audit, evidence-access history, retention, handling and approvals.
10. Platform and infrastructure: API gateway, integrations, plugins, notifications, jobs, observability, administration, backup/recovery, deployment and health.

The 94 feature names in the approved conversation catalogue are a long-term capability inventory, not a commitment to implement every feature in the first release.

## 6. Architecture

Use a modular monolith/service-oriented boundary first, following existing repository patterns. Keep the current FastAPI backend and Next.js frontend as the primary product surfaces while separating domain modules behind stable contracts. Keep asynchronous work on the existing Redis/Celery foundation until workload evidence justifies a change.

PostgreSQL is the authoritative transactional store. Existing raw object storage remains the evidence store behind an interface; MinIO-compatible storage may be used where deployment needs it. Neo4j is optional and must be introduced only after the canonical entity/relationship contract and graph query needs are proven. Search infrastructure must be benchmarked before choosing or expanding OpenSearch. Existing Leaflet mapping can be retained while the geospatial data model is clarified.

No database, graph, search, queue or deployment migration may silently fork the authoritative record. PostgreSQL remains the source of truth for core identity, case, evidence and audit metadata.

## 7. Trust and data model principles

- Preserve original bytes and source metadata separately from extracted derivatives.
- Every evidence item has stable identity, content hash, collection time, source reference, collector/version and provenance.
- A source claim is not automatically a fact.
- Entity resolution creates candidate matches with reasons and review state; it must not destructively merge records.
- Relationships and events carry evidence references, time semantics and confidence/provenance.
- Similarity is not identity; duplicate clustering is reversible and non-destructive.
- AI outputs are stored as derived artefacts, cite evidence, identify model/configuration and remain reviewable.
- Conflicts are retained and surfaced rather than silently overwritten.

## 8. Security and governance principles

Use least privilege and server-side authorisation for every object access. Apply workspace and investigation boundaries to evidence, cases, exports and graph/search queries. Record sensitive reads, writes, permission changes and exports. Enforce retention and deletion through explicit, auditable workflows. Validate and quarantine uploads; constrain outbound fetches against SSRF and source-policy violations. Treat source content and documents as untrusted data, including for AI prompt-injection purposes.

## 9. Phasing

- Phase 0: repository baseline, architecture reconciliation, test and migration health.
- Phase 1: complete evidence foundation and production migrations.
- Phase 2: canonical intelligence model, entities, events and relationships.
- Phase 3: investigation workspace and analyst workflows.
- Phase 4: contextual geospatial and temporal analysis.
- Phase 5: collection adapter expansion under approved-source policies.
- Phase 6: evidence-grounded AI assistance.
- Phase 7: collaboration and reporting.
- Phase 8: security/governance hardening.
- Phase 9: operational readiness and deployment validation.

The implementation plans split these into independently reviewable workstreams. Workstreams may overlap only after their interfaces and dependencies are agreed.

## 10. Success criteria

- Existing supported collection and evidence workflows remain functional throughout migration.
- Every reportable claim can be traced to stored evidence or is explicitly labelled as an assessment/hypothesis.
- Object-level access tests prove cross-user and cross-investigation isolation.
- Entity and relationship suggestions are non-destructive and reviewable.
- Collection policy and outbound-network protections are tested.
- Database migrations are repeatable from an empty database and upgrade a representative prior database.
- AI answers expose evidence references and clearly label uncertainty.
- Backup/restore and audit export are tested before production readiness.

## 11. Decisions left to implementation planning

The plans must verify actual modules and choose the smallest safe extension. They must not assume that legacy directories, architecture diagrams or old docs indicate live production use. Exact graph/search providers, deployment topology, classification taxonomy, retention periods and model providers remain configuration or later decision points; no unsupported defaults should be hard-coded.

## 12. Approaches considered

- **A — Incremental evolution of the existing stack:** lowest migration risk, but risks leaving overlapping legacy and active paths unresolved.
- **B — Modular Intelligence OS with incremental migration (approved):** retain working foundations, establish clear domain boundaries and evolve one independently testable area at a time.
- **C — Full rewrite:** rejected because it discards useful working collection/evidence code and creates unnecessary migration risk.

**Approved approach: B.**
