# ADR-0011: Product-owner acceptance ahead of spike evidence

- **Status:** Accepted
- **Amends:** [ADR-0001](0001-record-architecture-decisions.md) (the acceptance rule only; the rest of ADR-0001 stands)
- **Date:** 2026-12-12
- **Issue:** epic #9

## Context

Under ADR-0001, an ADR becomes Accepted only once the evidence named in its decision criteria exists. On 2026-12-12 the
product owner accepted ADRs 0002–0009 before the spikes in #32 and #35 had run, so that the programme can plan and build
against fixed decisions. ADR-0001 forbids silent edits, so that change of process is recorded here.

## Decision

1. The **product owner may accept an ADR before its evidence exists**. The decision log records this as
   **Accepted (evidence pending)**, with the issues that will produce the evidence.
2. For those ADRs, the **decision criteria become mandatory verification gates** in the named issues (#32, #34, #35,
   #36, #38, #40, #61, …). They are no longer selection criteria.
3. Work that is **costly to undo** still waits for the relevant criteria to pass, as ADR-0001 requires. That includes
   shipping signed installers or OS images to users, migrating production data, and enabling automatic updates.
4. If a criterion fails, the decision is changed by a **superseding ADR**, never by a silent edit. Each ADR's named
   fallback is the first candidate, for example Electron in ADR-0002 or Debian with mkosi in ADR-0003.
5. Once the evidence is merged and every criterion passes, the log entry changes from **Accepted (evidence pending)** to
   **Accepted**, in the PR that adds the evidence.

## Consequences

- Teams can start building on Tauri, bootc, GNOME, Podman Quadlet and the other accepted defaults now.
- The spikes are no longer optional. A failing spike causes visible re-work, through a superseding ADR, rather than a
  quiet change of course.
