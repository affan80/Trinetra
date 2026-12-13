# Collection baseline: a trustworthy live source check and working Scrapy spiders — design

- **Issues:** #89 (spiders never start), epic #15. Piece 1 of 4 in the collection work (1 baseline, 2 news sources,
  3 Reddit through the official API, 4 other authorised social sources).
- **Date:** 2026-12-13
- **Approach chosen by the product owner:** A — fix first and measure the real state, then add sources, on the
  current pipeline.
- **Focus (product owner):** backend only; no frontend or desktop-app work; test-first with integration tests.

## Intent

The product owner wants Trinetra to collect real, fresh items from news, Reddit and every other source it is allowed
to use, and to see per source whether collection works. Today nobody knows which of the 221 registered sources work:

- The last live source check (`artifacts/source_audit_live.json`, 2026-09-24) reported `COMPLETE` with 0 collected
  and 221 failed — every failure was `gaierror` (DNS lookup failed). The machine had no name resolution; the run says
  nothing about the sources, yet it was reported as a complete result.
- Four Scrapy spiders (`frontier`, `news`, `blogs`, `images`) still define only `start_requests()`, which Scrapy 2.16
  never calls (#89). `frontier` collects nothing; the others skip their page budget and callback selection for start
  URLs. Existing tests call spider methods directly, so no test noticed.

Piece 1 produces a baseline that later pieces are measured against.

## Goals

1. The live source check cannot report a network outage as a complete result.
2. Every spider's own start logic runs under Scrapy 2.16, proven by a real crawl per spider.
3. A fresh live check over all 221 sources, and a summary of which work, which are blocked, moved or dead, and how
   many expose RSS.

## Non-goals

- Adding sources (Piece 2), Reddit (Piece 3), other social sources (Piece 4).
- Fixing or disabling broken sources: decided from the baseline's results, in a later change.
- The shared collector design (#67), scheduler and source health (#69), frontend views.

## Anti-goals

- Bypassing robots.txt, CAPTCHA, paywalls or platform terms (#68 rule).
- Tests that reach the internet. All automated tests are offline; only the baseline run (Goal 3) is live.
- Overwriting the 2026-09-24 report: it stays as recorded.

## Approaches considered

| | Approach | Trade-off | Outcome |
|---|---|---|---|
| **A** | **Fix and measure first on the current pipeline, then add sources** | Real data within days; some code moves again when #67 lands | **Chosen** |
| B | Build the shared collector design (#67/#68) first | Cleanest structure; nothing collects for weeks, still no idea which sources work | Not chosen |
| C | Switch on the existing Reddit/news code as is | Fastest; breaks Reddit's terms (unauthenticated `www.reddit.com/*.json`) and ignores #89 | Rejected |

## Design

### 1. Validity guard in the live source check (`scripts/audit_source_registry.py`)

- After all sources are checked, `run_audit` classifies the run. **Network-class errors:** `gaierror`,
  `ConnectError`, `ConnectTimeout` (the name-resolution and connection subset of the existing `RETRYABLE_ERRORS`).
- **Rule (my call):** if at least 10 sources were attempted (not skipped or missing a URL) and **≥ 90 %** of them
  failed with a network-class error, the report's `status` is `INVALID_NO_NETWORK` instead of `COMPLETE`, and the
  summary carries `network_failures`. A partial outage below 90 % stays `COMPLETE`, with `network_failures` visible.
- `main()` exits with code 2 when the status is `INVALID_NO_NETWORK`, so a person or CI cannot mistake it for a result.
- The interim `RUNNING` reports are unchanged.

### 2. Spider start fix (#89, as the issue specifies)

- In `frontier_spider.py`, `news_spider.py`, `blog_spider.py`, `image_spider.py`: rename `start_requests()` to
  `async def start()`, keeping each body (yield the same requests). This is the pattern `telegram_spider.py` uses
  since #76.
- No other behaviour change.

### 3. Baseline run

- Run `python -m scripts.audit_source_registry` with RSS discovery on, writing
  `artifacts/source_audit_2026-12-13.json` (the dated name is my call; the old file stays).
- The run already respects robots.txt and the source policy; it sends one bounded request per source plus robots.txt
  and RSS discovery.
- Summarise for the product owner: counts by status, the failures grouped by cause, the sources with RSS.

## Test plan

Pyramid: many fast unit tests for the classification logic, one real-crawl integration test per spider, one live run
that is evidence, not a test.

| Area | Type | Test cases | Offline? |
|---|---|---|---|
| Validity guard | Unit (`tests/test_layer3.py`, beside the existing `run_audit` test) | 221 rows all `gaierror` → `INVALID_NO_NETWORK`; 95 % network failures + 5 % collected → `INVALID_NO_NETWORK`; 50 % network failures → `COMPLETE` with `network_failures` counted; all `HTTP_404` → `COMPLETE` (site errors are real results); 5 attempted all network → `COMPLETE` (below the minimum); skipped and missing-URL rows do not count as attempted | Yes (fake `audit_source`) |
| Exit code | Unit | `main()` with a fake run returning `INVALID_NO_NETWORK` exits 2; `COMPLETE` exits 0 | Yes |
| `frontier` start | Integration: real `CrawlerProcess` in a subprocess, like `test_spider_collects_in_a_real_scrapy_crawl` | A fake frontier holds one valid candidate pointing at a local HTTP server and one policy-rejected candidate: the valid one is requested and yields an item; the rejected one is dead-lettered | Yes (local `http.server` on 127.0.0.1) |
| `news` start | Integration (real crawl) | `scheduled_pages` counts the start URLs; an article start URL reaches `parse_article` | Yes |
| `blogs` start | Integration (real crawl) | `scheduled_pages` counts the start URLs | Yes |
| `images` start | Integration (real crawl) | `scheduled_pages` counts the start URLs | Yes |
| No `start_requests` left | Static unit | No spider class under `services/ingestion/crawlers/spiders/` defines `start_requests` | Yes |
| Regression | Full suites | `.venv/bin/python -m pytest -q` (root `tests/` and `backend/tests/`) green before and after | Yes |
| Baseline | Live run (evidence) | Report status `COMPLETE`; summary recorded in the PR | No (internet) |

**TDD order:** each integration test is written first and must fail on `dev` for the #89 reason (start logic did not
run), shown in its failure output; then the rename makes it pass. The guard's unit tests fail first because the
status is `COMPLETE`.

**Coverage target:** every branch of the guard rule; one real crawl per spider. Not covered: real third-party sites in
automated tests (anti-goal).

**Known gap left for later:** spider behaviour against real sites (redirects, robots, rate limits) is only seen in the
live run; contract tests per source belong to #68.

## Constraints

- Scrapy 2.16 (pinned in `requirements.txt`), Python 3.12 `.venv`. No new dependencies.
- Branch `fix/89-collection-baseline` from `dev`; one PR to `dev` that says "Closes #89, refs #15".
- Docs updated in the same PR: `PROJECT_STATE.md` / operator notes on how to run the check and read
  `INVALID_NO_NETWORK`.

## Left to the builder

The local test server's page layout; how the fake frontier is injected into the real crawl (settings or a module
patched in the subprocess script); the exact field names inside the summary beyond `network_failures`.
