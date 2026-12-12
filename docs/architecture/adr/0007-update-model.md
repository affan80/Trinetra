# ADR-0007: Update model

- **Status:** Accepted (evidence pending). Accepted by the product owner on 2026-12-12 under [ADR-0011](0011-product-owner-acceptance.md);
  the decision criteria below are now mandatory verification gates.
- **Proposed default:**
  - **Desktop app on macOS and general Linux:** signed self-update through the runtime's updater (ADR-0002), with signature
    verification before install. Rollback on failure is **built by us**; the runtime updaters don't provide it.
  - **TRINETRA OS:** the app is **part of the OS image**, and the whole system updates **atomically**
    (`bootc upgrade`/rollback, ADR-0003).
  - **Server:** versioned, signed container images, with database migrations gated by Alembic.
- **Decided by:** #34 (desktop packaging), #40 (OS updates), #43/#64 (server deployment)
- **Date:** 2026-12-12
- **Issue:** #26 (epic #9). Related: #34, #40, #43, #47, #64.

## Context

Epic #11 says app updates verify signatures and recover from interrupted updates. Epic #12 asks for a verified update
chain and no destructive upgrade by default. Air-gapped updates are not required.

## Proposed default

| Component | Channel | Mechanism | Verification | Rollback |
|---|---|---|---|---|
| Desktop app (macOS) | `stable`, `beta` | Runtime updater feed over HTTPS | Updater signature, plus Apple notarization (ADR-0008) | **To be built** (not a runtime feature): keep the previous bundle and restore it if the new one fails its first launch |
| Desktop app (generic Linux) | `stable`, `beta` | Runtime updater (both Tauri's and Electron's Linux self-update target AppImage), or the package format chosen in #34 | Updater signature, or package signature | As above, or a package downgrade |
| TRINETRA OS (including the app) | `stable`, `beta` | `bootc upgrade` from a signed OCI image | cosign signature checked by the container signature policy | Manual `bootc rollback`; automatic rollback after a failed boot via greenboot or boot counting (ADR-0003) |
| Server and standalone services | version tags | Pull a new image tag; restart the units | cosign-signed images | Previous tag, **only** if the DB migration is reversible |

**Compatibility rules:**

- The desktop app and the server negotiate an API version (#41). The app refuses to connect to an unsupported server and
  shows the reason.
- Every schema change ships a reversible Alembic migration, tested for upgrade and downgrade. This requires replacing the
  current `create_all` stub (#25 R-22, #47).
- The app never updates itself on TRINETRA OS, so there is a single source of truth for what's installed.

## Decision criteria (#34, #40)

| Criterion | Pass condition |
|---|---|
| Signature enforcement | A tampered or unsigned update is rejected by the app updater and by the OS image policy |
| Interrupted update | Killing the process or cutting power mid-update leaves a bootable OS and a launchable app |
| Rollback | A deliberately broken release is rolled back: the app restores its previous bundle, the OS falls back to the previous deployment |
| Version compatibility | An app newer or older than the supported server API range refuses to connect and explains why |
| Single update path on TRINETRA OS | The app's self-updater is disabled in the OS build |

> The OS rows assume ADR-0003 option A (bootc). Revisit them if #35 accepts option B.

## Consequences

- Updater signing keys become critical secrets. ADR-0008 covers key custody and rotation.
- Server rollback is only safe once real migrations exist. Until #47 lands, server updates are forward-only and
  backups are mandatory (#64).

## Rejected alternatives

- **The app self-updating on TRINETRA OS:** it creates drift between the image and the installed app, and two update
  paths to secure.
- **In-place OS package upgrades:** see ADR-0003, option C.
- **Unsigned or HTTPS-only updates:** transport security alone doesn't protect against a compromised update host.

## Open questions

- Who hosts the update feed and registry? Self-hosted or a managed service (#40, #43)?
- Staged rollouts and the `beta` cohort policy.
