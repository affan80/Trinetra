# TRINETRA Support Matrix (draft)

- **Status:** Draft for #27 and #65 to confirm. Nothing here is supported until it passes release qualification (#65).
- **Issue:** #26 (epic #9). See ADR-0009.

## Desktop app

| OS | Versions (draft) | x86_64 | arm64 | Notes |
|---|---|---|---|---|
| macOS | Current and previous two major versions | Planned | Planned | Developer ID and notarization (ADR-0008); client-only in v1 (ADR-0005); FileVault required for the local cache |
| TRINETRA OS | Current release | Planned (first) | Planned (after a reference device qualifies) | App is part of the image; atomic updates (ADR-0007) |
| Other Linux | Distributions chosen in #34, with WebKitGTK if ADR-0002 option A is accepted (draft: current Ubuntu LTS and Fedora) | Planned | Planned | Package format decided in #34 |
| Windows | — | Not in scope | Not in scope | Needs a new ADR |

## TRINETRA OS

| Item | Draft target |
|---|---|
| Firmware | UEFI with Secure Boot enabled (ADR-0008); legacy BIOS unsupported |
| x86_64 | Reference laptop and desktop to be named in #36 |
| arm64 | Reference device to be named in #36. Apple Silicon is **not** an install target |
| Minimum hardware | To be set in #27 (draft: 4 cores, 16 GB RAM for standalone; 8 GB for connected; 128 GB SSD) |
| Graphics | Upstream-signed drivers only; no out-of-tree modules by default |
| Disk encryption | LUKS2 full-disk encryption on every install (mandatory) |
| Secure Boot CA | Firmware must trust the Microsoft UEFI CA 2023; for arm64, the third-party CA must be enabled |

## Server and standalone services

| Item | Draft target |
|---|---|
| Host OS | Linux with Docker/Compose (connected server) or Podman/Quadlet (standalone) |
| Architectures | Multi-arch images: x86_64 and arm64 |
| Database | PostgreSQL 16 (current Compose version) |
| Browser for the web compatibility UI | Current Chromium-based browsers, Firefox and Safari |

## Not supported (first release)

Windows; air-gapped installation and updates; offline writes on the desktop (ADR-0006); 32-bit architectures; legacy BIOS boot.
