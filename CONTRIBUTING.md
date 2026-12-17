# Contributing to TRINETRA

Thanks for helping build TRINETRA. This project collects and preserves public-source evidence, so
correctness, provenance, and security matter more than speed. These rules keep the pipeline auditable
and both long-lived branches, `dev` and `main`, always runnable.

## 1. Ground rules

- **Every pull request targets `dev`.** `dev` is the integration branch; `main` holds released, stable code.
  Never push directly to `dev` or `main`. Every change lands through a pull request (see §4).
- **`dev` and `main` must always work.** A PR that breaks the checks in §5 is not merged.
- **One concern per pull request.** A bug fix, a feature, or a cleanup — not all three together.
- **Stay inside the layer model.** Layers 1–5 (watchlists → collection planning → raw evidence →
  canonical records → quality/dedup) are the active scope. Do not add NER, LLM analysis, knowledge
  graphs, Kafka, Neo4j, or other "Design constraints" items from the README without an agreed design
  issue first.
- **Preserve evidence.** Collection and deduplication are non-destructive. Never delete or overwrite
  raw objects, canonical records, provenance, or duplicate observations to "fix" data.
- **Respect sources.** Collectors must obey robots.txt, source policy, domain allowlists, rate limits,
  and response-size limits. Do not add code that bypasses HTTP 403/429, CAPTCHAs, TLS errors, or
  robots blocks.

## 2. Where code goes

| Area | Path | Status |
|---|---|---|
| API, models, services, Layers 1–5 | `backend/app/` | **Active** |
| Dashboard | `frontend/` (Next.js pages router) | **Active** |
| Source registry tools | `scripts/`, `config/source_registry.yaml` | **Active** |
| Scrapy spiders, discovery, extractors | `services/ingestion/` | Optional collection stack |
| V1 investigations API, TUI | `services/api/`, `services/investigations/`, `tui/` | Legacy V1 |
| ML experiments (NER/OCR/ASR) | `models/` | Experimental, out of Layer 1–5 scope |

- New backend features go in `backend/app/`. Do not add new code to legacy or empty placeholder
  modules (for example `backend/app/routes/*.py`, `services/api_service/`).
- New outbound HTTP calls must use the SSRF-aware helpers in `backend/app/security/`
  (`http_client.py`, `network.py`). Do not call `requests`/`httpx` directly against user- or
  registry-supplied URLs.
- Database changes go in `backend/app/db/models.py` **and** a new Alembic revision under
  `backend/alembic/versions/`. Do not rely on `create_all` for schema changes.

## 3. Local setup

```bash
cp .env.example .env            # never commit .env
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
pip install -r requirements.txt  # only if you work on services/ingestion
export PYTHONPATH=.
uvicorn backend.app.main:app --reload --port 8000

cd frontend && npm ci && npm run dev
```

Or run the full stack with `docker compose up --build`. See the README for details.

## 4. Branches and commits

### Branching model

| Branch | Purpose | Who merges into it |
|---|---|---|
| `main` | Released, stable code. Protected. | Maintainers only, via a release PR from `dev` (or a hotfix PR) |
| `dev` | Integration branch and the repository's **default branch**. **All feature, fix and docs PRs target `dev`.** Protected. | Reviewed PRs from work branches |
| `<type>/<short-description>` | One piece of work | The author |

```text
feat/… fix/… docs/…  ──PR──▶  dev  ──release PR──▶  main
                                ▲                      │
                                └──── merge back ◀─────┘ (after a hotfix)
```

- **Start every branch from the latest `dev`:**
  `git switch dev && git pull && git switch -c <type>/<short-description>`
- **Open every PR with base `dev`:** `gh pr create --base dev` (or choose `dev` as the base on GitHub).
  A PR opened against `main` by mistake must be retargeted to `dev` before review.
- **Releases:** a maintainer opens a PR from `dev` to `main` titled `release: <version or date>`. It is merged with a
  **merge commit, not a squash**, so `dev` and `main` share history.
- **Hotfixes** (urgent production fixes only): branch `hotfix/<short-description>` from `main`, open the PR against
  `main`, then immediately merge `main` back into `dev` so the fix is not lost.
- **Issue closing:** `dev` is the default branch, so `Closes #123` closes the issue when the PR merges into `dev`.
  Use it only when the PR fully meets the issue's acceptance criteria; otherwise write `Refs #123`.
- **Branch protection** on `dev` and `main`:
  - Changes need a pull request; direct pushes are blocked. **Approvals are not required**: the repository owner, or
    anyone with write access, can merge a PR once it is ready. Reviews are still encouraged for non-trivial changes.
  - All review conversations must be resolved.
  - Force pushes and branch deletion are blocked.
  - Required status checks will be added once CI exists (#63).
  - Admins can bypass in an emergency. Record the reason in the PR.

### Branch names and commits

- Branch types: `feat/`, `fix/`, `security/`, `docs/`, `refactor/`, `test/`, `chore/`.
  Example: `fix/rss-304-handling`.
- Use [Conventional Commits](https://www.conventionalcommits.org/) in the imperative mood:

  ```text
  fix(backend): import or_ for record similarity query
  feat(frontend): add source health filter to collection page
  security(auth): use a per-user random password salt
  docs: add contribution rules
  ```

- Keep commits focused and spelled correctly. Describe *what* changed and *why* — not "fix bugs".
- Rebase on `dev` before opening or updating a PR if your branch is behind.

## 5. Tests and checks (required before every PR)

Run these from the repository root and make sure they pass:

```bash
PYTHONPATH=. python -m pytest -q
PYTHONPATH=. python -m compileall -q backend/app tests scripts
cd frontend && npm run lint && npm run build
docker compose config -q            # if you touched Docker/Compose files
```

Testing rules:

- **Every bug fix needs a regression test** that fails before the fix and passes after it.
- **Every new endpoint needs tests** for the happy path, for authorization (a non-owner and a VIEWER
  must be refused), and for at least one invalid input.
- Tests must be offline and deterministic. Use the fixtures in `tests/fixtures/`. Do not call live
  websites, Redis, or Postgres in the default test run; put those in `tests/integration/` and skip
  them when the service is not available.
- A test file must contain real `test_*` functions with assertions, not scripts that print or call
  `sys.exit`.

## 6. Security checklist

Every PR that touches the backend, collectors, or frontend must keep these true:

- [ ] No secrets, tokens, API keys, `.env` files, Telegram `*.session` files, or credentials in code,
      logs, error messages, or commits.
- [ ] Every endpoint that reads or changes a watchlist, plan, job, or record checks **ownership**
      (`ensure_*_access` helpers) as well as role. ADMIN-only actions use `require_roles("ADMIN")`.
- [ ] Queries use the ORM or bound parameters. No string-built SQL.
- [ ] List endpoints are paginated and bounded, and they filter by visibility **before** applying
      `LIMIT`.
- [ ] Outbound requests use the hardened client with timeouts, size limits, and redirect validation.
- [ ] The frontend never renders untrusted HTML (`dangerouslySetInnerHTML`, `innerHTML`, `eval`). Links
      built from scraped data allow only `http:` and `https:` schemes.
- [ ] New dependencies are pinned, actively maintained, and added to the correct requirements file:
      `backend/requirements.txt` for the API image, root `requirements.txt` for the collection stack.

Found a vulnerability? **Do not open a public issue.** Contact the maintainers privately with the
steps to reproduce it.

### Licence and ported code

TRINETRA is AGPL-3.0-only (see `LICENSE` and `NOTICE`). Contributions are accepted under the same licence.

When you port a file from [Orodruin](https://github.com/Dev-next-gen/orodruin) (epic #93):

- Copy it from the pinned commit in `NOTICE` (`a8ae009`), not from a later one, unless the PR updates the pin.
- Start the file with these two comment lines (in the file's comment syntax):

  ```text
  SPDX-License-Identifier: AGPL-3.0-only
  Ported from orodruin@a8ae009:<path in Orodruin>
  ```

- Add a line under `## Ported files` in `NOTICE`: `- <path in TRINETRA> <- <path in Orodruin>`.
- Run `PYTHONPATH=. python scripts/check_ported_headers.py`. It is also run by `tests/test_licensing.py`.
- Then bring the file up to this guide: the hardened HTTP client, authenticated endpoints, evidence and provenance,
  Alembic, and tests first.

## 7. Repository hygiene

Do **not** commit:

- databases (`*.db`, `*.sqlite`), crawl output (`*.jsonl`, `crawl.log`), `artifacts/` reports, or
  `test_output/`
- virtualenvs, `node_modules/`, `__pycache__/`, `.next/`, or build output
- large binaries or images. Put README screenshots in `docs/images/` and keep them small.
- generated or placeholder files without content (empty `demo.py` or `test.py` files)

If you add a new kind of generated file, add it to `.gitignore` in the same PR.

## 8. Documentation

- Update `README.md` when you change setup, configuration, endpoints, or ports.
- Update `PROJECT_STATE.md` when a layer milestone, schema, known issue, or test count changes. Only
  claim what you have verified.
- Add or update docstrings for any non-obvious service, adapter, or policy decision.

## 9. Pull requests

1. Push your branch and open a PR against **`dev`** (`gh pr create --base dev`). The PR template lists what to fill in.
   Only release and hotfix PRs target `main` (see §4).
2. Link the related issue (`Closes #123`) if there is one.
3. Describe what changed, why, how you tested it, and any risk or migration step.
4. Include screenshots for UI changes.
5. Keep the PR small enough to review in about 30 minutes. Split large work into stacked PRs.
6. Ask for a review on non-trivial changes. Approval is not enforced; the repository owner can merge when the PR is ready
   and its checks pass.
7. Address every review comment, either with a change or with a reply that explains why not.
8. Use **squash and merge** into `dev`, with a Conventional Commit title. Delete the branch after merging.
   Release PRs from `dev` to `main` use a merge commit instead (see §4).

## 10. Code style

- **Python:** 3.12, PEP 8, type hints on public functions, one statement per line. Do not chain
  statements with `;`. Use explicit imports, not `from module import *`.
- **TypeScript/React:** follow the ESLint config in `frontend/`. Use typed props, no `any` without a
  comment explaining it, and components under `frontend/components/<area>/`.
- **Errors:** never swallow exceptions with bare `except:`. Return clear HTTP errors (`4xx` for client
  problems), and log the cause without leaking secrets.
- Remove dead code instead of commenting it out.
