# ADR-0008: Signing, secure boot and supply chain

- **Status:** Accepted (evidence pending). Accepted by the product owner on 2026-12-12 under [ADR-0011](0011-product-owner-acceptance.md);
  the decision criteria below are now mandatory verification gates.
- **Proposed default:**
  - **Boot:** UEFI Secure Boot through the **upstream distribution's signed shim and kernel**. We don't sign our own
    kernel and ship no out-of-tree modules by default.
  - **OS images and server images:** **cosign** signatures plus an **SBOM** and build provenance.
  - **macOS app:** **Developer ID** signing with the hardened runtime, and **notarization**.
  - **Linux app:** a signed package or updater signature (#34).
  - **Disk:** **mandatory** full-disk encryption (product-owner input), optionally bound to the TPM.
- **Decided by:** #40 (signed updates and rescue), #59 (supply-chain hardening), #36 (image)
- **Date:** 2026-12-12
- **Issue:** #26 (epic #9). Related: #34, #36, #37, #40, #59.

## Context

- Epic #12 asks for signed system artifacts, a verified update chain, SBOMs, vulnerability scanning and secure-boot
  strategy, without silently disabling host security controls.
- Epic #11 asks for signed installers and notarization where required.
- The current repository has unpinned dependencies and no CI (#25 R-37, R-38).

## Proposed default

| Artifact | Signing | Verification point | Key custody |
|---|---|---|---|
| Bootloader and kernel | Upstream distro (Microsoft-signed shim → distro keys). Current shims are signed with the **Microsoft UEFI CA 2023**; the 2011 CA expired in June 2026. | UEFI firmware, which must trust the 2023 CA. Some arm64 laptops ship with the third-party CA disabled, which affects ADR-0009 hardware. | Upstream; nothing held by us |
| OS image (bootc OCI) | cosign (key-based or keyless via OIDC in CI) | Container signature policy on the device before `bootc upgrade` | CI signing identity; offline root for key rotation |
| Server and service images | cosign | Pull policy in standalone mode; deployment checks on servers | Same as above |
| macOS app | Developer ID Application certificate, hardened runtime, notarization | Gatekeeper | Apple Developer account; certificate in CI secrets with restricted access |
| Desktop updater feed | Updater signing key (ADR-0007) | App before installing an update | Separate key from code signing; offline backup; rotation documented |
| Linux app package | Package-format signature (#34) | Package manager or updater | CI |

**Supply chain, enforced in CI (#63):**

- Pinned dependencies with lock files for Python, npm and Rust (if ADR-0002 A is accepted).
- An SBOM for every image and app build.
- Vulnerability scanning that fails on critical findings without an exception record.
- Build provenance attestations.
- Reproducible-build checks for the OS image (ADR-0003 criteria).

**Disk encryption (mandatory, product-owner input 2026-12-12):**

- The TRINETRA OS installer (#37) always sets up LUKS2 full-disk encryption; there is no unencrypted install path.
- TPM2 binding is optional and always comes with a recovery key.
- On macOS and other Linux, the app requires FileVault or full-disk encryption before it keeps any local cache (ADR-0006).
- The installer never silently disables encryption or Secure Boot.

## Decision criteria (#36, #40, #59)

| Criterion | Pass condition |
|---|---|
| Secure Boot | The OS image boots with Secure Boot on, using only upstream-signed boot components, on reference hardware trusting the 2023 CA |
| Image signatures | A device refuses to deploy an unsigned image, or one signed by an unknown key |
| macOS | The app passes Gatekeeper on a clean Mac (signed, hardened runtime, notarized, stapled) |
| SBOM and scanning | Every release artifact has an SBOM, and CI blocks critical vulnerabilities unless an exception record exists |
| Encryption | Every TRINETRA OS install is LUKS2-encrypted; recovery-key unlock works |
| Key custody | Each key has a named owner, a documented rotation, and a tested revocation drill |

> If #35 accepts ADR-0003 option B, our own Secure Boot keys are likely needed (UKI/verity), and this ADR must be
> superseded rather than edited.

## Consequences

- No custom kernel signing and no MOK enrolment flow: lower operational risk, but third-party kernel modules (some
  GPU drivers) are unsupported unless upstream signs them. This affects the hardware matrix (ADR-0009).
- Keys and certificates need an owner, a rotation runbook and break-glass procedures (#59, #64).

## Rejected alternatives

- **Our own Secure Boot keys / MOK:** a large operational burden, and it complicates installation on stock hardware.
- **Disabling Secure Boot for compatibility:** violates "do not silently disable host security controls".
- **Unsigned images relying on registry access control:** does not survive a registry compromise.

## Open questions

- Key-based vs. keyless (OIDC) cosign signing for an organisation without a public CI identity.
- Measured boot and remote attestation: probably later, and only if the #27 requirements ask for it.
