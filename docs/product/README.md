# TRINETRA OS: Product Requirements

- **Issue:** #27 (epic #9, Phase 0)
- **Status:** draft for product-owner approval
- **Date:** 2026-12-12

This folder defines **who** TRINETRA OS is for, **what** it must do, **when** each capability ships, and **how a release
is judged ready**. Architecture lives in [`../architecture/`](../architecture/), and the code baseline lives in
[`../architecture/inventory/2026-12-12-repository-baseline.md`](../architecture/inventory/2026-12-12-repository-baseline.md).

| Document | Contents |
|---|---|
| [Personas and journeys](2026-12-12-personas-and-journeys.md) | Analyst, investigator, administrator and operator, plus their end-to-end journeys |
| [Requirements catalogue](2026-12-12-requirements-catalogue.md) | Traceable functional and non-functional requirements, each with its current status, evidence, verification and owner |
| [Release plan and gates](2026-12-12-release-plan-and-gates.md) | Product areas mapped to the desktop, web, OS and server surfaces; MVP vs. later; measurable release gates |
| [Compatibility and versioning policy](../architecture/compatibility-and-versioning.md) | Version scheme, client/server compatibility, policy for the web, API, V1, TUI, CLI and data surfaces, deprecation, support lifecycle |

## Rules for this catalogue

1. **Nothing is shown as implemented without evidence.** Every requirement has a *Current status*:
   - **Exists:** working today, backed by a test or a reproduced behaviour cited from the #25 baseline.
   - **Partial:** code exists, but a known defect or gap (cited as `R-xx`) means the requirement is not met.
   - **Not started:** no working implementation. Legacy demo code, such as the V1 investigations service, does not count.
2. **Every requirement is traceable:** ID → persona and journey → owning issue → verification method → release gate.
3. **Numbers are proposals until approved.** Targets marked *(proposed)* need product-owner confirmation and may be tuned
   with evidence from the #32 and #35 spikes.
4. Change the status of a requirement only in the PR that adds the evidence.

## Fixed product-owner inputs (2026-12-12)

| Input | Decision |
|---|---|
| Desktop OSs | macOS and Linux (Windows deferred) |
| Architectures | x86_64 and arm64 |
| Data authority | Server first; optional standalone install |
| Air-gapped operation | Not required. A TRINETRA OS first run on a LAN or in standalone mode still needs no public internet (epic #12). |
| TRINETRA OS session | The normal analyst session is locked down |
| Disk encryption | Mandatory |

## Safe-use boundary (applies to every requirement)

These come from the spec, §4.

- Only authorised public or analyst-supplied sources.
- No targeting, weapon control, tactical route planning or engagement workflows.
- No bypass of authentication, CAPTCHAs, paywalls or private profiles.
- AI output is never presented as verified fact.

Requirements `NFR-SAFE-*` make these testable.
