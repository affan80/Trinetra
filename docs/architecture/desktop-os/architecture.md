# TRINETRA Desktop and OS: Target Architecture (draft)

- **Status:** **Approved** by the product owner on 2026-12-12 (epic #9). It is built on ADRs accepted ahead of evidence ([decision log](../adr/README.md), ADR-0011). If the #32 or #35 spike fails a criterion, a superseding ADR updates this diagram.
- **Issue:** #26 (epic #9)

Parts that exist today are described from the verified baseline in
[`../inventory/2026-12-12-repository-baseline.md`](../inventory/2026-12-12-repository-baseline.md).

## 1. System context

```mermaid
flowchart TB
  analyst([Analyst / Investigator])
  admin([Administrator / Operator])

  subgraph Clients
    DA[TRINETRA Desktop app<br/>macOS · Linux · TRINETRA OS<br/>ADR-0002]
    WEB[Web UI<br/>compatibility and admin surface<br/>existing frontend/]
  end

  subgraph Server[TRINETRA Server · authoritative · ADR-0006]
    API[FastAPI /api/v1<br/>auth · watchlists · collection · evidence · dedup]
    WK[Celery worker + scheduler]
    PG[(PostgreSQL<br/>source of truth)]
    OBJ[(Evidence object store<br/>SHA-256, provenance)]
    RD[(Redis<br/>broker and cache)]
  end

  SRC[(Authorised public sources<br/>RSS · web · APIs)]
  UPD[(Signed update feed and image registry<br/>ADR-0007 / ADR-0008)]
  TILES[(Map tile provider)]

  analyst --> DA
  analyst --> WEB
  admin --> WEB
  DA -- HTTPS + bearer token --> API
  WEB -- HTTPS --> API
  API --> PG
  API --> OBJ
  API --> RD
  WK --> RD
  WK --> PG
  WK -- SSRF-guarded fetch --> SRC
  DA -- self-update, verify signature<br/>macOS and other Linux only --> UPD
  API -- serves tiles (proposed) --> TILES
  DA -- tiles --> API
```

## 2. Deployment topologies

Topology names match the deployment profiles planned in #43.

| Topology | Who runs what | Authority | Platforms |
|---|---|---|---|
| **Connected** (default) | The desktop app on each workstation. The server stack (Compose today; #43 profiles later) on a server. | Server PostgreSQL | Desktop: macOS and Linux, x86_64 and arm64. Server: Linux, x86_64 and arm64. |
| **Standalone** (optional) | The app plus the same server images as Podman/Quadlet systemd units on the same Linux or TRINETRA OS machine (ADR-0005). | Local PostgreSQL, independent; no sync | Linux and TRINETRA OS only |
| **Web compatibility** | A browser against the server's web UI | Server PostgreSQL | Any modern browser |

### TRINETRA OS workstation (connected or standalone)

```mermaid
flowchart TB
  subgraph HW[Hardware · UEFI Secure Boot · TPM2 optional]
    subgraph Boot[Upstream signed shim → kernel · ADR-0008]
      subgraph OS[Atomic OS image · bootc · ADR-0003 · /usr read-only]
        GN[GNOME on Wayland<br/>TRINETRA session · ADR-0004]
        APP[TRINETRA Desktop app<br/>baked into image]
        KC[(Secret Service keyring)]
        subgraph SVC[Optional standalone services · systemd + Podman Quadlet · ADR-0005]
          S_API[backend :127.0.0.1]
          S_WK[celery · scheduler]
          S_PG[(postgres)]
          S_RD[(redis)]
        end
        VAR[(/var/lib/trinetra<br/>postgres · evidence objects /raw · redis<br/>LUKS2-encrypted, mandatory)]
        OSUPD[bootc upgrade<br/>signed image incl. app · ADR-0007]
      end
    end
  end
  GN --> APP
  APP --> KC
  APP -- localhost or remote server --> S_API
  S_API --> S_PG
  S_API --> S_RD
  S_WK --> S_RD
  S_PG --> VAR
  S_API -- evidence objects --> VAR
  OSUPD -. updates OS and app together .-> APP
```

On TRINETRA OS the app **never self-updates**: it is replaced with the OS image. This and the bootc layout assume
ADR-0003 option A.

## 3. Desktop app internals (if ADR-0002 option A is accepted)

```mermaid
flowchart LR
  subgraph WebView[WebView · untrusted UI content]
    UI[React UI<br/>static export of frontend/]
  end
  subgraph Core[Native core · trusted]
    IPC[Capability allowlist<br/>explicit commands only]
    HTTP[Scoped HTTP<br/>configured server origin only]
    SEC[Credential store bridge]
    FS[User-consented file dialogs]
    UPD[Updater · signature check<br/>disabled on TRINETRA OS]
  end
  UI -- invoke allowed command --> IPC
  IPC --> HTTP
  IPC --> SEC
  IPC --> FS
  HTTP -- HTTPS, API and map tiles --> SERVER[(TRINETRA Server)]
  UPD -- HTTPS --> FEED[(Update feed)]
```

This replaces today's server-side Next.js routes: `pages/api/backend/[...path].ts` becomes the scoped HTTP layer plus server
CORS, and `pages/api/map-tile/[...tile].ts` becomes tiles served by the TRINETRA server (proposed, ADR-0002).
The static export must also handle deep links to dynamic routes such as `/incidents/<id>` (#32 criterion).

## 4. What changes vs. today

| Area | Today (verified, #25) | Target |
|---|---|---|
| UI delivery | Next.js server with API-route proxies | Desktop app with a static UI; the web build is kept for compatibility |
| Token storage | `sessionStorage`, in 7 pages and components | OS credential store, one token module |
| Disk encryption | Not required | Mandatory on every desktop holding TRINETRA data |
| Services | Docker Compose | Compose or #43 profiles on servers; Podman/Quadlet for standalone |
| Migrations | `create_all` stub | Reversible Alembic (#47), required before any update can be rolled back |
| Updates and signing | None | Signed app, image and OS updates (ADR-0007, ADR-0008) |
| CI | None | Required for signing, SBOMs, multi-arch builds (#63) |
