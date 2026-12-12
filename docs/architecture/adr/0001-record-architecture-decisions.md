# ADR-0001: Record architecture decisions

- **Status:** Accepted. The acceptance rule is amended by [ADR-0011](0011-product-owner-acceptance.md).
- **Date:** 2026-12-12
- **Issue:** #26 (epic #9)

## Context

Epic #9 turns TRINETRA into a desktop-first product plus a dedicated Linux distribution. Many of the choices are expensive
to reverse: the desktop runtime, the OS base, the update and signing chains, and where data lives. The epic forbids adopting
infrastructure "without a measured requirement and documented ADR". Issue #26 also says a framework or distro must not be
selected "without a reproducible spike/criteria".

## Decision

- Record every significant architecture decision as a numbered Markdown ADR in `docs/architecture/adr/`. Each ADR follows
  this structure: context, options, decision criteria, proposed or chosen option, consequences, rejected alternatives,
  open questions and follow-up issues.
- An ADR may only become **Accepted** when the evidence named in its *Decision criteria* exists in the repository, such as a
  spike report or measurements, and a maintainer approves it in a PR.
- Proposed defaults may guide planning. Work that would be costly to undo, such as shipping installers or migrating data,
  must wait for acceptance.
- `docs/architecture/adr/README.md` is the decision log and must be updated in the same PR as any ADR change.
- An accepted ADR is changed by writing a new ADR that supersedes it, never by silently editing it.

## Consequences

- Decisions stay traceable to evidence, and reviewers can see what is still open.
- Some planning has to proceed on proposed defaults, so the follow-up spikes (#32, #35) are on the critical path.

## Rejected alternatives

- **Decisions recorded only in issues or PR threads:** hard to find, and easy to contradict silently.
- **A single combined architecture document:** each decision has a different owner, its own evidence and a different
  timeline, so a single document can't carry a status per decision.
