# ADR-0005: Local service model

- **Status:** Accepted (evidence pending). Accepted by the product owner on 2026-12-12 under [ADR-0011](0011-product-owner-acceptance.md);
  the decision criteria below are now mandatory verification gates.
- **Proposed default:**
  - The desktop app is a **client** of a TRINETRA server.
  - An optional **standalone mode**, on Linux and TRINETRA OS only, runs the **existing** backend/worker/database images
    as **Podman containers managed by systemd** (Quadlet units).
  - macOS is client-only in v1.
- **Decided by:** #39 (OS services), with the #43 deployment profiles
- **Date:** 2026-12-12
- **Issue:** #26 (epic #9). Related: #39, #43, #64, #72.

## Context

- The backend is FastAPI plus PostgreSQL, Redis, a Celery worker and an APScheduler process, shipped as Docker images
  through `docker-compose.yml`.
- SQLite is the **silent default** when `DATABASE_URL` is unset (`backend/app/core/config.py:5`). Standalone units must
  always set `DATABASE_URL`, and #43 should make the backend refuse to start without it outside development.
- The spec makes PostgreSQL the authoritative store.
- Product-owner input: **server first, local optional**.
- Epic #12 requires services managed by systemd (or a justified alternative), least-privilege accounts, health checks
  and logs.

## Options

| Option | Strengths | Weaknesses |
|---|---|---|
| **A. Client-only desktop + standalone via Podman/Quadlet on Linux** | Reuses the exact images already built and tested for Compose, so there is one artifact for server and standalone. systemd gives supervision, ordering, journald logs and resource limits. Rootless Podman supports least privilege. Podman ships on both ADR-0003 candidate bases. | Container runtime overhead on a workstation. Images must be pre-pulled or embedded for first run. |
| B. Native packages (Python venv + distro PostgreSQL/Redis) as systemd units | No container layer. | A second packaging path that diverges from the server images. Python dependency drift. More testing. |
| C. Bundle the backend inside the desktop app as a sidecar (embedded Python + SQLite) | A single download, and it works on macOS. | SQLite contradicts the PostgreSQL source of truth. Celery/Redis don't fit. App bundles get large. The app becomes a server. |
| D. Docker Engine + Compose on the workstation | Same as the server setup. | A root daemon on the analyst OS. Compose is not a supervisor integrated with system boot and health. |

## Proposed default: A

- **Connected:** the desktop holds a configured server URL. Nothing runs locally except the app.
- **Standalone (Linux, TRINETRA OS):** Quadlet units for `postgres`, `redis`, `backend`, `celery` and `scheduler`.
  - They use the same image tags as the Compose profile (#43) and run as dedicated unprivileged accounts.
    Rootless Quadlet units under a service account need per-user systemd and lingering (`loginctl enable-linger`).
    The #39 prototype must prove this works with boot ordering and health checks, or justify root-managed units that
    drop privileges.
  - The API listens on `127.0.0.1` only.
  - State lives under `/var/lib/trinetra` (ADR-0003: `/usr` is read-only). That includes the PostgreSQL data, the
    **evidence object store** (`RAW_OBJECT_ROOT=/var/lib/trinetra/raw`, matching the Compose `raw_data` volume) and Redis
    persistence. Everything there is on the mandatory encrypted disk (ADR-0008).
  - The source-audit `collector` stays an on-demand unit (a oneshot), not a permanent service, matching its Compose
    profile.
  - Health checks are wired to systemd (#64).
- **macOS v1:** client-only. A macOS standalone mode would require option C or a VM, and is deferred until #27 shows a need.

## Decision criteria (#39)

| Criterion | Pass condition |
|---|---|
| Same artifacts | Standalone runs the exact image digests used by the server Compose profile |
| Supervision | systemd starts the services in dependency order, restarts them on failure, and reports readiness from health checks |
| Least privilege | No service runs as root at runtime; nothing listens beyond `127.0.0.1`; the systemd sandboxing options are documented |
| Data location | All state is under `/var/lib/trinetra` and survives an OS update and rollback (ADR-0007) |
| Secrets | No default secrets; per-install secrets are generated at first run and stored outside the images |

> This ADR assumes ADR-0003 option A. If #35 accepts option B, revisit the image delivery and `/var` layout here.

## Consequences

- The server images become the unit of deployment everywhere. They must be multi-arch (x86_64 and arm64, ADR-0009).
- Real health endpoints are needed for systemd readiness. The backend has `/health`; workers need equivalents (#64).
- Several baseline risks must be fixed before standalone mode is shipped:
  - insecure default secrets (#25 R-05);
  - demo seeding on startup (R-10);
  - no real migrations (R-22).

## Rejected alternatives

- **B:** two packaging paths for the same services.
- **C:** breaks the PostgreSQL authority principle and turns every client into a server.
- **D:** a root daemon and weak boot integration on the analyst OS.

## Open questions

- Should first-run standalone images be embedded in the OS image or pulled at setup? Air-gapped is not required, but
  embedding speeds up first run.
- How much CPU and memory standalone mode may use on reference hardware (#27).
