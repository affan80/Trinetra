<!-- Base branch must be `dev`. Only release and hotfix PRs target `main`. See CONTRIBUTING.md §4. -->

## Summary

<!-- What does this change do, and why? Link the issue: Closes #123 -->

## Type of change

- [ ] Bug fix
- [ ] Feature
- [ ] Security
- [ ] Refactor or cleanup
- [ ] Docs
- [ ] Build, CI, or Docker

## Layer(s) affected

- [ ] L1 Watchlists
- [ ] L2 Planning and jobs
- [ ] L3 Collection and evidence
- [ ] L4 Canonical records
- [ ] L5 Quality and dedup
- [ ] Frontend
- [ ] Ingestion (Scrapy)
- [ ] Infra

## How was this tested?

<!-- Commands you ran and their results. Bug fixes need a regression test. -->

- [ ] `PYTHONPATH=. python -m pytest -q` passes
- [ ] `cd frontend && npm run lint && npm run build` passes (if the frontend changed)
- [ ] New or changed endpoints have authorization tests (non-owner and VIEWER are refused)

## Checklist ([CONTRIBUTING.md](../CONTRIBUTING.md))

- [ ] This PR targets `dev` (or is a release/hotfix PR to `main`)
- [ ] Branch name and commits follow Conventional Commits
- [ ] No secrets, `.env` files, databases, crawl output, or large binaries are committed
- [ ] Ownership and role checks are in place for any data access
- [ ] Outbound HTTP uses the hardened SSRF-aware client
- [ ] Schema changes include an Alembic migration
- [ ] README and `PROJECT_STATE.md` are updated if behaviour, setup, or milestones changed

## Screenshots or notes

<!-- UI screenshots, migration steps, risks, follow-ups -->
