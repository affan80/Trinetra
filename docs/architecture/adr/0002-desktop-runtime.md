# ADR-0002: Native desktop runtime

- **Status:** Accepted (evidence pending). Accepted by the product owner on 2026-12-12 under [ADR-0011](0011-product-owner-acceptance.md);
  the decision criteria below are now mandatory verification gates.
- **Proposed default:** Tauri 2. **Fallback:** Electron.
- **Decided by:** the measured spike in #32
- **Date:** 2026-12-12
- **Issue:** #26 (epic #9). Related: #11, #32, #33, #34.

## Context

- The analyst UI today is a Next.js 16 / React 19 app using the pages router (`frontend/`).
- It depends on **two server-side Next.js API routes**:
  - `pages/api/backend/[...path].ts`, an allowlisted same-origin proxy to the FastAPI `/api/v1` API;
  - `pages/api/map-tile/[...tile].ts`, a tile proxy to two fixed upstream hosts.
- The bearer token is kept in browser `sessionStorage`. The key is defined in `frontend/lib/api.ts`, but the reads and
  writes are spread over 7 pages and components (`pages/{graph,collection,incidents/[id],watchlists/index,watchlists/new}.tsx`,
  `components/overview/OverviewWorkspace.tsx`, `components/map/OperationalMap.tsx`).
- Targets are macOS and Linux, on x86_64 and arm64 (ADR-0009).
- The desktop is primarily a **client** of a TRINETRA server (ADR-0005, ADR-0006).
- Epic #11 requires all of the following:
  - local IPC is authenticated and restricted;
  - web content cannot invoke arbitrary host commands;
  - secrets are kept in the OS credential store;
  - signed updates (ADR-0007).

## Options

| Option | Summary | Strengths | Weaknesses |
|---|---|---|---|
| **A. Tauri 2** | Rust core plus the system webview: WKWebView on macOS, WebKitGTK on Linux. | Small bundles and low memory use. Commands are exposed only through a capability/permission allowlist. Updater plugin with signature checks. Scoped HTTP plugin. The same WebKit engine family on both target OSs. | Needs a statically exported frontend, so the two Next.js API routes must move (see Consequences). Rust is a new skill for the team. WebKitGTK rendering and performance must be measured (Leaflet, large tables). |
| **B. Electron** | Bundled Chromium plus Node.js. | Can host the existing Next.js server unchanged, which is the lowest migration cost. A mature ecosystem (updater, crash reporting). Identical Chromium everywhere. | Bundles of 100 MB or more and higher memory use. A larger attack surface: Node.js integration must be locked down with `contextIsolation`, `sandbox` and Electron fuses. Frequent Chromium security releases have to be tracked. |
| C. Browser-only PWA / kiosk browser | Keep the web app and install it as a PWA, or run a kiosk browser on TRINETRA OS. | Almost no new code. | Fails epic #11: no OS keychain, no controlled IPC, limited native file handling, and no app-level signed updates. Useful only as a compatibility surface. |
| D. Native toolkit rewrite (Qt, GTK, SwiftUI, Flutter) | Rebuild the UI natively. | Best native integration. | Discards the working React UI, which the spec forbids as a wholesale rewrite. Two or more codebases for two OSs. |

Options C and D are rejected (see below). A and B go to the #32 spike.

## Decision criteria for the #32 spike

The spike builds the **same** thin slice in A and B:

- login;
- the overview page with the Leaflet map;
- a 1,000-row evidence table;
- a **deep link and reload of a dynamic route** (`/incidents/<id>`). This route has no `getStaticPaths` today, so a static
  export needs a fallback or rewrite strategy;
- a native file-open dialog;
- a credential stored in the OS keychain.

It runs on all four targets from ADR-0009: macOS arm64, macOS x86_64, Linux x86_64 and Linux arm64. Linux is measured on a
**stock** distribution (current Fedora Workstation and Ubuntu LTS), so #32 does not wait for #35. The TRINETRA OS candidate
image is added once #35 produces it. The thresholds below are proposed and should be confirmed in #27. The procedure follows
the [spike protocol](README.md#spike-protocol-32-35).

| Criterion | Pass threshold (proposed) |
|---|---|
| Cold start to interactive overview | ≤ 3 s on reference hardware |
| Idle memory (app + webview) | ≤ 400 MB |
| Map pan/zoom and table scroll | No visible jank (frames ≤ 50 ms, measured with the runtime's tooling) |
| Accessibility | Core flows usable with VoiceOver (macOS) and Orca (Linux); keyboard-only navigation works |
| IPC security | No command reachable from web content outside an explicit allowlist; remote origins get no IPC; no shell execution |
| Secrets | Token stored in Keychain (macOS) or Secret Service (Linux), never in plaintext files or `localStorage` |
| Packaging and signing | Signed and notarized macOS build; signed Linux package; built from CI with no manual steps |
| Update | A signed update applies; a tampered update is rejected; an interrupted update recovers |
| Developer workflow | Hot reload works; frontend changes need no native rebuild |
| Static routing | Deep links and reloads of dynamic routes (`/incidents/<id>`) work in the packaged app |

**Rule:** choose A if it passes every criterion. Choose B if A fails any security or accessibility criterion and B passes
it. Otherwise, the result comes back for a decision.

## Proposed default: Tauri 2

The reasons:

- **Security model.** Capability-based permissions and no Node.js runtime in the renderer directly satisfy "web content
  cannot invoke arbitrary host commands". With Electron the same result needs careful hardening.
- **Footprint.** It matters on TRINETRA OS, where the app is the main session.
- **Consistent engine.** Both macOS and Linux use the WebKit family. Windows, which would bring WebView2/Chromium, is out
  of scope for now.

## Consequences (if A is accepted)

- **Frontend becomes a static export.** Server-side routes go away:
  - **API proxy** → the desktop calls the TRINETRA server directly, through Tauri's scoped HTTP layer limited to the
    configured server origin. The backend gains explicit CORS/origin rules for the desktop. The path allowlist moves to
    server-side authorization, which already exists. This aligns with #41 (API contracts).
  - **Map tiles** → **served by the TRINETRA server** (proposed). Fetching directly from third-party hosts reveals each
    analyst's areas of interest to those hosts, and tile licence terms (Esri imagery, OSM France) at desktop scale are
    unconfirmed. Direct fetching through the scoped HTTP layer is a fallback only if licensing allows it.
- **The token moves out of `sessionStorage`** into the OS credential store, behind a single IPC command (#33). All 7
  call sites move to one token module.
- **The web build remains** as a compatibility and admin surface (epic #9 product direction), so `frontend/` must build
  both a web target and a desktop target. This is tracked in #29.
- **Rust is added to the toolchain**, which needs CI support (#63).

If B is accepted instead, the Next.js server can be kept inside Electron. The Electron hardening checklist then becomes
mandatory: `contextIsolation`, `sandbox`, no `nodeIntegration`, a strict CSP, fuses, and validated IPC channels.

## Rejected alternatives

- **C (PWA / kiosk browser):** fails the credential-storage, IPC and signed-update requirements of epic #11.
- **D (native rewrite):** contradicts the approved "no wholesale rewrite" approach and doubles the UI codebase.

## Open questions

- Does WebKitGTK on the chosen TRINETRA OS base meet the rendering and accessibility thresholds? This is the main risk for A.
- ~~Will there be in-house Rust maintenance capacity?~~ **Resolved 2026-12-12:** the product owner confirmed Rust is acceptable.
- Tile licensing at desktop scale (Esri, OSM France), or a self-hosted tile source (#53).
- Will Windows be added later? That would change the engine-consistency argument.
