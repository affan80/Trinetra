# ADR-0009: Supported platforms and CPU architectures

- **Status:** Accepted (evidence pending). Accepted by the product owner on 2026-12-12 under [ADR-0011](0011-product-owner-acceptance.md);
  the decision criteria below are now mandatory verification gates.
- **Proposed default:**
  - **Desktop app:** macOS and Linux, each on **x86_64 and arm64**.
  - **TRINETRA OS image:** **x86_64 first**, then **arm64** once a reference arm64 machine passes the #35/#36 hardware
    criteria.
  - **Server images:** multi-arch (x86_64 and arm64).
- **Decided by:** #36 (image), #34 (desktop packaging), #65 (release qualification)
- **Date:** 2026-12-12
- **Issue:** #26 (epic #9). Related: #11, #12, #34, #36, #65.

## Context

Product-owner input: macOS and Linux desktops; x86_64 and arm64 CPUs; Windows deferred. The OS distribution depends on UEFI
hardware support. arm64 laptops vary widely in upstream Linux support (firmware, GPU, suspend), while macOS on Apple
Silicon is a well-defined target.

## Proposed default

- The **desktop app** is built and tested for all four combinations: macOS arm64, macOS x86_64, Linux x86_64 and
  Linux arm64. On macOS it ships either as a universal binary or as separate per-architecture builds, chosen in #34.
- **TRINETRA OS:**
  - x86_64 is the first supported target.
  - arm64 images are built in CI from the start, so the pipeline doesn't drift.
  - arm64 is declared **supported** only when a named reference device passes the ADR-0003 and ADR-0004 criteria.
  - Apple Silicon Macs are **not** an OS install target.
- **Server and standalone images** are built multi-arch, because standalone mode runs them on the workstation (ADR-0005).
- **Windows** is out of scope. Adding it later needs a new ADR, since it affects ADR-0002's engine-consistency argument.

## Decision criteria (#34, #36, #65)

| Criterion | Pass condition |
|---|---|
| Desktop builds | All four desktop targets build from CI and pass the #32 criteria on real hardware |
| OS image, x86_64 | A named x86_64 reference device passes the ADR-0003 and ADR-0004 criteria |
| OS image, arm64 | A named arm64 reference device passes the same criteria, including Secure Boot with the 2023 CA. Until then, arm64 stays "built, not supported". |
| Server images | Multi-arch images pass the backend test suite on both architectures |

The draft support matrix lives in [`../desktop-os/support-matrix.md`](../desktop-os/support-matrix.md).

## Consequences

- CI needs native or emulated arm64 runners for builds and tests (#63). Emulation is acceptable for builds; tests on
  real arm64 are required before release (#65).
- Some dependencies used outside the active stack lack arm64 wheels or are heavy to build (for example `models/*`).
  They aren't part of the desktop or server images and stay out of scope.

## Open questions

- Reference hardware list per architecture (#27, #36).
- Minimum macOS version. Draft: the current and previous two major versions.
