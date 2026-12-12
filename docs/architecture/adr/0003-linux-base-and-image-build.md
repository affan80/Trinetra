# ADR-0003: Linux base distribution and image build

- **Status:** Accepted (evidence pending). Accepted by the product owner on 2026-12-12 under [ADR-0011](0011-product-owner-acceptance.md);
  the decision criteria below are now mandatory verification gates.
- **Proposed default:** an image-based atomic OS built as a bootable container (bootc, Fedora/CentOS family).
  **Alternative:** Debian stable built with mkosi and A/B updates.
- **Decided by:** the reproducible prototype images in #35
- **Date:** 2026-12-12
- **Issue:** #26 (epic #9). Related: #12, #35, #36, #37, #40.

## Context

Epic #12 requires TRINETRA OS to meet all of the following:

- based on a **maintained upstream distribution**, with no new kernel and no large forks;
- a reproducible image from versioned source;
- tested install, upgrade, rollback and recovery;
- signed artifacts;
- a clean install that reaches the TRINETRA desktop.

The team already builds and runs everything with Docker (the `backend/Dockerfile` and `frontend/Dockerfile` images,
`docker-compose.yml`). Air-gapped operation is not required (product-owner input), so online update channels are acceptable.

## Options

| Option | Build tooling | Update and rollback | Strengths | Weaknesses |
|---|---|---|---|---|
| **A. bootc (Fedora Atomic / CentOS Stream family)** | The OS is defined in a `Containerfile` and built and pushed like an OCI image. | Atomic, image-based. The previous deployment is kept for **manual** rollback (`bootc rollback`). **Automatic** rollback after a failed boot needs greenboot or boot counting, which we add. | Reuses container skills and registries; images can be signed with cosign (ADR-0008); upstream SELinux and Secure Boot. Fedora has strong desktop and hardware support. | Fedora's ~13-month release lifecycle means a frequent rebase cadence; the CentOS Stream base has older desktop components. A newer ecosystem. |
| **B. Debian stable + mkosi + systemd-sysupdate** | mkosi builds disk images from Debian packages. | A/B partitions via systemd-sysupdate. | Long, conservative support (about 5 years with LTS) and a huge package base. | More assembly is ours: A/B layout, update server, rollback logic. Older desktop stack. A typical verity/UKI A/B setup needs **our own Secure Boot signing keys**, which ADR-0008 currently rejects. |
| C. Conventional package-managed distro (Ubuntu/Debian + apt) | live-build or Ubuntu tooling | In-place package upgrades | Familiar. | Weak atomicity and rollback; image drift between installs. Conflicts with the epic's "no destructive upgrade by default". |
| D. NixOS | Declarative Nix configuration | Generations with rollback | Strong reproducibility and rollback. | A steep learning curve with a small hiring pool; a nonstandard filesystem layout makes vendor and driver support harder. |
| E. Ubuntu Core (snaps) | Snapcraft | Transactional | Strong confinement. | Snap-centric. Its desktop variant is not established enough for an analyst workstation. |

## Decision criteria for the #35 prototypes

Build A and B prototypes from versioned source in CI, then test each on x86_64 VMs and one physical laptop per architecture.

| Criterion | Pass condition |
|---|---|
| Reproducible build | Two clean builds from the same commit produce equivalent images (the package manifest and SBOM match). CI comes from #63; see the [spike protocol](README.md#spike-protocol-32-35). |
| Install → desktop | A clean install boots into the TRINETRA session (ADR-0004) without manual steps |
| Update and rollback | An update applies atomically. A forced boot failure rolls back automatically (greenboot or boot counting, set up and tested in the prototype). User data under `/var` survives. |
| Security maintenance | Upstream security updates for the base are available for ≥ 3 years, or a documented rebase procedure exists |
| Secure Boot | Boots with UEFI Secure Boot enabled using upstream-signed components (ADR-0008), on firmware that trusts the **Microsoft UEFI CA 2023**. The 2011 CA expired in June 2026, and newer shims are signed with the 2023 CA. |
| Hardware | Graphics, Wi-Fi, suspend/resume, external monitors and HiDPI work on the reference hardware |
| Team effort | A documented release can be built and published by one engineer in ≤ 1 day |

## Proposed default: A (bootc)

- The image is a `Containerfile`, which fits how the team already builds, signs (ADR-0008) and ships software.
- Atomic deployments with built-in rollback satisfy "install, upgrade, rollback tested" without a custom A/B engine.
- The base bootc image contains **no desktop**. The prototype starts from a **Fedora Atomic desktop (Silverblue-derived)
  bootc image**, or adds GNOME in the `Containerfile`, and records which approach was used.
- The prototype should start on **Fedora** for desktop and hardware support and record the measured rebase effort.
  If the 13-month lifecycle proves too costly, a **CentOS Stream / AlmaLinux bootc** base is the long-lifecycle fallback
  within the same tooling.

## Consequences

> ADR-0005, ADR-0007 and ADR-0008 currently assume option A (bootc). If #35 accepts option B, those ADRs must be revisited
> in the same PR. In particular, option B likely needs our own Secure Boot keys, which reverses part of ADR-0008.

- The OS release pipeline is container-native: build → scan → SBOM → sign → push → `bootc upgrade` (ADR-0007).
- The TRINETRA desktop app (ADR-0002) is installed into the image at build time and is not updated separately
  on TRINETRA OS.
- `/usr` is read-only at runtime. Mutable state lives in `/etc` and `/var`, so evidence and service data must live under
  `/var` (ADR-0005, ADR-0006).

## Rejected alternatives

- **C:** in-place package upgrades conflict with the atomic, non-destructive upgrade requirement.
- **D:** the operational and hiring cost isn't justified given A and B.
- **E:** the desktop maturity and snap-only packaging constrain a workstation product.
- **Writing a kernel or a distro from scratch:** an explicit non-goal of epic #12.

## Open questions

- Fedora cadence vs. CentOS Stream lifecycle: decide on measured rebase cost in #35.
- arm64 OS image hardware targets (ADR-0009).
- Where the image registry and update server are hosted (#40, #43).
