# Evidence contract

Status: implemented for issue #45 (epic #16). Requirements: FR-EVD-01, FR-EVD-02, FR-EVD-07, NFR-DATA-01.
Operator procedures: [operations.md](operations.md).

## Authority

| What | Authoritative store | Code |
|---|---|---|
| Bytes of originals and derivatives | Content-addressed object store: a local volume (`RAW_OBJECT_ROOT`) or S3/MinIO (`MINIO_ENDPOINT`) | `backend/app/services/object_store.py` |
| Metadata, provenance, lineage | PostgreSQL (SQLite in development and tests) | `raw_objects`, `collection_provenance`, `derived_artefacts` |
| Schema | Alembic migrations, `backend/alembic/versions/` | `0001_layer1` baseline, `0002_derived_artefacts` |

## Rules

1. **Content addressing.** An object's key is the SHA-256 of its bytes: `raw/<sha[:2]>/<sha>` (local: `<root>/<sha[:2]>/<sha>`).
   The same bytes are stored once, whoever collected them.
2. **Never overwritten.** A key that already exists is reused only if its bytes still hash to the key. A corrupted
   object is never silently reused: `put` raises `EvidenceIntegrityError`.
3. **Read-after-write.** Every `put` reads the object back and re-hashes it before returning the URI. A caller-supplied
   digest that does not match the bytes is rejected.
4. **Store boundary.** `get` reads only objects in the store's own layout. Other paths, other buckets and other
   schemes are refused, so a stored URI cannot be used to read arbitrary files.
5. **One row per collection.** Each collection creates a `raw_objects` row (`evidence_id` `EV-…`) and a
   `collection_provenance` row: source, collector and version, requested and final URL, redirect chain, sanitised
   headers, observation time, checkpoints.
6. **Multi-source references.** When several sources return the same bytes, every row points to the same object, and
   `provenance_for()` returns every collection of those bytes. No provenance is merged or lost.
7. **Derivatives are separate.** Parsed text, translations, OCR, thumbnails and AI output are `derived_artefacts`
   (`DA-…`). Each is its own content-addressed object, linked to one original, with processor, processor version and
   parameters. `parent_artefact_id` chains derivatives, for example a translation of parsed text, and a chain never
   crosses originals.
8. **Immutability.** The ORM refuses updates and deletes of `raw_objects` (except `malware_status`, which is filled in
   by scanning later), `collection_provenance` and `derived_artefacts` (`ImmutableEvidenceError`).
   This guards ORM unit-of-work changes only. Bulk `update()`/`delete()` statements, raw SQL and other database clients
   bypass it. Application code must not use those on these tables. Database-level enforcement (triggers or a
   write-once role) is not implemented yet; until then, integrity verification is the control that detects changes
   to the bytes.

## Integrity verification

`verify(uri, sha)` returns `ok`, `mismatch` or `missing`; `integrity_status` adds `unreadable` for URIs this store
cannot read (for example evidence written to a different backend). `verify_all()` re-hashes every original and
derivative. It is read-only.

## API

Both endpoints need authentication. Evidence is visible exactly when its watchlist is visible to the caller
(`find_watchlist`). Evidence with no watchlist is visible to ADMIN only. Unknown and invisible evidence both return
`404`, so existence is not revealed.

| Endpoint | Returns |
|---|---|
| `GET /api/v1/evidence/{evidence_id}` | `evidence` (hash, type, size, source, retrieval time, collector, malware status), `provenance` (every collection of the same bytes the caller can see), `derivatives` (kind, parent, processor and version, parameters, hash) |
| `GET /api/v1/evidence/{evidence_id}/integrity` | `status` of the original and of each derivative: `ok`, `mismatch`, `missing` or `unreadable` |

Storage URIs are not returned: they reveal server paths and are not needed by clients.

## Not covered here

- Empty HTTP 304 responses are still stored as evidence (R-14, #68).
- Secure upload and quarantine (FR-EVD-06, #46).
- Running the migration and integrity tests in CI (#63).
- Database-level immutability (triggers or a write-once role) and retention or legal hold: not decided; would need an ADR.
