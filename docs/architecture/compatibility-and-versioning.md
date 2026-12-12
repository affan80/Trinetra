# Compatibility and Versioning Policy

- **Issue:** epic #9 (scope: "compatibility policy for existing web, API, CLI/TUI and data"; "versioning, release channels,
  support lifecycle and compatibility matrix")
- **Status:** **Proposed.** Numbers marked *(proposed)* need product-owner confirmation. API mechanics are defined in [contracts/api-conventions.md](contracts/api-conventions.md) (#41);
  removals of legacy paths are executed in #42.
- **Related:**
  - [ADR-0007 update model](adr/0007-update-model.md): release channels and rollback
  - [Support matrix](desktop-os/support-matrix.md): supported OS versions and hardware
  - [Product requirements](../product/2026-12-12-requirements-catalogue.md): NFR-SUP and NFR-REL
  - [Repository baseline](inventory/2026-12-12-repository-baseline.md): what exists today

## 1. Versioning

| Artifact | Scheme | Example | Notes |
|---|---|---|---|
| **Product release** (server, desktop app, web UI) | Semantic Versioning `MAJOR.MINOR.PATCH`. All three are released together under one version. | `1.4.2` | **MAJOR:** removes a deprecated API version, or a data migration that can't be reversed. **MINOR:** features, additive API changes, reversible migrations. **PATCH:** fixes only, with no schema change. |
| **Pre-releases** on the `beta` channel | SemVer pre-release tag | `1.5.0-beta.2` | Never installed by the `stable` updater (ADR-0007). |
| **TRINETRA OS image** | `<product version>+os.<build>` | `1.4.2+os.3` | The image carries exactly one product version. `os.<build>` increments for base-OS-only rebuilds, such as security updates to the upstream distribution. |
| **HTTP API** | Major version in the path (`/api/v1`, `/api/v2`). The minor contract is published as the OpenAPI document of each product release. | `/api/v1` | The active backend already serves `/api/v1`; the legacy V1 stack serves `/v1` (see §3). |
| **Database schema** | Alembic revision chain | — | Replaces the current `create_all` stub (R-22, #47). |
| **Evidence export packages** | Explicit `format_version` in the package manifest | `format_version: 1` | Defined by #62. |

Git tags use the form `vMAJOR.MINOR.PATCH` on `main`. A release is the merge of a `dev` → `main` release PR
(`CONTRIBUTING.md`).

## 2. Compatibility matrix (proposed)

| Client | Supported servers | Behaviour outside the range |
|---|---|---|
| Desktop app `X.Y` | Servers `X.Y` and `X.(Y-1)` *(proposed: same major, current or previous minor)* | Refuses to connect and names the versions (ADR-0007, decision criterion "Version compatibility") |
| Web UI | Exactly the server it is served from | Not applicable: the server and the web UI are the same release |
| TRINETRA OS image | Bundles one desktop-app version; compatibility as for the desktop app | — |
| API integrations (scripts, third parties) | Any server that still serves the API major version they use | `410 Gone` after removal, with a link to the migration notes |

The app and server negotiate the version at connect time (#41), so a mismatch is never discovered mid-workflow.

## 3. Policy by surface

| Surface | Today (#25 evidence) | Policy |
|---|---|---|
| **HTTP API `/api/v1`** (`backend/app/main.py`) | Active; no published contract | **Canonical.** Within a major version, changes are additive only: new endpoints, new optional fields, new enum values that clients must tolerate. A breaking change needs a new major path, and the old one stays during the deprecation window (§4). |
| **Web UI** (`frontend/`) | Active; the main UI today | **Kept** as the compatibility, admin and remote-access surface (epic #9). It must keep building and passing its tests. New analyst-first features land in the desktop app first. Admin features stay available on the web. |
| **Desktop app** | Not started | The primary analyst surface. It uses only the public `/api/v1` contract, with no private endpoints. |
| **Legacy V1 API `/v1`** (`services/api/app.py`, `docker-compose.v1.yml`) | Legacy, unauthenticated (R-24) | **Deprecated now.** No new usage. It must not be exposed beyond localhost. It is removed in #42 once it has no remaining users. The investigation workflow is replaced by #51, not ported. |
| **Older API** `services/api_service/app.py` | Dead, with a hard-coded key | **Remove** (#42). No deprecation window, because nothing uses it. |
| **TUI** (`tui/`) | Talks to `/v1` only and fails against the active backend (R-35) | **Deprecated.** #42 decides whether it is ported to `/api/v1` or removed. Until then it isn't supported and isn't released. |
| **CLI scripts** (`scripts/import_source_registry.py`, `discover_rss.py`, `audit_source_registry.py`) | Active; used by the Compose `collector` profile | **Supported admin tools.** The command names and flags follow the same deprecation rule as the API (§4). They move under one entry point only if #42 decides to. |
| **Data and evidence** | Raw evidence stored with a SHA-256 hash; no real migrations yet | **Original evidence is never rewritten by an upgrade.** Every supported version reads evidence written by any earlier supported version. Schema migrations are reversible, or else ship in a MAJOR release with a mandatory backup step (NFR-REL-03). Export packages keep reading every earlier `format_version`. |

## 4. Deprecation process

1. **Announce.** Note the deprecation in the release notes, with the replacement and a removal date.
2. **Signal at runtime.** API responses carry the `Deprecation` and `Sunset` HTTP headers (RFC 9745 and RFC 8594).
   CLI tools print a warning to stderr.
3. **Measure.** Usage of the deprecated surface is logged, so we can tell when no users remain.
4. **Wait.** The deprecation window is **at least 2 minor releases and 6 months, whichever is longer** *(proposed)*.
   Security is the only exception: an insecure surface may be disabled immediately, with an advisory.
5. **Remove** it in the next MAJOR release, or earlier for surfaces with no users at all (such as `services/api_service`).

## 5. Support lifecycle

These are the targets from NFR-SUP, collected here. All are *(proposed)*.

| Item | Target |
|---|---|
| Release channels | `stable`, `beta` (ADR-0007) |
| Support window | Each stable minor release is supported until the next one, plus 3 months |
| Security fixes | Critical within 7 days of confirmation; high within 30 days, backported to every supported minor release |
| Supported platforms | Per the [support matrix](desktop-os/support-matrix.md). Dropping a platform counts as a deprecation (§4). |
| Every release ships | Release notes, SBOM, checksums, signatures, and upgrade and rollback instructions (NFR-SUP-04, ADR-0008) |
