# TRINETRA Desktop and OS: Trust Boundaries (draft)

- **Status:** Draft for review, based on ADRs accepted by the product owner (evidence pending, ADR-0011) and ADR-0010 (identity). A full threat model per component belongs to #32 (desktop
  bridge), #59 (OS hardening) and #58 (identity).
- **Issue:** #26 (epic #9)

**Assets:** original evidence and provenance, case and investigation data, user credentials and sessions, audit records,
signing keys, and the integrity of the installed software.

**Out of scope by policy (spec §4):** targeting, weapon control, covert collection, bypassing access controls.

## Trust boundaries

| # | Boundary | Untrusted side | Main threats | Required controls | ADR | Owner |
|---|---|---|---|---|---|---|
| TB-1 | WebView UI ↔ native core | UI content, which renders scraped titles and URLs | XSS escalating to host commands; arbitrary IPC; shell execution | Capability allowlist; no IPC for remote origins; strict CSP; no shell or `eval`; scheme-checked links (#77); validated IPC arguments | 0002 | #32, #33 |
| TB-2 | Desktop app ↔ TRINETRA server | Network | Credential theft, MITM, IDOR, token replay | HTTPS only, with optional certificate pinning for managed deployments; tokens in the OS keychain; short-lived tokens; server-side object authorization; API version negotiation | 0002, 0006, 0010 | #58, #41 |
| TB-3 | Server ↔ external sources | Source content, DNS, redirects | SSRF, malicious content, robots and policy violations | Hardened fetch (resolve-once, global-IP check, allowlist; fixes for #25 R-12/R-13); size limits; robots and policy enforcement; content treated as untrusted data | — | #67, #68 |
| TB-4 | User ↔ local disk and cache | Other local users; a stolen device | Cache disclosure; credential theft; tampering with evidence copies | **Mandatory** full-disk encryption (LUKS2/FileVault), and no cache if encryption can't be confirmed; per-user cache cleared on logout; no plaintext secrets; evidence verified against server hashes | 0006, 0008 | #61, #72 |
| TB-5 | Device ↔ update feed and registry | Network; a compromised host | Malicious update, downgrade, rollback attack | Signatures (updater key; cosign policy); signed version metadata; no unsigned fallback; atomic install with rollback | 0007, 0008 | #34, #40 |
| TB-6 | Firmware ↔ boot chain ↔ OS | Physical attacker, bootkits | Unsigned bootloader or kernel; tampered OS image | Secure Boot with upstream-signed shim and kernel; read-only `/usr`; image signature verification | 0003, 0008 | #36, #40 |
| TB-7 | Standalone services ↔ rest of the host | Other local processes and users | Exposed ports; privilege escalation; secret leakage | Services bound to `127.0.0.1`; rootless or unprivileged accounts; systemd sandboxing; secrets injected at runtime, not from defaults (#25 R-05) | 0005 | #39 |
| TB-8 | CI/build ↔ artifacts | Dependencies, CI runners | Supply-chain compromise | Pinned and locked dependencies; SBOM; vulnerability gates; provenance attestations; restricted signing identities | 0008 | #59, #63 |
| TB-9 | Client ↔ third-party map tile hosts | Tile providers | Areas of interest leak through tile requests; licence breach at desktop scale | Tiles served by the TRINETRA server (proposed); no direct third-party tile fetches from clients unless licensing and privacy review allow it | 0002 | #53 |
| TB-10 | Browser ↔ web compatibility UI | Browser extensions, XSS, shared machines | The token in `sessionStorage` is readable by injected script; session left open on shared machines | Strict CSP; scheme-checked links (#77); short token lifetime; move to HttpOnly, SameSite cookies with CSRF protection for the web build (#58) | 0010 | #58 |

## Pre-existing weaknesses that cross these boundaries

These must be fixed before the boundaries above can be relied on. They come from the #25 baseline:
R-03 (IDOR on dedup), R-04 (shared salt), R-05 (default secrets), R-12 (SSRF gaps), #77 / R-29 (link XSS, fixed) and
R-38 (no CI).
