# Repository Inventory and Migration Baseline — Design (short)

**Issue:** #25 · **Epic:** #9 · **Status:** approved by product owner 2026-12-12

## Intent
Give every later workstream (#26, #27, #41, #42 and the implementation epics) an evidence-based picture of what
the repository actually runs today. That picture covers active and legacy paths, duplicates, the test baseline
and risks. Old docs and directory names are not trusted as evidence.

## Goals
- A component matrix that classifies every area as reuse, refactor, replace, deprecate or remove, with evidence and an owning issue.
- A dependency map, a duplicate-path map, and a test/build baseline that keeps known pre-existing failures separate.
- A risk register with file:line evidence. Each risk is mapped to an existing epic issue, and risks with no covering issue are flagged **UNTRACKED**.
- Everything can be reproduced with the read-only commands listed in the document.

## Non-goals
- No application code changes. This follows #25's rule; fixes belong to the owning issues.
- No deletion of dead code. #42 owns that, after a reference audit.
- No new GitHub issues filed automatically. UNTRACKED risks are listed for the maintainers to decide.

## Approaches
| Approach | Trade-off | Decision |
|---|---|---|
| Single Markdown inventory plus the reproduce commands inside it | Fully reviewable in one PR. Needs no new code or dependencies. | **Chosen** |
| Markdown plus a helper script that regenerates the import graph | More automatic, but it is a code change, which #25 forbids. | Rejected |
| Adopt pydeps or import-linter | A new dependency without an ADR, which the epic forbids. | Rejected |

## Decisions
- Deliverable: `docs/architecture/inventory/2026-12-12-repository-baseline.md`.
- Every risk claimed by an earlier exploratory agent was re-verified against the code before inclusion. Wrong claims were corrected (see R-14).
- `.gitignore` gains `!docs/architecture/**/*.md` and `!docs/superpowers/**/*.md`, so architecture and design docs are tracked normally instead of force-added.
- The PR references #25 and #9 without closing them, following the issue's definition of done.
