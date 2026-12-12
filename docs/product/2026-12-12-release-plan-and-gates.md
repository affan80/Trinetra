# Release Plan, Surfaces and Release Gates

- **Issue:** #27
- **Status:** draft. **The release scope (MVP vs. later) is a proposal for product-owner approval.**

## 1. Product areas mapped to surfaces

Area numbers follow the spec, §5. Surfaces:

- **Desktop:** the native app on macOS, Linux and TRINETRA OS (ADR-0002).
- **Web:** the compatibility and admin UI.
- **OS:** TRINETRA OS system functions.
- **Server:** API, workers and storage.

Each cell shows what the surface provides and the release that first delivers it.

| # | Product area | Desktop | Web | OS | Server |
|---|---|---|---|---|---|
| 1 | Command environment | Command center, situation feed (R1; feed in R2) | Same views, read-mostly (R1) | Autostarts into the TRINETRA session (R2) | Read models with freshness (R1) |
| 2 | Collection | Watchlists, collection monitor, pause/cancel jobs (R1) | Source and policy admin (R1) | — | Registry, policies, scheduler, workers, adapters (R1; more adapters in R2) |
| 3 | Evidence and data | Evidence vault, provenance, lineage (R1); upload with quarantine (R2) | Evidence vault (R1) | Encrypted `/var` evidence store in standalone mode (R2) | Immutable store, hashing, dedup, migrations (R1) |
| 4 | Intelligence analysis | Map and timeline of evidence (R1); entities, graph, search (R2) | Read-only views (R2) | — | Entity, event and claim model; resolution; search (R2) |
| 5 | Investigations | Cases, membership, evidence links, notes (R1); case workspace (R2) | Case list and admin (R1) | — | Case domain and authorization (R1) |
| 6 | Risk and situation assessment | Analyst assessments (R2); indicators (R3) | Read (R2) | — | Assessment records (R2) |
| 7 | AI assistant | Cited Q&A, suggestion review (R3) | Review (R3) | Local inference option (later, #71) | Provider-neutral AI service (R3) |
| 8 | Collaboration and reporting | Annotations, report studio (R3) | Approval and export (R3) | — | Report and approval services (R3) |
| 9 | Security and governance | Keychain, locked IPC (R1) | Admin: users, roles, audit (R1) | Locked session, encryption, Secure Boot (R2) | AuthN/AuthZ, audit (R1); retention and classification (R4) |
| 10 | Platform and infrastructure | Signed installers and updates (R1) | — | Atomic updates, recovery, control center (R2) | CI, contracts, deployment profiles, backup, observability (R0/R1) |

## 2. Releases: MVP vs. later (proposed)

| Release | Name | Audience | Scope | Out of scope |
|---|---|---|---|---|
| **R0** | Foundation | Internal only, no user release | CI (#63); fix the high and critical baseline risks (R-02 to R-05, R-10, R-12, R-14 to R-17, R-22); real migrations (#47); API contracts (#41); consolidate legacy paths (#42) | New features |
| **R1 (MVP)** | Connected analyst desktop | Pilot analyst teams with a TRINETRA server | Desktop app on macOS and Linux (x86_64, arm64), connected mode. Areas **1, 2, 3, 9, 10** at core level. Area **4**: map and timeline of evidence only. Area **5**: basic cases (lifecycle, membership, evidence links, notes). Web compatibility UI. | TRINETRA OS, standalone mode, entities/graph, AI, reporting, offline packages |
| **R2** | TRINETRA OS and intelligence model | Pilot plus dedicated workstations | TRINETRA OS image, x86_64 (#35 to #40); standalone mode; entity, event and relationship model with review; graph and search; case workspace with timeline, map and tasks; analyst assessments; upload and quarantine | AI, reporting, arm64 OS image |
| **R3** | Assisted analysis and reporting | General availability candidate | AI assistant with citations (#54, #55); collaboration and report studio (#56, #57); offline evidence packages (#62); local OS user profiles (#72) | — |
| **R4** | Governance and GA | General availability | Classification, retention and legal hold (#60); complete audit export; arm64 TRINETRA OS image; extension framework (#70); full release qualification (#65) | — |

**Why this order:**
- The roadmap requires the evidence foundation before the intelligence model, and the model before AI.
- Basic cases are pulled into R1 because analysts need somewhere to organise evidence. They depend only on the evidence
  and authorization contracts, not on the entity model.
- TRINETRA OS follows the desktop app, because the app is the OS's main session.

## 3. Release gates

A release ships only when **every** gate below is met, with evidence attached to the release PR (`dev` → `main`).
Gates G0 to G8 come from the roadmap; the conditions make them measurable.

### Gates for every release

| Gate | Pass condition |
|---|---|
| **GA-1 Tests** | CI is green on the release commit: the full test suite, lint, and frontend/desktop builds. Known failures are listed in the release notes with their issue, never hidden. |
| **GA-2 Security** | No open critical vulnerability. High-severity ones have an issue and a dated exception. The IDOR test matrix passes for every object type in scope. |
| **GA-3 Requirements** | Every requirement planned for the release is **Exists**, with evidence (a test or reproducible check) linked in the catalogue. Nothing is marked as done without evidence. |
| **GA-4 Data integrity** | Migrations upgrade and downgrade on an empty database and on a representative database; an evidence hash check passes on the upgraded data. |
| **GA-5 Supply chain** | Signed artifacts, SBOM, checksums and release notes are published (NFR-SUP-04). |
| **GA-6 Safe use** | Safe-use review completed: no feature in the release enables targeting, covert collection or unreviewed AI claims (NFR-SAFE). |

### Release-specific gates

| Release | Roadmap gates | Additional pass conditions |
|---|---|---|
| R0 | G0 | CI runs on every PR to `dev`. The #25 baseline risks R-02–R-05, R-10, R-12, R-14–R-17 and R-22 are closed with regression tests. `create_all` is replaced by reversible migrations. |
| R1 | G1 | Journeys J-AN-1/2/3/4, J-INV-1 (basic), J-ADM-1/2/3 and J-OPS-1/2/5 pass end-to-end scripted tests. NFR-ACC-01–04 pass. NFR-PERF-01–06 meet their targets on reference hardware. A restore drill meets RPO and RTO. Desktop installers are signed and notarized for all 4 targets (ADR-0009). |
| R2 | G2, G3 (partial), G4 | J-OPS-3/4 pass on the named x86_64 reference hardware (Secure Boot with the 2023 CA, LUKS2, update and rollback). Standalone mode passes NFR-OFF-03. Entity resolution never merges destructively (homonym and conflict tests). Graph and search IDOR tests pass. Approximate locations are never rendered as exact. |
| R3 | G3, G5, G6 | The AI evaluation set shows that every factual answer cites evidence or abstains, and prompt-injection tests pass. Every report statement cites accessible evidence. Export excludes unapproved or inaccessible evidence. |
| R4 | G7, G8 | Retention and legal-hold dry-run and audit tests pass. Backup, restore and observability are verified on every supported profile. Full release qualification (#65) passes on the published support matrix, including arm64 TRINETRA OS. |

## 4. Open questions for the product owner

1. **Approve the release scope.** In particular: basic cases in R1, and TRINETRA OS in R2 rather than R1.
2. **Confirm the proposed numbers:**
   - performance: NFR-PERF;
   - availability: 99.5%;
   - backups: RPO 24 h, RTO 4 h;
   - support window: 3 months after the next release;
   - fix times: 7 days for critical, 30 days for high.
3. **Add an Investigator role** alongside ADMIN, ANALYST and VIEWER (FR-SEC-03), or model case leads as case-level
   permissions only.
4. **Pilot audience for R1**, and the reference hardware for performance testing (also needed by #32, #35 and #36).
