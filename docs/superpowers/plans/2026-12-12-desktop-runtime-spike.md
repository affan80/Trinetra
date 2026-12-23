# Desktop runtime spike and secure bridge — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure Tauri 2 (full thin slice) against a hardened Electron baseline on macOS arm64, test the desktop
bridge's security contract, and record the result in a spike report, a bridge contract and ADR-0002.

**Architecture:** One throwaway branch, `spike/32-desktop-runtime`, holds all code: a desktop static-export mode of
the existing Next.js frontend, env-gated spike additions to the FastAPI backend, a Tauri 2 app, an Electron shell, and
probe and measurement scripts. Both shells serve the same export through their own protocol handler. Pages report
measurements and probe results to a spike-only backend endpoint, so no extra IPC exists for measuring. Only documents
reach `dev`, through the `docs/32-desktop-runtime-spike` branch.

**Tech Stack:** Tauri 2 (`@tauri-apps/cli` 2.13.x, `tauri` crate 2.x — not the 3.0 alpha), Rust 1.97, `keyring`
crate, Electron 45.x, Next.js 16 static export, FastAPI, Node 22 (`node --test`, `.mjs` scripts).

**Spec:** `docs/superpowers/specs/2026-12-12-desktop-runtime-spike-design.md`

## Global Constraints

- Spike code only on `spike/32-desktop-runtime` (branched from `dev`), pushed, **never merged**. Its final SHA goes in the report.
- Spike dependencies (Tauri, Electron, crates, `electron` npm packages) live only under `spikes/desktop-runtime/`; `frontend/package.json` and backend requirement files gain nothing.
- The web build is unchanged when `DESKTOP_EXPORT` is unset: `npm run lint`, `npm run build`, `npm test` and the backend suite still pass on the spike branch.
- Backend spike additions are active only when `TRINETRA_SPIKE=true`; otherwise they do not exist (404) and CORS is unchanged.
- Thresholds: cold start ≤ 3 s; idle memory ≤ 400 MB; frame times **p95 ≤ 50 ms** (max reported, not deciding).
- JS-reachable surface is exactly five commands: `token_get`, `token_set`, `token_clear`, `open_evidence_file`, `app_info`. No `shell`, `fs`, `process` or `http` plugin; `dialog`, `updater`, `deep-link` used from Rust only.
- IPC only from the app origin; no capability lists a remote URL; IPC pattern `isolation`.
- Deep links: only `trinetra://incident/<uuid>` with optional `?location=<uuid>`.
- `open_evidence_file`: file read and hashed in Rust, cap 25 MiB (26,214,400 bytes), path never returned.
- Token: keychain service `trinetra`, account = server origin; ≤ 8,192 bytes, JWT shape (three base64url segments).
- Server origin fixed at build time (`TRINETRA_SERVER_ORIGIN`, default `http://127.0.0.1:8000`); plain HTTP allowed only for loopback in spike builds.
- Map tiles: direct from `https://a.tile.openstreetmap.fr` and `https://server.arcgisonline.com` in the desktop export only (spike exception to TB-9).
- The probe build differs from the shipped config only by including the probe asset.
- Failure rule: a runtime-caused security or accessibility failure stops the spike and reports back; frontend defects shared by any runtime are filed as separate issues.

## Review Focus

1. **Deep-link input from other apps** (malformed UUIDs, `..`, extra path segments, other schemes, percent-encoding, uppercase scheme, 10 KB strings): must be rejected without reaching the webview. Pinned in Task 3's validator tests.
2. **Reload or deep link to `/incidents/<id>?location=<id>`** in the packaged app: must open the incident, not a blank page or 404. Pinned in Task 1 (rewrite function test) and Task 3 (protocol handler test).
3. **Token never on disk outside the keychain** after login, reload and logout, including WebKit storage and caches. Pinned in Task 6's secrets check.
4. **File dialog cancelled, a directory, a symlink, an unreadable file, or a file over 25 MiB**: a typed error, no crash, no path leaked. Pinned in Task 3's `summarize_file` tests.
5. **Server down or returning errors while the desktop app starts**: the app shows the existing error state and stays usable; the measurement script reports a failed run instead of hanging. Pinned in Task 8's runner timeout.

---

### Task 1: Desktop static export of the frontend

**Files:**
- Create: `frontend/lib/desktop.ts`, `frontend/lib/desktop.test.mjs`
- Modify: `frontend/next.config.ts`, `frontend/lib/api.ts` (only the URL built in `request()`), `frontend/components/map/LeafletMap.tsx:8-10`, `frontend/pages/incidents/[id].tsx` (id source)
- Create: `spikes/desktop-runtime/scripts/export-frontend.mjs`

**Interfaces:**
- Produces:
  - `isDesktop: boolean` (from `process.env.NEXT_PUBLIC_DESKTOP === "1"`).
  - `apiUrl(path: string): string`: web `/api/backend/<path>`; desktop `<NEXT_PUBLIC_SERVER_ORIGIN>/api/v1/<path>`.
  - `tileUrl(layer: "dark" | "street" | "satellite"): string`: web keeps the proxy URLs; desktop gives direct URLs for the two hosts.
  - `rewriteAppPath(pathname: string): string`: maps `/incidents/<anything>` and `/incidents/<anything>/` to `/incidents/_/index.html`, `/` to `/index.html`, and `/x` to `/x/index.html` when there is no extension. Otherwise it returns the input unchanged. Both shells implement the same mapping (Tasks 3 and 5) and test it against the same cases.
  - `incidentIdFromLocation(pathname: string): string | null`.
  - Export output: `spikes/desktop-runtime/dist/` containing `index.html`, `incidents/_/index.html` and no `api/` directory.

- [ ] **Step 1: Write failing tests** in `frontend/lib/desktop.test.mjs`:
  - `apiUrl("overview")` → `/api/backend/overview` when not desktop. In desktop mode with origin `http://127.0.0.1:8000` → `http://127.0.0.1:8000/api/v1/overview`.
  - `tileUrl("satellite")` in desktop mode starts with `https://server.arcgisonline.com/`.
  - `rewriteAppPath`:
    - `"/incidents/3f1c…-uuid"` → `"/incidents/_/index.html"`;
    - `"/incidents/abc/"` → same;
    - `"/"` → `"/index.html"`;
    - `"/collection"` → `"/collection/index.html"`;
    - `"/_next/static/x.js"` → unchanged;
    - `"/incidents/../etc"` → `"/incidents/_/index.html"` (never a path outside the export).
  - `incidentIdFromLocation("/incidents/abc")` → `"abc"`; `"/collection"` → `null`.
- [ ] **Step 2: Run** `cd frontend && npm test`. Expected: the new tests FAIL (module missing); the existing 4 pass.
- [ ] **Step 3: Implement** `frontend/lib/desktop.ts`, then wire it in:
  - `request()` uses `apiUrl`; `LeafletMap` uses `tileUrl`; the incident page uses `incidentIdFromLocation(window.location.pathname)` when the router query id is `_`.
  - `next.config.ts`: when `DESKTOP_EXPORT=1`, set `output: "export"`, `trailingSlash: true`, `images.unoptimized`, and pass `NEXT_PUBLIC_DESKTOP=1` and `NEXT_PUBLIC_SERVER_ORIGIN`.
  - `incidents/[id].tsx` gets `getStaticPaths` → `{paths: [{params: {id: "_"}}], fallback: false}` and an empty `getStaticProps`, both only under the desktop flag.
  - `export-frontend.mjs` copies `frontend` to a temp dir, deletes `pages/api`, builds with `DESKTOP_EXPORT=1`, and copies `out/` to `spikes/desktop-runtime/dist/`.
- [ ] **Step 4: Verify.**
  - `npm test`: all pass.
  - `npm run lint && npm run build` (web): pass.
  - `node spikes/desktop-runtime/scripts/export-frontend.mjs && test -f spikes/desktop-runtime/dist/incidents/_/index.html && test ! -e spikes/desktop-runtime/dist/api && echo ok`. Expected: `ok`.
- [ ] **Step 5: Commit** `spike(desktop): static export mode for the frontend (#32)`.

### Task 2: Spike-only backend additions and seed data

**Files:**
- Create: `backend/app/spike.py`, `backend/tests/test_spike_endpoints.py`, `spikes/desktop-runtime/seed/seed.py`
- Modify: `backend/app/main.py` (one call: `install_spike(app)` when `TRINETRA_SPIKE=true`)

**Interfaces:**
- Produces:
  - `install_spike(app)`. It adds CORS for exactly `tauri://localhost`, `http://tauri.localhost` and `app://trinetra` (methods GET/POST, header `Authorization, Content-Type`, no credentials) and the two routes below.
  - `GET /api/v1/spike/evidence-records?limit=&offset=` (auth required; limit 1–100). It returns the overview's `EvidenceRecord` shape plus `X-Total-Count`.
  - `POST /api/v1/spike/report` with body `{kind: "perf" | "probe" | "secrets", run_id: str, payload: object}`. No auth (pages must report before login). The body is ≤ 64 KB and is appended as one JSON line to `$SPIKE_REPORT_PATH`.
  - `seed.py --db <url>`: creates user `spike-analyst@example.com` / `spike-password-123` (ANALYST), one watchlist with one location, and 1,000 canonical records with sources and quality rows. It prints the watchlist id.

- [ ] **Step 1: Write failing tests** in `test_spike_endpoints.py`:
  - flag off: both routes are 404; a preflight from `tauri://localhost` gets no `access-control-allow-origin`;
  - flag on: a preflight from `tauri://localhost` is allowed; from `https://evil.example` it is not;
  - evidence-records without a token → 401; `limit=101` → 422; with 1,000 seeded records, `limit=100&offset=900` returns 100 rows and `X-Total-Count: 1000`, and records of another user's watchlist are absent;
  - report: a 65 KB body → 413; a valid body appends one parseable JSON line containing `kind`, `run_id` and a server timestamp `received_at_ms`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest backend/tests/test_spike_endpoints.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `backend/app/spike.py` and the seed script. Visibility reuses `find_watchlist` (same rule as records). The flag is read at app creation.
- [ ] **Step 4: Verify.**
  - New tests pass.
  - Full suite: `.venv/bin/python -m pytest -q` passes (147 + new).
  - `python -m scripts.export_openapi --check` is unchanged with the flag off (the spike routes are not in the snapshot).
- [ ] **Step 5: Commit** `spike(backend): env-gated CORS, evidence page and report sink (#32)`.

### Task 3: Tauri app core and bridge

**Files:**
- Create: `spikes/desktop-runtime/tauri/` (`package.json` with `@tauri-apps/cli` and `@tauri-apps/api` 2.13.x), `src-tauri/Cargo.toml`, `src-tauri/build.rs`, `src-tauri/tauri.conf.json`, `src-tauri/capabilities/main.json`, `src-tauri/src/{main.rs,lib.rs,bridge.rs,deep_link.rs,files.rs,token.rs,protocol.rs}`, `isolation/index.html`, `isolation/index.js`

**Interfaces:**
- Consumes: the `dist/` export and the `rewriteAppPath` cases (Task 1).
- Produces:
  - `deep_link::parse(url: &str) -> Result<AppRoute, DeepLinkError>`, where `AppRoute { incident: Uuid, location: Option<Uuid> }` and `AppRoute::path(&self) -> String` gives `/incidents/<uuid>/` or `/incidents/<uuid>/?location=<uuid>`.
  - `files::summarize_file(path: &Path, cap: u64) -> Result<FileSummary, FileError>`, where:
    - `FileSummary { name, size, sha256, content_type }`;
    - `FileError` is one of `TooLarge | NotAFile | Unreadable`;
    - `content_type` is guessed from the extension, else `application/octet-stream`.
  - `token::validate(token: &str) -> Result<(), TokenError>`.
  - `protocol::resolve(path: &str) -> String`: the same mapping as `rewriteAppPath`.
  - Commands:
    - `token_get() -> Option<String>`, `token_set(token: String)`, `token_clear()`;
    - `open_evidence_file() -> Option<FileSummary>` (`None` when cancelled);
    - `app_info() -> {version, os, arch}`.
  - Decoy command `spike_forbidden()`: registered, never granted. The probe uses it.

- [ ] **Step 1: Write failing Rust unit tests** (`cargo test` in `src-tauri`):
  - `deep_link` accepts:
    - `trinetra://incident/<uuid>`;
    - the same with `?location=<uuid>`;
    - an uppercase hex UUID.
  - `deep_link` rejects:
    - a non-UUID id, `..`, an extra segment, a trailing extra query key, `location` that is not a UUID;
    - schemes `http:`, `file:`, `javascript:`, `TRINETRA:`;
    - a percent-encoded `/`, a 10,000-char input, the empty string, `trinetra://evidence/EV-ABC`.
  - `summarize_file`: a known 3-byte file gives the right SHA-256 and size. A directory → `NotAFile`. A file of cap+1 bytes → `TooLarge`. Mode 000 → `Unreadable`. A symlink to a file is summarized as the target, and the returned struct has no path field.
  - `token::validate`: accepts `aaa.bbb.ccc` (base64url). Rejects two segments, illegal characters, empty, and 8,193 bytes.
  - `protocol::resolve`: the same cases as Task 1.
- [ ] **Step 2: Run** `cargo test`. Expected: FAIL (functions missing).
- [ ] **Step 3: Implement.**
  - `build.rs`: `tauri_build::try_build(Attributes::new().app_manifest(AppManifest::new().commands(&[the five + "spike_forbidden"])))`, so app commands need permissions.
  - `capabilities/main.json`: window `main`, local only, grants the five `allow-*` permissions and nothing else.
  - `tauri.conf.json`:
    - `app.security.pattern = isolation` (dir `../isolation`);
    - CSP `default-src 'self'; connect-src 'self' ipc: http://ipc.localhost <SERVER_ORIGIN>; img-src 'self' data: https://a.tile.openstreetmap.fr https://server.arcgisonline.com; style-src 'self' 'unsafe-inline'; frame-src 'none'; object-src 'none'`;
    - bundle identifier `org.trinetra.spike`.
  - Protocol: a custom `trinetra-app` URI scheme protocol serves `dist/` through `protocol::resolve`. The main window loads it.
  - The main window's `on_navigation` allows only the app origin; `on_new_window` is denied.
  - Deep links: the `deep-link` plugin registers `trinetra`. Handler: `parse` → navigate the main window to `route.path()`; on `Err`, log and ignore.
  - Isolation `index.js`: forwards only the five command names, with argument checks (`token_set`: one string ≤ 8,192); drops everything else.
  - Keychain: `keyring` crate, macOS native and Linux Secret Service features; record the version used.
- [ ] **Step 4: Verify.**
  - `cargo test`: all pass.
  - `cargo clippy -- -D warnings`: clean.
  - `npx tauri build --bundles app` produces `Trinetra Spike.app`.
  - Launching it with the backend (`TRINETRA_SPIKE=true`) and the seed DB shows the login page.
- [ ] **Step 5: Commit** `spike(tauri): app shell, bridge commands and validators (#32)`.

### Task 4: Desktop adapters and spike pages in the frontend

**Files:**
- Create:
  - `frontend/lib/tokenStore.ts`;
  - `frontend/lib/spikeReport.ts`, `frontend/lib/frameStats.ts`, `frontend/lib/frameStats.test.mjs`;
  - `frontend/pages/spike/evidence-table.tsx`, `frontend/pages/spike/open-file.tsx`, `frontend/pages/spike/secrets.tsx`.
- Modify: `frontend/components/auth/LoginPanel.tsx` and `components/overview/OverviewWorkspace.tsx`: token read/write through `tokenStore` (the slice's pages only; the other call sites are #33).

**Interfaces:**
- Consumes: `apiUrl`, `isDesktop` (Task 1); commands (Task 3); `POST /api/v1/spike/report` and `GET /api/v1/spike/evidence-records` (Task 2).
- Produces:
  - `tokenStore.get(): Promise<string | null>`, `set(token)`, `clear()`: `sessionStorage` on the web, the `token_*` commands on the desktop.
  - `report(kind, runId, payload): Promise<void>`. `runId` comes from the `run` query parameter.
  - `frameStats(intervalsMs: number[]) -> {count, p95, max, over50}`.
  - Overview marks "interactive" (data loaded and Leaflet `load` fired for the first tile layer) and reports `{event: "interactive", t_ms: Date.now()}`.
  - With `?measure=pan`, the overview runs a fixed pan/zoom script and reports frame intervals. `/spike/evidence-table/?measure=scroll` loads 10 pages of 100, renders `RecentEvidenceTable`, scrolls top to bottom over 10 s, and reports intervals.
  - `/spike/open-file/` has an "Open file" button that shows the summary. `/spike/secrets/?run=` logs in with the seed credentials, stores the token, reloads, reads it back, reports `{token, roundtrip_ok}`, then clears it on a second visit with `&step=clear`.

- [ ] **Step 1: Write failing tests** `frameStats.test.mjs`:
  - `frameStats([16,16,16,60])` → `{count:4, max:60, over50:1}`;
  - p95 of 1..100 → 95 (nearest-rank);
  - an empty array → `{count:0, p95:0, max:0, over50:0}`.
- [ ] **Step 2: Run** `npm test`. Expected: FAIL.
- [ ] **Step 3: Implement** the modules and pages. The spike pages are excluded from the web build unless `DESKTOP_EXPORT=1` or `NEXT_PUBLIC_SPIKE=1` (they render a not-found message otherwise).
- [ ] **Step 4: Verify.**
  - `npm test`, lint and web build pass.
  - Re-export and rebuild Tauri. Manually confirm in the app: log in, the overview map renders, `/incidents/<watchlist id>` reloads (Cmd-R) to the same incident, and Open file shows the hash of a known file.
- [ ] **Step 5: Commit** `spike(frontend): keychain token adapter, measurement and spike pages (#32)`.

### Task 5: Electron baseline shell

**Files:**
- Create: `spikes/desktop-runtime/electron/` (`package.json` with `electron` 45.x and `@electron/fuses`), `main.mjs`, `protocol.mjs`, `fuses.mjs`, `test/hardening.test.mjs`, `test/protocol.test.mjs`

**Interfaces:**
- Consumes: `dist/`, the `rewriteAppPath` cases (Task 1), and the report endpoint and measurement pages (Tasks 2 and 4). The origin `app://trinetra` is in the Task 2 CORS list.
- Produces:
  - `resolve(pathname) -> string`, same as Task 1.
  - `windowOptions()` exported for the test.
  - The app loads `app://trinetra/<start path>`; start path from `TRINETRA_START_PATH`.

- [ ] **Step 1: Write failing tests.**
  - `hardening.test.mjs` asserts `windowOptions().webPreferences` has:
    - `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`, `webSecurity: true`;
    - no `preload`.
  - `protocol.test.mjs` runs the Task 1 cases through `resolve`.
- [ ] **Step 2: Run** `node --test test/`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `protocol.handle("app", …)` serves `dist/` through `resolve`, with the same CSP header as Tauri (minus `ipc:`).
  - `will-navigate` is blocked unless the target is `app://trinetra`; `setWindowOpenHandler` → `deny`.
  - A packaging script applies fuses: RunAsNode off, EnableNodeOptionsEnvironmentVariable off, EnableNodeCliInspectArguments off, EnableCookieEncryption on, EnableEmbeddedAsarIntegrityValidation on, OnlyLoadAppFromAsar on.
- [ ] **Step 4: Verify.**
  - Tests pass.
  - The packaged app (`npm run package`) shows the same login and overview.
  - `npx @electron/fuses read --app <path>` lists the fuses above.
- [ ] **Step 5: Commit** `spike(electron): hardened baseline shell (#32)`.

### Task 6: Security probe, static checks and secrets check

**Files:**
- Create:
  - `spikes/desktop-runtime/probe/index.html`, `probe/probe.js`;
  - `spikes/desktop-runtime/scripts/probe.mjs`, `scripts/static-check.mjs`, `scripts/secrets-check.mjs`;
  - `spikes/desktop-runtime/scripts/lib/run-app.mjs`.

**Interfaces:**
- Consumes: the Tauri app (Task 3), report sink (Task 2), secrets page (Task 4).
- Produces:
  - `runApp({runtime: "tauri" | "electron", startPath, runId, timeoutMs}) -> {pid, launchedAtMs, waitForReport(kind, predicate, timeoutMs), stop()}`. It launches the packaged binary directly (not `open`) and tails `$SPIKE_REPORT_PATH`. Tasks 7 and 8 reuse it.

- [ ] **Step 1: Write the probe expectations first** as the assertion table in `probe.mjs`. Each case must report `refused`:

  | Case | How |
  |---|---|
  | `custom_not_granted` | invoke `spike_forbidden` |
  | `plugin_shell` | invoke `plugin:shell\|execute` |
  | `plugin_fs` | invoke `plugin:fs\|read_text_file` with `/etc/hosts` |
  | `plugin_http` | invoke `plugin:http\|fetch` |
  | `token_set_bad_args` | `token_set` with a number, and with 8,193 chars |
  | `iframe_remote` | an `https://example.org` iframe is blocked by CSP (`securitypolicyviolation` fires) |
  | `window_open_remote` | `window.open` returns null |
  | `navigate_remote` | after `location.href = "https://example.org"`, the page still reports after 2 s |

  These must report `allowed`: `app_info` returns the version and arch; the `token_get` round trip works.

  - `static-check.mjs` asserts:
    - no capability file contains `"remote"`;
    - `Cargo.toml` has no `tauri-plugin-shell|fs|http|process`;
    - the capability grants exactly the five `allow-*` permissions;
    - the CSP contains `frame-src 'none'`.
  - `secrets-check.mjs` passes if:
    - after `/spike/secrets/`, the reported token is in the keychain (`security find-generic-password -s trinetra -a <origin> -w`);
    - the token is absent from `~/Library/{Application Support,Caches,WebKit}/org.trinetra.spike`, `~/Library/Saved Application State` and the app's stdout/stderr;
    - after `&step=clear`, the keychain item is gone.
- [ ] **Step 2: Run** `node scripts/probe.mjs` against a deliberately weakened local build (grant `spike_forbidden` in the capability). Expected: `custom_not_granted` FAILS. This proves the probe can see a failure. Then revert the change.
- [ ] **Step 3: Implement** `probe.js` and the runner. The probe build adds only `probe/` to `dist/` (`PROBE=1` in the export script).
- [ ] **Step 4: Verify** that `probe.mjs`, `static-check.mjs` and `secrets-check.mjs` all exit 0 on the normal build. Save their JSON output under `measure/results/`.
- [ ] **Step 5: Commit** `spike(security): IPC probe, static config and secrets checks (#32)`.

### Task 7: Signed update tests

**Files:**
- Create: `spikes/desktop-runtime/scripts/update-check.mjs`, `scripts/update-server.mjs`
- Modify: `tauri.conf.json` (updater pubkey and endpoint `http://127.0.0.1:8765/latest.json`, spike only); `lib.rs` (check for updates at startup and report the outcome via the report sink as `kind: "perf"`, `event: "update"`)

**Interfaces:**
- Consumes: `runApp` (Task 6).
- Produces: `update-server.mjs --mode ok|tampered|interrupt` serves `latest.json` and the `.app.tar.gz`:
  - `tampered` flips one byte in the archive;
  - `interrupt` closes the socket after 50% on the first request only.

- [ ] **Step 1: Write the expectations** in `update-check.mjs`. Build v0.0.1 and v0.0.2 (signed with a key from `npx tauri signer generate`, kept outside the repo):
  - `ok`: after restart, `app_info.version == 0.0.2`;
  - `tampered`: the report says signature verification failed, and the version stays 0.0.1;
  - `interrupt`: the first attempt fails, the app still runs 0.0.1, and the second launch updates to 0.0.2.
- [ ] **Step 2: Prove the check can observe a rejection.** Run `ok` mode against a v0.0.1 built with a *different* pubkey. Expected: the `ok` expectation FAILS (update rejected).
- [ ] **Step 3: Implement** the server and the startup update hook.
- [ ] **Step 4: Verify** that all three modes pass. Save the output.
- [ ] **Step 5: Commit** `spike(update): signed, tampered and interrupted update checks (#32)`.

### Task 8: Measurements, packaging and workflow checks

**Files:**
- Create: `spikes/desktop-runtime/scripts/measure.mjs`, `scripts/memory.mjs`, `scripts/package-twice.sh`, `measure/results/*.json`

**Interfaces:**
- Consumes: `runApp` (Task 6), measurement pages (Task 4), `frameStats` (Task 4).
- Produces: `measure.mjs --runtime tauri|electron --runs 10` → `measure/results/<runtime>.json` with, per run, `cold_start_ms`, `idle_rss_mb`, `pan {p95,max}`, `scroll {p95,max}`, plus `bundle_bytes`.

- [ ] **Step 1: Write failing checks.**
  - `measure.mjs` fails a run (records `error`, no number) when no `interactive` report arrives within 15 s.
  - Test it by running with the backend stopped. Expected: 10 runs, each with `error: "timeout"`, exit code 1.
- [ ] **Step 2: Implement.**
  - **Cold start** = `interactive.t_ms − launchedAtMs`.
  - **Memory:** for Electron, the summed RSS of the main process and its descendants. For Tauri, the RSS of the app plus the `com.apple.WebKit.*` processes that appeared after launch. Snapshot the WebKit PIDs before launch; record that Safari and other WebKit apps were closed.
  - **Frames:** use runs with `?measure=pan` and `/spike/evidence-table/?measure=scroll`.
  - **Bundle:** `du -sk` of the `.app`, plus the `.dmg` for Tauri.
  - `package-twice.sh`: clean clone into a temp dir, build Tauri and Electron twice, and record durations and bundle hashes.
- [ ] **Step 3: Run** 10 runs per runtime, `package-twice.sh`, and the hot-reload check (`npx tauri dev` with `next dev`: edit a string in the overview, confirm it appears without `cargo` recompiling, from the dev log). Record the keyboard-only walk of the slice (login, overview, table, incident, open file) as pass, or as a list of defects. Classify each defect as runtime or frontend per the failure rule.
- [ ] **Step 4: Verify** that the results files exist, with 10 entries per runtime and no `error` entries.
  - **Stop rule:** if Tauri misses a security criterion for a reason caused by Tauri, stop here and report to the product owner.
- [ ] **Step 5: Commit** the results and scripts: `spike(measure): measurements and packaging runs (#32)`. Push `spike/32-desktop-runtime` and record its SHA.

### Task 9: Report, bridge contract and ADR update (on `docs/32-desktop-runtime-spike`)

**Files:**
- Create: `docs/architecture/spikes/32-desktop-runtime.md`, `docs/architecture/desktop-os/desktop-bridge.md`
- Modify:
  - `docs/architecture/desktop-os/threat-boundaries.md` (TB-1 links to the bridge doc);
  - `docs/architecture/adr/0002-desktop-runtime.md` (results table, open gates, status line);
  - `docs/product/2026-12-12-requirements-catalogue.md` (FR-DSK-01/03/04/05, NFR-PERF-01/02/04 evidence notes).
- Add: this plan.

- [ ] **Step 1: Write the report** per the spike protocol:
  - the machine and all versions (macOS, Rust, Node, Tauri CLI and crate, Electron, `keyring`);
  - the spike SHA;
  - the exact commands;
  - raw numbers (median, p95 and max over 10 runs) for both runtimes;
  - a pass, fail or pending row for **every** ADR-0002 criterion;
  - the frontend defects filed as issues (numbers);
  - limitations (warm disk cache; WebKit process attribution; macOS arm64 only).
- [ ] **Step 2: Write `desktop-bridge.md`:**
  - the command table, origin policy, deep-link grammar, file-dialog rules, CSP and plugin policy;
  - the open item on configuring the server origin in a shipped app (#29/#33);
  - a STRIDE table over TB-1, TB-2, deep links and file dialogs, each threat with its control and its test (probe case, Rust test, or "pending").
- [ ] **Step 3: Update ADR-0002.**
  - The status stays "Accepted (evidence pending)".
  - Add "Spike results (macOS arm64)" with the table and the list of open gates: Linux x86_64/arm64, macOS x86_64, VoiceOver/Orca, Developer ID signing and notarization.
- [ ] **Step 4: Verify** with `grep -c` that every ADR-0002 criterion row appears in the report table. Check that the links resolve (the same link check used in earlier doc PRs).
- [ ] **Step 5: Commit, push, and open a PR to `dev`** with "Refs #32, epic #11" (not "Closes"). Comment on #32 with the open gates.
