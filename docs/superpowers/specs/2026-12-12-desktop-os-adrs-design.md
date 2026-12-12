# Desktop and TRINETRA OS ADRs: Design (short)

**Issue:** #26 · **Epic:** #9 · **Status:** approved by the product owner on 2026-12-12

## Intent
Record the architecture decisions for the desktop app and the TRINETRA OS distribution before any building starts.
Each decision has explicit criteria, so the #32 and #35 spikes can settle it with evidence instead of preference.

## Inputs from the product owner
- Desktop OSs: macOS and Linux.
- CPU architectures: x86_64 and arm64.
- Data: server first, local optional.
- Air-gapped operation: not required.
- TRINETRA OS: the normal analyst session is locked down (no terminal or app installs without admin rights).
- Full-disk encryption: mandatory on every desktop holding TRINETRA data.
- Rust: acceptable for long-term maintenance, so Tauri stays the proposed default.

## Review
An independent reviewer read the draft ADRs. Its corrections are applied: manual vs automatic bootc rollback, updater rollback is ours to build, the bootc base has no desktop, the Secure Boot 2023 CA, SQLite as the silent default, static-export deep links, spike coverage of all four targets, decision criteria for every ADR, and the tile and web-UI trust boundaries.

## Goals
- One ADR per decision area named in #26, plus a decision log.
- Diagrams, trust boundaries and a draft support matrix.
- Every non-trivial choice stays **Proposed**, with measurable acceptance criteria and a follow-up owner.

## Non-goals
- Selecting a framework or distro without a spike. #26 forbids it.
- Code, prototypes or infrastructure changes.

## Approaches
| Approach | Trade-off | Decision |
|---|---|---|
| One ADR per decision, plus a decision log and separate architecture docs | Each decision can be reviewed and accepted on its own timeline | **Chosen** |
| One combined architecture document | Can't carry a status per decision | Rejected |

## Deliverables
- `docs/architecture/adr/`: README (decision log) and ADR-0001 to ADR-0009.
- `docs/architecture/desktop-os/`: `architecture.md`, `threat-boundaries.md`, `support-matrix.md`.
