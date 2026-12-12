# Desktop runtime spike and secure bridge — design (#32)

- **Issue:** #32 (epic #11). Decides [ADR-0002](../../architecture/adr/0002-desktop-runtime.md). Depends on #26 (done).
- **Date:** 2026-12-12
- **Approach chosen by the product owner:** B — Tauri in full, Electron as a measured baseline.

## Intent

#32 must give the team a desktop-runtime decision they can start building on now (#29, #33, #34), backed by
measurements, plus a defined security contract for the bridge between web content and the native side. Criteria that
cannot be measured on the available machine stay visible as open gates in ADR-0002, and #32 stays open until they are
closed. The product owner chose this over "fully evidenced before any decision" and over "documents only".

## Goals

1. A Tauri 2 prototype of the ADR-0002 thin slice: login, overview with the Leaflet map, a 1,000-row evidence table,
   deep link and reload of `/incidents/<id>`, a native file-open dialog, the token in the OS keychain, and a signed
   self-update.
2. A minimal, hardened Electron shell around the **same** exported frontend, measured on the comparable numbers only:
   cold start, idle memory, bundle size, map and table frame times.
3. Repeatable measurement scripts, so the same numbers can later be produced on Linux and on Intel Macs by a person or by
   CI (#63) without changing them.
4. Automated security tests for the bridge (see "Bridge contract").
5. A written bridge contract and threat model, a spike report, and ADR-0002 updated with the results.

## Non-goals

- The production desktop app or the frontend restructuring (#29), the shared token module (#33), release signing,
  notarization and installers (#34), server-served map tiles (#53), CI (#63).
- A full Electron slice. It is built only if Tauri fails a security or accessibility criterion (ADR-0002 rule).
- Measuring Linux or Intel macOS. No such machine is available; see "Gates".

## Anti-goals

- Spike code reaching `dev` or `main`, or the spike's dependencies (Tauri, Electron, Rust crates) entering the product
  dependency files.
- Any change that weakens the existing web build or the backend's authorization.
- A bridge that gives web content a shell, general filesystem access, or IPC from any remote origin, even "just for the
  spike". The security tests must run against the configuration the product would ship.

## Constraints

- Spike protocol (ADR README): code on the throwaway branch `spike/32-desktop-runtime`, never merged; the report at
  `docs/architecture/spikes/32-desktop-runtime.md` records machines, versions, exact commands, raw measurements, the
  spike commit SHA and a pass/fail row for every ADR-0002 criterion.
- ADR-0002 thresholds (also NFR-PERF-01/02/04): cold start ≤ 3 s, idle memory ≤ 400 MB, frames ≤ 50 ms.
- Threat boundaries TB-1 (web UI ↔ native core), TB-2 (desktop ↔ server), TB-9 (tile hosts) in
  `docs/architecture/desktop-os/threat-boundaries.md`.
- Available machine: Apple Silicon Mac (arm64), macOS 27.2.1, 8 GB RAM, 8 cores, Rust 1.97.1, Node 22.23.5, Apple
  Command Line Tools only (no full Xcode, no Apple Developer certificate). No Linux, no Docker.
- The frontend is Next.js 16 pages router. No page uses `getServerSideProps`/`getInitialProps`. Static export is blocked
  only by `pages/api/backend/[...path].ts`, `pages/api/map-tile/[...tile].ts` (and `pages/api/hello.ts`) and the dynamic
  route `pages/incidents/[id].tsx`. All API calls go through `request()` in `frontend/lib/api.ts`, which calls
  `/api/backend/<path>`. The token (`trinetra_token`) is in `sessionStorage`, read and written in 7 files.

## Approaches considered

| | Approach | Trade-off | Outcome |
|---|---|---|---|
| A | Both runtimes in full on this Mac | Most complete comparison; twice the work, and half is wasted if Tauri passes, since the ADR rule then picks Tauri anyway | Not chosen |
| **B** | **Tauri in full; Electron as a measured baseline** | Answers the ADR rule with the least work; Electron's full slice is deferred until it is actually needed | **Chosen** |
| C | Documents only | Cheapest; fails #32's acceptance ("ADR backed by measured prototype") | Rejected |

## Design

### Layout of the spike branch

```
spike/32-desktop-runtime
├── frontend/                     # unchanged web build; desktop export enabled by an env flag (below)
├── spikes/desktop-runtime/
│   ├── tauri/                    # Tauri 2 app (src-tauri/), loads frontend's static export
│   ├── electron/                 # minimal hardened shell, loads the same export
│   ├── probe/                    # security probe page and expected results
│   ├── seed/                     # seeds a local backend with a user and 1,000 evidence rows
│   └── measure/                  # measurement scripts and raw results (JSON)
└── backend/                      # spike-only: CORS for the desktop origins (env-gated)
```

### Frontend as a static export (spike branch only)

- `DESKTOP_EXPORT=1 npm run build` produces `output: 'export'`. In that build the `pages/api/*` routes are excluded
  (for example via `pageExtensions` or by moving them out in the build script; builder's choice) and `request()` calls
  `<server origin>/api/v1/<path>` directly instead of `/api/backend/<path>`, with the webview's own `fetch` (my
  call: same network path as Electron, and no HTTP plugin command exposed to web content; the server allows the
  desktop origins through CORS).
- **Server origin (my call):** fixed at build time for the spike (`TRINETRA_SERVER_ORIGIN`). Plain `http://127.0.0.1`
  is accepted only in spike and dev builds; the product contract is HTTPS-only (TB-2). How a shipped app lets an
  administrator set the server origin, given that Tauri's CSP and capabilities are static, is an open item for #29/#33
  and is recorded in the bridge contract.
- **1,000-row table (my call):** a spike-only page renders the existing `RecentEvidenceTable` component with 1,000
  canonical records, fetched as 10 pages of 100 (the API's page cap) from a spike-only, env-gated, authorised
  endpoint, because the API has no paginated record list yet. It measures the real component at 25 times the
  overview's 40 rows.
- **Dynamic route:** export one placeholder page for `/incidents/[id]`. Both shells serve the app through their own
  protocol handler and rewrite any `/incidents/<id>` request to that placeholder; the page reads the real id from
  `window.location`. This is the "rewrite strategy" ADR-0002 asks for, and it must survive a reload.
- **Token:** in the desktop build, the spike swaps the token storage behind one small adapter (keychain commands) for
  the slice's pages. The full 7-call-site refactor is #33, not this spike.
- **Map tiles (spike-only exception):** the exported app loads tiles directly from the two existing tile hosts, allowed
  by CSP `img-src` for those hosts only. This conflicts with TB-9's production proposal (server-served tiles, #53) and is
  recorded as a spike-only exception. It exists so map rendering can be measured.

### Backend (spike branch only)

- CORS for the desktop origins (`tauri://localhost`, `http://tauri.localhost`, the Electron app scheme), enabled only by
  an environment variable. Production CORS policy is part of the bridge contract, implemented later in #29/#33.
- A seed script creates one analyst user and 1,000 evidence rows on a local SQLite backend.

### Tauri prototype

- Tauri 2, system WKWebView. Frontend served from the bundled assets through the app protocol, never from a remote URL.
- **IPC pattern: isolation.** The isolation app checks every IPC message (command name, argument shape) before it
  reaches Rust.
- **Capabilities:** one capability for the main window, local origin only, granting exactly the commands in the
  allowlist below. No `remote` URLs in any capability.
- **Plugins:** `dialog`, `updater` and `deep-link`, used **from Rust only**: no plugin permission is granted to web
  content, so the five commands below are the entire JS-reachable surface (my call). No `http` plugin. **Not
  included:** `shell`, `fs`, `process` and any plugin not listed.
- **Keychain:** Rust `keyring` crate (macOS Keychain; Secret Service on Linux), behind custom commands.
- **CSP:** strict; `default-src 'self'`; `connect-src` the server origin; `img-src 'self'` plus the two tile hosts
  (spike exception).
- **Updater:** a locally generated update signing key; a local HTTP server serves the update manifest and archive.

### Electron baseline

- `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`, no preload, `webSecurity: true`, strict CSP,
  navigation and `window.open` blocked, Electron fuses set (RunAsNode off, NodeOptions off, cookie encryption on,
  ASAR integrity on, only load app from ASAR).
- Loads the same export through `protocol.handle` with the same `/incidents/<id>` rewrite. No IPC, keychain, dialog or
  updater. It exists only for the comparable measurements.

### Bridge contract (both the spike's tested configuration and the documented product contract)

| Command | Arguments | Returns | Notes |
|---|---|---|---|
| `token_get` | none | token or null | Keychain item `trinetra` / `<server origin>` |
| `token_set` | token (string, ≤ 8 KB, JWT shape) | none | Never logged |
| `token_clear` | none | none | On logout |
| `open_evidence_file` | none (the user picks in the native dialog) | `{name, size, sha256, content_type}` | File read and hashed in Rust; the path is never returned to web content; cap 25 MB in the spike. No upload flow exists yet, so the spike shows the result on an "Open file" button (my call); returning bytes is decided with the upload work (#46) |
| `app_info` | none | version, OS, architecture | For diagnostics |

- **Origin policy:** IPC only from the app's own origin. Remote pages, including any page the server returns, iframes
  and `window.open` targets, get no IPC. Navigation away from the app origin is blocked; external links open in the
  system browser through a validated, `https:`-only path (reusing `safeExternalUrl` from #77).
- **Deep links:** scheme `trinetra://`. Accepted form only: `trinetra://incident/<uuid>`, optionally with
  `?location=<uuid>` (the map adds it, `OperationalMap.tsx`). Everything else is rejected and logged. An evidence form
  is added when an evidence page exists (my call). Validation happens in Rust before anything
  reaches web content.
- **Authentication of IPC:** the bridge trusts the origin (enforced by capabilities and the isolation pattern), not a
  shared secret in JavaScript; a secret visible to page script adds no protection against XSS in that page.
- **No shell execution, ever,** from web content.

### Security tests

- **Rust unit tests:** deep-link validator (accepted and rejected forms, including path traversal, other schemes,
  over-long input, Unicode look-alikes); argument validation for every command.
- **Probe:** a build flag loads `probe/` in the packaged app, tries each forbidden action and writes a JSON result the
  test script asserts on:
  - invoke a command not in the allowlist, and a plugin command not granted (shell, fs);
  - invoke an allowed command from an iframe and from a navigated remote origin;
  - navigate the main window to a remote URL; `window.open` a remote URL;
  - a deep link outside the accepted forms.

  Expected: every forbidden action is refused; every allowed command works from the app origin.

  **Probe build rule (my call):** the probe build differs from the shipped configuration only by adding the probe
  asset. CSP, capabilities and navigation rules are identical. Cases the shipped build stops earlier (navigation to a
  remote origin, a remote iframe) are asserted as blocked at that point, which is the stronger result. A static check
  also asserts that no capability lists a remote URL and no excluded plugin is present.
- **Secrets check:** after login and logout, the token is found in the Keychain and nowhere in the app's data
  directory, `localStorage`, `sessionStorage` or logs (string search).
- **Update tests:** a signed update applies; a tampered archive is rejected; an interrupted download leaves the current
  version working and a retry succeeds.

### Measurements (`measure/`)

Run each measurement 10 times per runtime and keep the raw JSON.

| Metric | How |
|---|---|
| Cold start to interactive overview | Launch the packaged app as a fresh process; the overview page marks "interactive" (map and data rendered) and reports the elapsed time from process start. Disk cache is warm; true cold-boot timing is not attempted and is stated as a limitation |
| Idle memory | 60 s after the overview is interactive, sum the RSS of the app process and all of its child webview processes |
| Bundle size | Size of the built `.app` (and `.dmg` for Tauri) |
| Frame times | A scripted map pan/zoom and a scripted scroll through the 1,000-row table; frame intervals from `requestAnimationFrame`. **Pass: p95 ≤ 50 ms** (decided by the product owner, 2026-12-12); the max is reported but does not decide |

Reference hardware for the report: the Apple Silicon Mac described above.

### Developer workflow and packaging

- Hot reload: Tauri dev mode pointed at `next dev`; confirm a frontend change shows without a native rebuild.
- Packaging: build the unsigned `.app` and `.dmg` with one scripted command, twice from a clean checkout (protocol rule
  until CI exists).

## Gates: what this spike can and cannot close

| ADR-0002 criterion | Here |
|---|---|
| Cold start, idle memory, frame times | Measured on macOS arm64; Linux x2 and macOS x86_64 pending |
| IPC security, secrets, static routing | Tested on macOS arm64; Linux pending (same code, WebKitGTK) |
| Update | Signed, tampered and interrupted tests on macOS arm64 |
| Developer workflow | Checked |
| Accessibility (VoiceOver, Orca, keyboard) | Keyboard-only path checked by the builder; screen-reader checks need a person: pending, with a written checklist |
| Packaging and signing | Unsigned build scripted; Developer ID signing and notarization need the owner's Apple certificate: pending |

ADR-0002 stays "Accepted (evidence pending)"; its status line, results table and open gates are updated. #32 stays open
with the pending gates listed on it.

## Failure handling (decided by the product owner, 2026-12-12)

- **Shared frontend defects do not count against a runtime.** An accessibility or rendering problem that comes from the
  frontend itself (for example, evidence rows as clickable `div`s) and would appear in any runtime is filed as its own
  issue and listed in the report. It does not fail ADR-0002 for Tauri.
- **A runtime-caused failure stops the spike.** If Tauri fails a security or accessibility criterion because of Tauri
  or its webview, the spike stops and reports back. The full Electron slice is **not** built inside #32 automatically;
  building it is a new decision.

## Deliverables

On `dev`, through one PR that says "Refs #32" (not "Closes"):

- `docs/architecture/spikes/32-desktop-runtime.md` — the report.
- `docs/architecture/desktop-os/desktop-bridge.md` — the bridge contract and the threat model (STRIDE over TB-1, TB-2
  and the deep-link and file-dialog entry points), linked from `threat-boundaries.md`.
- ADR-0002 updated; requirements catalogue rows FR-DSK-01/03/04/05 and NFR-PERF-01/02/04 note the evidence.
- This design doc and its plan.

On `spike/32-desktop-runtime`: all spike code, pushed, never merged; its SHA is in the report.

## Left to the builder

How the API routes are excluded from the export; the exact isolation-app checks; the probe's page structure; script
language for measurements (shell or Node); how "interactive" is marked, as long as it is after map tiles and table data
render.
