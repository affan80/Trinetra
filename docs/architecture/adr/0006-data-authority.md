# ADR-0006: Local vs remote data authority

- **Status:** Accepted (evidence pending). Accepted by the product owner on 2026-12-12 under [ADR-0011](0011-product-owner-acceptance.md);
  the decision criteria below are now mandatory verification gates.
- **Proposed default:**
  - The **server's PostgreSQL** (and its evidence object store) is the **single authority**.
  - The desktop holds only a **bounded, read-only cache** plus credentials in the OS keychain.
  - There are **no offline writes in v1**.
  - A standalone install (ADR-0005) is its own independent authority. There is no multi-master sync.
- **Decided by:** #61 (offline contracts), which accepts or supersedes this ADR before any offline feature ships
- **Date:** 2026-12-12
- **Issue:** #26 (epic #9). Related: #45, #58, #60, #61, #62.

## Context

- The spec says: "PostgreSQL remains the source of truth for core identity, case, evidence and audit metadata. No database,
  graph, search, queue or deployment migration may silently fork the authoritative record."
- Product-owner input: server first, local optional, air-gapped not required.
- Evidence has to keep hashes, provenance and an audit trail, so conflicting copies are an integrity risk.

## Options

| Option | Strengths | Weaknesses |
|---|---|---|
| **A. Server authoritative; read-only desktop cache** | One record. Audit and authorization stay server-side. Simplest correct model. | No editing while disconnected. |
| B. Local-first with background sync (CRDT or replication) | Full offline editing. | Merging evidence, audit and permission changes is hard and risky. Every client becomes a data store to secure. Out of scope while air-gap isn't required. |
| C. Server only, no cache | Simplest. | Poor experience on flaky networks, and no fast restart of the last view. |

## Proposed default: A

What the desktop may hold, and how:

| Data | Rules |
|---|---|
| Credentials | Session token and refresh material in Keychain (macOS) or Secret Service (Linux) only. Never in files, `localStorage` or logs. |
| Cache | API responses for recently viewed objects, map tiles, UI layout and preferences. |

Cache rules:

- It relies on **mandatory full-disk encryption** (product-owner input, 2026-12-12): LUKS2 on TRINETRA OS, FileVault on
  macOS, full-disk encryption on other Linux. The app **checks for disk encryption at startup**. If it can't confirm
  encryption, it keeps **no local cache** and says so in its status area, instead of falling back to a plaintext cache.
- It is stored in a per-user location.
- It is bounded in size.
- It is cleared on logout and when the account or server changes.
- It is never authoritative. Writes always go to the server, and a failed write is shown as failed, not queued silently.

**Evidence bytes:** downloaded only on explicit user action. They are verified against the server's SHA-256 hash before
they are opened.

## Decision criteria (#61)

| Criterion | Pass condition |
|---|---|
| No offline writes | Writes made while disconnected fail visibly; nothing is queued or replayed silently |
| Cache bounds | The cache stays under its configured size limit, and is cleared on logout or a server/account change |
| Encryption gate | With disk encryption off, the app keeps no cache and shows why |
| Credentials | No token or secret appears in files, `localStorage`, `sessionStorage` or logs (checked by searching the profile and logs) |
| Evidence integrity | A downloaded evidence file whose hash doesn't match the server's SHA-256 is refused |

## Consequences

- Authorization stays entirely server-side, which keeps the IDOR fixes in #58 meaningful.
- Offline editing is deliberately deferred. #61 must write a superseding ADR before any write-while-disconnected feature.
- A standalone install has its own users and data. Moving data between a standalone install and a server is an explicit
  export/import workflow (#62), not sync.

## Rejected alternatives

- **B:** the integrity, security and complexity costs aren't justified without an air-gap requirement.
- **C:** a small cache materially improves usability at low risk.

## Open questions

- Retention and classification rules for cached data (#60).
- Should evidence previews be cached? The default is no.
