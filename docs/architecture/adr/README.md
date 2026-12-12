# Architecture Decision Records

This directory holds TRINETRA's architecture decision records (ADRs) and the decision log.
ADR-0001 defines the process.

**Statuses:**

| Status | Meaning |
|---|---|
| **Proposed** | Options, criteria and a recommended default are written down, but the evidence (a spike or measurement) is not in yet. Work may plan against it, but must not commit to it irreversibly. |
| **Accepted (evidence pending)** | The product owner accepted it before the evidence exists ([ADR-0011](0011-product-owner-acceptance.md)). Work may build on it, but costly-to-undo steps wait for the decision criteria, which are now mandatory verification gates. |
| **Accepted** | Evidence meets the ADR's decision criteria, and a maintainer approved it in a PR. |
| **Superseded** | Replaced by a later ADR, linked in both directions. |
| **Rejected** | Considered and deliberately not taken. |

## Inputs fixed by the product owner (2026-12-12, issue #26)

| Input | Decision |
|---|---|
| Desktop operating systems for the first release | **macOS and Linux** (Windows deferred) |
| CPU architectures | **x86_64 and arm64** |
| Data authority | **Server first.** Server PostgreSQL is authoritative; a standalone local install is optional. |
| Air-gapped operation | **Not required** for the first release. Internet access may be assumed for updates and map tiles. |
| TRINETRA OS session | The **normal analyst session is locked down**: no terminal and no app installs without admin rights. Kiosk mode is fully locked. |
| Disk encryption | **Mandatory** on every desktop that holds TRINETRA data: LUKS2 on TRINETRA OS, FileVault on macOS, full-disk encryption on other Linux. |
| Rust | The team accepts long-term Rust maintenance, so Tauri stays the proposed default. |
| ADRs 0002–0009 (epic #9) | **Accepted** by the product owner, ahead of spike evidence ([ADR-0011](0011-product-owner-acceptance.md)) |
| Identity (epic #9) | **Local accounts on the TRINETRA server** ([ADR-0010](0010-identity-and-accounts.md)) |

## Changes that always need an accepted ADR

Epic #9 forbids these without an explicit, approved ADR. A PR that adds any of them is blocked until an ADR covering it is
**Accepted**:

- **Writing or forking a kernel.** TRINETRA OS is built on an upstream distribution (ADR-0003).
- **Adding a message broker or streaming platform** (Kafka or similar). Existing Kafka code is legacy, marked for removal
  in the [repository baseline](../inventory/2026-12-12-repository-baseline.md).
- **Adopting Kubernetes or another orchestrator** for deployment. The supported profiles are Compose (server) and Podman
  Quadlet (standalone, ADR-0005). The existing `k8s/` manifests are broken and marked for replacement.
- **Splitting the backend into separately deployed microservices.** The approved approach is incremental modularisation
  inside the existing services.
- **Adding a new datastore that holds authoritative data.** PostgreSQL is the single authority (ADR-0006).

Reviewers check for these, and a PR that adds one must link its ADR.

## Decision log

| ADR | Title | Status | Decision | Evidence from | Date |
|---|---|---|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | **Accepted** | MADR-style ADRs with an evidence gate | this PR | 2026-12-12 |
| [0002](0002-desktop-runtime.md) | Native desktop runtime | **Accepted (evidence pending)** | Tauri 2 (fallback: Electron) | #32 spike | 2026-12-12 |
| [0003](0003-linux-base-and-image-build.md) | Linux base and image build | **Accepted (evidence pending)** | Image-based atomic OS via bootc (alternative: Debian + mkosi) | #35 spike | 2026-12-12 |
| [0004](0004-desktop-environment.md) | Desktop environment | **Accepted (evidence pending)** | Stock GNOME on Wayland with a TRINETRA session | #35, #38 | 2026-12-12 |
| [0005](0005-local-service-model.md) | Local service model | **Accepted (evidence pending)** | Desktop is a client; standalone runs existing images as Podman systemd units (Linux only) | #39, #43 | 2026-12-12 |
| [0006](0006-data-authority.md) | Local vs remote data authority | **Accepted (evidence pending)** | Server PostgreSQL authoritative; read-only desktop cache (only on encrypted disks); no offline writes in v1 | #61 | 2026-12-12 |
| [0007](0007-update-model.md) | Update model | **Accepted (evidence pending)** | Signed app self-update on macOS/Linux; atomic OS-image updates on TRINETRA OS | #34, #40 | 2026-12-12 |
| [0008](0008-signing-and-secure-boot.md) | Signing, secure boot and supply chain | **Accepted (evidence pending)** | Upstream-signed boot chain; cosign + SBOM; Apple notarization | #40, #59 | 2026-12-12 |
| [0009](0009-supported-architectures.md) | Supported platforms and architectures | **Accepted (evidence pending)** | Desktop app: macOS and Linux on x86_64 and arm64. OS image: x86_64 first, arm64 next. | #36 | 2026-12-12 |
| [0010](0010-identity-and-accounts.md) | Identity and user accounts | **Accepted** | Local accounts on the TRINETRA server; no SSO in v1 | #58 (verification) | 2026-12-12 |
| [0011](0011-product-owner-acceptance.md) | Product-owner acceptance ahead of evidence | **Accepted** | Amends ADR-0001: owner may accept; criteria become verification gates | — | 2026-12-12 |

**Related documents:**

- [`../desktop-os/architecture.md`](../desktop-os/architecture.md): system context and deployment diagrams
- [`../desktop-os/threat-boundaries.md`](../desktop-os/threat-boundaries.md): trust boundaries and controls
- [`../desktop-os/support-matrix.md`](../desktop-os/support-matrix.md): draft support matrix
- [`../inventory/2026-12-12-repository-baseline.md`](../inventory/2026-12-12-repository-baseline.md): repository baseline (#25)
- [`../compatibility-and-versioning.md`](../compatibility-and-versioning.md): versioning, compatibility and deprecation policy
- [`../contracts/README.md`](../contracts/README.md): domain boundaries and API contracts (#41)

## Spike protocol (#32, #35)

These rules make the spike results reproducible.

- **Code:** throwaway branches named `spike/<issue>-<topic>`, never merged into `main`. The commit SHA goes in the report.
- **Report:** `docs/architecture/spikes/<issue>-<topic>.md`. It records:
  - the hardware, OS and software versions of each test machine;
  - the exact commands run;
  - the raw measurements;
  - a pass/fail row for **every** decision criterion in the ADR.
- **Reference hardware:** named in the report. #27/#36 confirm the final list, but each spike must name at least one
  machine per target it measures.
- **CI:** criteria that say "built from CI" or "two CI builds" depend on #63. Until CI exists, a spike may run the same
  scripted build twice on a clean runner and record that it did.
- **Acceptance:** an ADR moves to **Accepted** in the PR that adds the spike report, once every criterion passes.

## Adding an ADR

1. Copy the structure of an existing ADR and give it the next number.
2. Open a PR with status **Proposed**, and add a row to the decision log above.
3. Change the status to **Accepted** only in a PR that links the evidence (spike report, benchmark, review) and
   shows that every decision criterion is met.
