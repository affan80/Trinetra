# ADR-0010: Identity and user accounts

- **Status:** Accepted (product-owner decision, 2026-12-12). Implementation and verification are in #58.
- **Decision:** **Local accounts on the TRINETRA server.** The server is its own identity provider. There is no external
  single sign-on (SSO) in v1.
- **Date:** 2026-12-12
- **Issue:** epic #9 (scope: "ADRs for … identity …"). Related: #58, #33, #72; threat boundaries TB-2 and TB-10.

## Context

The active backend (`backend/app/main.py`, `backend/app/core/security.py`) already has local accounts, but the
[repository baseline](../inventory/2026-12-12-repository-baseline.md) found these defects:

| Defect | Risk |
|---|---|
| Every password is hashed with the **same salt**, derived from the JWT secret | R-04 |
| The JWT secret has an insecure default | R-05 |
| `POST /auth/register` lets **anyone create an account**. It's forced to ANALYST, but open sign-up is still unwanted. | — |
| `POST /auth/login` has **no rate limit** | R-07 |
| Only one long-lived access token exists. There are no refresh tokens and no revocation. | — |
| The web UI keeps the token in `sessionStorage` | TB-10 |

The product owner chose to keep identity on the TRINETRA server instead of integrating an external identity provider.

## Options

| Option | Summary | Why chosen or not |
|---|---|---|
| **A. Local server accounts** | Users, password hashes and sessions live in the server's PostgreSQL | **Chosen.** Builds on existing code. Works in connected and standalone mode (ADR-0005) with no external dependency. |
| B. External identity provider (OIDC/SAML SSO) | Delegate sign-in to the organisation's identity provider | Deferred. It needs an identity provider in every deployment, standalone included. It can be added later by a superseding ADR. |
| C. LDAP / Active Directory bind | Check passwords against a directory | Rejected for v1, for the same dependency reasons as B. It also sends passwords to another system. |
| D. OS accounts as TRINETRA identity | Sign in to TRINETRA with the macOS or Linux login | Rejected. It doesn't work for a remote server, and it ties server permissions to individual machines. |

## Decision

1. **Account store.** Accounts are rows in the server's PostgreSQL, with a stable UUID per user. A standalone install
   has its own independent accounts (ADR-0006). The user model is designed so that a future SSO link can be added (a
   nullable external subject) without migrating user IDs.
2. **Provisioning.**
   - **Admins create accounts**, by invitation or by setting a one-time password. **Public self-registration is
     disabled** everywhere except a development profile.
   - The **first admin** is created by an install-time CLI command. There are **no default credentials**.
3. **Passwords.**
   - Hashed with **scrypt** from the Python standard library, so no new dependency. Each user gets a **random 16-byte
     salt**, and the cost parameters are stored with the hash so they can be raised later.
   - Existing hashes are **upgraded the next time the user logs in**.
   - Policy: at least 12 characters, with no composition rules (NIST SP 800-63B).
   - **Admins reset passwords**, issuing a one-time password the user must change. There is no email dependency.
4. **Sessions.**
   - A **short-lived access token** *(proposed: 15 minutes)*.
   - A **rotating refresh token**. It is stored **hashed on the server**, so it can be revoked, and reuse of an old token
     revokes the whole token family.
   - **Desktop app:** the refresh token lives **only in the OS keychain** (FR-DSK-03, ADR-0002).
   - **Web UI:** an **HttpOnly, SameSite cookie** with CSRF protection replaces `sessionStorage` (TB-10).
5. **Revocation.**
   - Disabling a user, changing their role or resetting their password revokes their refresh tokens. Access stops
     within one access-token lifetime at most.
   - Object and case authorization is checked on every request (FR-SEC-02, FR-INV-02), so revoking case membership takes
     effect immediately.
6. **Login protection.** Login is **rate-limited per account and per source IP**, with increasing back-off. Every
   successful and failed login, and every account change, is **audited** (FR-SEC-04).
7. **Roles.** Roles stay in the server account: ADMIN, ANALYST and VIEWER today. Whether to add INVESTIGATOR is still open
   (FR-SEC-03).
8. **OS logins are separate.** Logging in to TRINETRA OS (#72) does not sign the user in to TRINETRA. The app always
   authenticates against a server account.

## Verification (#58)

These conditions are the acceptance tests for the implementation.

| Check | Pass condition |
|---|---|
| Unique salts | Two users with the same password get different hashes. An old global-salt hash still verifies and is re-hashed on login. |
| No open registration | `POST /auth/register` returns 403/404 outside the development profile. An admin can create and disable an account. |
| No default credentials | Startup fails outside the development profile if the JWT secret is the default (R-05). A fresh install has no usable account until the bootstrap CLI runs. |
| Rate limit | Repeated failed logins are throttled per account and per IP, and each failure is audited |
| Refresh rotation | A refresh token works once. Reusing it revokes the family. Disabling a user makes refresh fail immediately. |
| Token storage | The desktop stores no token outside the keychain (secret scan). The web build keeps no token in JavaScript-readable storage. |

## Consequences

- Every deployment, standalone included, works with no external identity service. This is consistent with the
  "no air-gap requirement" input, but doesn't depend on it.
- Organisations that want SSO need a superseding ADR and an identity-provider integration later. The account model keeps
  that path open.
- The server holds password hashes, so their protection depends on the database and backups being encrypted
  (NFR-DATA-02, ADR-0006).

## Open questions (resolved in #58, within this decision)

- Multi-factor authentication: TOTP mandatory for ADMIN and optional for others *(proposed)*.
- Final access- and refresh-token lifetimes, and the idle-session timeout for shared workstations.
- Whether to add an INVESTIGATOR role, or model case leads as case-level permissions (FR-SEC-03).
