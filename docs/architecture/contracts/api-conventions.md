# API Conventions (`/api/v1`)

- **Issue:** #41 (epic #13)
- **Applies to:** every client of the TRINETRA server: the desktop app, the web UI (through its Next.js proxy), local
  services, CLI scripts and integrations.
- **Enforced by:** `backend/app/api/contract.py` and `backend/tests/test_api_contract.py`.
- **Related:**
  - [Domain boundaries](README.md)
  - [Compatibility and versioning policy](../compatibility-and-versioning.md)
  - [ADR-0007 update model](../adr/0007-update-model.md)
  - [ADR-0010 identity](../adr/0010-identity-and-accounts.md)

## 1. The contract is the OpenAPI document

- `contracts/openapi/v1.json` is the committed contract, generated from the running application.
- **Changing the API means changing that file in the same PR.** The test `test_openapi_snapshot_is_current` fails until
  you run `python -m scripts.export_openapi` and commit the diff, so reviewers always see contract changes.
- `python -m scripts.check_openapi_compat OLD.json NEW.json` reports breaking changes. Within `/api/v1` only additive
  changes are allowed (§6). CI (#63) runs it against the base branch's snapshot.

## 2. Versioning and compatibility

| Rule | Detail |
|---|---|
| Path version | Every API route lives under `/api/v1/`, except the unauthenticated liveness probe `/health`. A test enforces this. |
| Version discovery | `GET /api/v1/meta` is public and returns `product`, `product_version` (SemVer), `current_api_version` and `supported_api_versions`. The desktop app calls it before login and refuses to connect when its API version isn't supported (ADR-0007). |
| Product version | `TRINETRA_VERSION` (default `0.1.0`), shown as the OpenAPI `info.version`. It stays 0.x until the first release. |
| Breaking changes | Only in a new path version (`/api/v2`), with the deprecation process in the [compatibility policy](../compatibility-and-versioning.md) §4. |

## 3. Authentication

- Every `/api/v1` route needs a bearer token **except** `POST /auth/register`, `POST /auth/login` and `GET /meta`.
  `test_protected_routes_reject_anonymous_requests` checks **every** route, so a new route without authentication fails CI.
- Authorization is enforced on the server for every object (FR-SEC-02). An object the caller may not see returns
  **404**, not 403, so its existence isn't revealed.
- The account and session model is defined by [ADR-0010](../adr/0010-identity-and-accounts.md). Implementation is in #58,
  which will disable `/auth/register` outside the development profile.

## 4. Errors

Every error response, including unknown routes, validation failures and unhandled exceptions, has this shape:

```json
{
  "detail": "Watchlist not found",
  "error": {
    "code": "not_found",
    "message": "Watchlist not found",
    "request_id": "6f1c0a3e2b4d4f7e9a1b2c3d4e5f6a7b"
  }
}
```

- **`error.code`** is stable, and **clients branch on it, never on `message`**.
- `detail` is kept for compatibility: `frontend/lib/api.ts` reads it today. For validation errors it holds the
  field-level list from FastAPI.
- Unhandled exceptions return `internal_error` with a generic message. The cause is logged with the request ID and never
  returned to the client.

| HTTP | `error.code` | Meaning |
|---|---|---|
| 400 | `bad_request` | Malformed request |
| 401 | `unauthenticated` | Missing or invalid token |
| 403 | `forbidden` | Authenticated, but the role doesn't allow the action |
| 404 | `not_found` | No such route or object, **or the caller may not see it** |
| 405 | `method_not_allowed` | Wrong HTTP method |
| 409 | `conflict` | State conflict, such as an invalid lifecycle transition or a duplicate name |
| 413 | `payload_too_large` | Body over the limit (uploads, #46) |
| 422 | `validation_failed` | The body or query failed validation |
| 429 | `rate_limited` | Too many requests (login rate limit, ADR-0010) |
| 500 | `internal_error` | Unexpected server error |
| 502 | `upstream_failed` | A source or upstream service failed, such as an RSS fetch |
| 503 | `unavailable` | A dependency is down, or the server is in maintenance |
| other | `http_error` | Any status not listed above |

The web proxy (`frontend/pages/api/backend/[...path].ts`) uses the same envelope for its own errors. Its
`request_id` is `null` because the request never reached the backend.

## 5. Request IDs

- Every response carries `X-Request-ID`.
- A client may send its own `X-Request-ID` (1–64 characters from `[A-Za-z0-9._-]`), which is echoed back. Any other value
  is replaced with a fresh ID, so headers and logs can't be injected into.
- The same ID appears in `error.request_id` and in server logs. Include it in bug reports.

## 6. Pagination and lists

| Rule | Detail |
|---|---|
| Parameters | `limit` (1–100, default 100) and `offset` (≥ 0, default 0). Out-of-range values return **422**; they are not silently clamped. |
| Total | The `X-Total-Count` response header holds the number of items the caller can see. |
| Order | Every paginated list has a deterministic order, with a unique tiebreaker, so pages never overlap or skip items. |
| Body | In `/api/v1`, list endpoints keep their existing bodies: a bare JSON array, or `{items, total, page, size}` for `source-audit/outputs`. Changing them would break clients. New list endpoints use a bare array plus `X-Total-Count`. |

Endpoint status at this baseline:

| Endpoint | Paginated | Notes |
|---|---|---|
| `GET /watchlists` | **Yes** | Ordered by `created_at` descending, then `id` |
| `GET /watchlists/{id}/audit` | **Yes** | Ordered by `timestamp` descending, then `id` |
| `GET /sources` | **Yes** | Ordered by `name`, then `id` |
| `GET /records/{id}/duplicates`, `/similarities`, `GET /duplicate-clusters/{id}/members` | Partly | These have `limit` and `offset`, but clamp instead of returning 422, and send no total. `/similarities` returns 500 (R-02, #47). |
| `GET /collection-plans`, `GET /collection-jobs` | **No** | Visibility is filtered after `LIMIT` (R-11). They must be filtered in SQL first, so they're left for #58 rather than given a wrong total. |
| `GET /source-audit/outputs` | Own scheme | `page` and `size`; kept for the web UI |

## 7. Data formats

| Item | Rule |
|---|---|
| IDs | UUID strings. Evidence record IDs are opaque strings. |
| Timestamps | ISO 8601 in UTC (`…Z` or `+00:00`) |
| Enums | UPPER_SNAKE_CASE strings. Clients must tolerate values they don't recognise (additive change). |
| Unknown fields | Clients must ignore response fields they don't recognise. Additive response fields aren't breaking changes. |
| Writes | Create and lifecycle operations are audited (FR-SEC-04). Idempotency keys for retried writes come with the worker and desktop retry work (#69, #29). |
