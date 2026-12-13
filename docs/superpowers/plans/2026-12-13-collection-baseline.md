# Collection baseline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the live source check refuse to report a network outage as a result, make all Scrapy spiders start under
Scrapy 2.16 (#89), and record a real baseline of the 221 registered sources.

**Architecture:** A pure `classify_run(rows)` decides the final report status in `scripts/audit_source_registry.py`;
`main()` returns an exit code. Each spider's `start_requests()` becomes `async def start()` with the same body. A new
test module runs each spider in a real `CrawlerProcess` subprocess against a local `http.server` on 127.0.0.1, the
pattern of `tests/scraper/test_telegram.py::test_spider_collects_in_a_real_scrapy_crawl`.

**Tech Stack:** Python 3.12, Scrapy 2.16 (pinned), pytest, stdlib `http.server`/`threading`/`subprocess`. No new
dependencies.

**Spec:** `docs/superpowers/specs/2026-12-13-collection-baseline-design.md`

## Global Constraints

- Branch `fix/89-collection-baseline` from `dev`; worktree `/Users/mohammadaffananas/Trinetra-worktrees/fix-89-collection-baseline`.
- Python: `PY=/Users/mohammadaffananas/Trinetra/.venv/bin/python` (the worktree has no venv); run from the worktree root.
- Baseline before any change: `$PY -m pytest -q -p no:cacheprovider` → `147 passed, 6 skipped`.
- Network-class errors: exactly `gaierror`, `ConnectError`, `ConnectTimeout`.
- Invalid rule: attempted ≥ 10 **and** network failures ≥ 90 % of attempted → `INVALID_NO_NETWORK`; else `COMPLETE`.
  "Attempted" excludes rows whose status starts with `SKIPPED` or equals `MISSING_URL`.
- `main()` exit code: 2 for `INVALID_NO_NETWORK`, 0 otherwise.
- Automated tests never reach the internet; only Task 4's baseline run does.
- No frontend or desktop changes. The 2026-09-24 report `artifacts/source_audit_live.json` is not modified.
- PR to `dev`: "Closes #89, refs #15".

## Review Focus

1. **Empty or tiny registry** (0 sources, or `--limit 3` all offline): must be `COMPLETE`, no division by zero — pinned in Task 1 (`below_minimum`, `empty`).
2. **Read timeouts and 5xx are site results, not an outage** (all `ReadTimeout`): must stay `COMPLETE` — pinned in Task 1.
3. **Empty URL frontier**: the frontier crawl must finish cleanly with 0 requests, not hang or error — pinned in Task 2.
4. **Page budget smaller than the start list** (`max_pages=1`, two start URLs): only one start URL is scheduled — pinned in Task 3.
5. **A crawl that hangs** (server never answers): the subprocess test fails at its 60 s timeout instead of blocking the suite — every Task 2/3 subprocess call uses `timeout=60`.

---

### Task 1: Validity guard in the live source check

**Files:**
- Modify: `scripts/audit_source_registry.py`
- Test: `tests/test_layer3.py` (next to `test_registry_audit_publishes_progress_without_network`)

**Interfaces:**
- Produces:
  - `NETWORK_ERRORS: frozenset[str] = frozenset({"gaierror", "ConnectError", "ConnectTimeout"})`
  - `classify_run(rows: list[dict]) -> tuple[str, int]` → `(status, network_failures)`; status is `"COMPLETE"` or `"INVALID_NO_NETWORK"`. A row is a network failure when `row["status"] == "FAILED"` and `row.get("error_type") in NETWORK_ERRORS`.
  - `run_audit(...)` unchanged signature; final report status comes from `classify_run`; `summary["network_failures"]` is present in every published report (also `RUNNING`).
  - `main(argv: list[str] | None = None) -> int`; module bottom becomes `raise SystemExit(main())`.

- [ ] **Step 1: Write the failing tests** (helper `rows(n, **fields)` builds `n` dicts `{"id": f"S{i}", "status": ..., ...}`):
  - `test_classify_all_dns_failures_is_invalid`: 221 × `{"status": "FAILED", "error_type": "gaierror"}` → `("INVALID_NO_NETWORK", 221)`.
  - `test_classify_ninety_five_percent_network_is_invalid`: 19 × `ConnectError` + 1 × `COLLECTED` → `("INVALID_NO_NETWORK", 19)`.
  - `test_classify_partial_outage_is_complete`: 10 × `ConnectTimeout` + 10 × `COLLECTED` → `("COMPLETE", 10)`.
  - `test_classify_site_errors_are_results`: 20 × `HTTP_404` → `("COMPLETE", 0)`; 20 × `{"status": "FAILED", "error_type": "ReadTimeout"}` → `("COMPLETE", 0)`.
  - `test_classify_below_minimum_is_complete`: 9 × `gaierror` → `("COMPLETE", 9)`; `[]` → `("COMPLETE", 0)`.
  - `test_classify_ignores_skipped_rows`: 10 × `gaierror` + 100 × `SKIPPED_DISABLED` + 5 × `MISSING_URL` → `("INVALID_NO_NETWORK", 10)`.
  - `test_run_audit_reports_invalid_when_offline`: monkeypatch `audit_source` to return a `gaierror` row; `run_audit` over 12 sources → `report["status"] == "INVALID_NO_NETWORK"`, `report["summary"]["network_failures"] == 12`, file content equals report.
  - `test_main_exit_codes`: write a 1-source manifest in `tmp_path`; monkeypatch `run_audit` to return `{"status": "INVALID_NO_NETWORK", "summary": {}}` → `main(["--manifest", m, "--output", o]) == 2`; with `"COMPLETE"` → `0`.
- [ ] **Step 2: Run** `$PY -m pytest tests/test_layer3.py -q -p no:cacheprovider`. Expected: the new tests FAIL (`AttributeError: ... has no attribute 'classify_run'` / `main` takes no args); the existing ones pass.
- [ ] **Step 3: Implement** `NETWORK_ERRORS`, `classify_run`, the `network_failures` summary field, the final `publish(classify_run(completed)[0])`, and `main(argv) -> int` (parse `argv`, return 2 or 0).
- [ ] **Step 4: Run** the same command → all pass; then the full suite `$PY -m pytest -q -p no:cacheprovider` → `155 passed, 6 skipped`.
- [ ] **Step 5: Commit** `fix(audit): mark a run with no network as INVALID_NO_NETWORK, not COMPLETE (#89)` with `scripts/audit_source_registry.py tests/test_layer3.py`.

### Task 2: Frontier spider starts under Scrapy 2.16

**Files:**
- Create: `tests/scraper/test_spider_start.py`
- Modify: `services/ingestion/crawlers/spiders/frontier_spider.py:48`

**Interfaces:**
- Consumes: `FakeFrontier` from `tests/scraper/test_scrapers.py` (has `candidates`, `dead_letters`, `dequeue_many`, `move_to_dead_letter`); `UrlCandidate`, `SourcePolicy(allow_domains=[...])`.
- Produces (reused by Task 3), in `tests/scraper/test_spider_start.py`:
  - pytest fixture `site` → object with `.port: int` and `.requested: list[str]` (paths served, `/robots.txt` excluded). Serves from a dict `PAGES: dict[str, str]` (path → HTML); unknown paths → 404 (so robots.txt is "no rules"). Runs `ThreadingHTTPServer(("127.0.0.1", 0), ...)` in a daemon thread; shut down after the test.
  - `run_crawl(script: str, port: int) -> dict`: runs `[sys.executable, "-c", script]` with `cwd=ROOT`, `env` with `SITE_PORT=<port>`, `timeout=60`; asserts return code 0 (showing the stderr tail); returns the JSON on the last stdout line.

- [ ] **Step 1: Write the failing test** `test_frontier_spider_dequeues_and_dead_letters_in_a_real_crawl`. The crawl script subclasses nothing; it builds `FakeFrontier([valid, rejected])` where `valid` = `UrlCandidate(url=f"http://127.0.0.1:{port}/news/story", discovered_from="test", source_type="news").to_dict()` and `rejected` is the same with `http://blocked.example/x`; `source_policy=SourcePolicy(allow_domains=[f"127.0.0.1:{port}"])`; passes both through `process.crawl(crawler, frontier=..., source_policy=...)` with settings `{"LOG_LEVEL": "ERROR", "TELNETCONSOLE_ENABLED": False, "DOWNLOAD_DELAY": 0}`; prints `{"dead_letters": [reasons], "items": count}`. `PAGES["/news/story"]` is an article with two paragraphs of ≥ 60 characters inside `<article>` and an `og:title`.
  - Assert: `site.requested == ["/news/story"]`, `report["dead_letters"] == ["source_policy_rejected"]`, `report["items"] == 1`.
  - Second test `test_frontier_spider_with_empty_queue_finishes_cleanly`: `FakeFrontier([])` → return code 0, `site.requested == []`, `report == {"dead_letters": [], "items": 0}`.
- [ ] **Step 2: Run** `$PY -m pytest tests/scraper/test_spider_start.py -q -p no:cacheprovider`. Expected: the first test FAILS with `site.requested == []` and `dead_letters == []` (the #89 symptom: `start_requests` never ran). The empty-queue test passes already; that is expected.
- [ ] **Step 3: Implement**: rename `start_requests(self)` to `async def start(self)` in `frontier_spider.py`, body unchanged (`return` with no value in an async generator is fine).
- [ ] **Step 4: Run** the same command → both pass; full suite → `157 passed, 6 skipped`.
- [ ] **Step 5: Commit** `fix(crawlers): frontier spider starts under Scrapy 2.16 (#89)`.

### Task 3: News, blog and image spiders start under Scrapy 2.16

**Files:**
- Modify: `tests/scraper/test_spider_start.py`; `services/ingestion/crawlers/spiders/news_spider.py:76`, `blog_spider.py:89`, `image_spider.py:52`

**Interfaces:**
- Consumes: `site`, `run_crawl` (Task 2). Spider kwargs as their `__init__` takes them (`urls` comma-separated, `domains`, `max_pages`); pass `domains="127.0.0.1"` where the spider accepts it.
- Each crawl script subclasses the spider (`name = "<x>_probe"`) to record what ran and prints `{"scheduled": spider.scheduled_pages, ...}` read from the crawler's spider after `process.start()`.

- [ ] **Step 1: Write the failing tests.** Pages: `/` has no links; `/world/story-one` is an article page (two ≥ 60-char paragraphs in `<article>`).
  - `test_news_spider_counts_start_urls_and_routes_articles`: urls `/` and `/world/story-one`, `max_pages=5`; the subclass overrides `parse_article` to append `urlparse(response.url).path` to a list, then `yield from super().parse_article(response)`. Assert `scheduled == 2` and `article_parsed == ["/world/story-one"]`.
  - `test_news_spider_start_respects_page_budget`: same two urls, `max_pages=1` → `scheduled == 1` and `len(site.requested) == 1`.
  - `test_blog_spider_counts_start_urls`: urls `/` and `/world/story-one`, `max_pages=5` → `scheduled == 2`.
  - `test_image_spider_counts_start_urls`: url `/`, `max_pages=5` → `scheduled == 1`.
  - `test_no_spider_defines_start_requests`: for each `*.py` in `services/ingestion/crawlers/spiders/`, parse with `ast` and assert no `FunctionDef`/`AsyncFunctionDef` named `start_requests`.
- [ ] **Step 2: Run** the module. Expected FAIL: `scheduled == 0` for news/blogs/images, `article_parsed == []`, the budget test sees 2 requests, and the `ast` test lists the three files.
- [ ] **Step 3: Implement**: rename each `start_requests(self)` to `async def start(self)`, bodies unchanged.
- [ ] **Step 4: Run** the module → all pass; full suite → `162 passed, 6 skipped`.
- [ ] **Step 5: Commit** `fix(crawlers): news, blog and image spiders start under Scrapy 2.16 (#89)`.

### Task 4: Baseline run, docs and PR

**Files:**
- Create: `artifacts/source_audit_2026-12-13.json` (the run's output)
- Modify: `PROJECT_STATE.md` (collection status: how to run the check, what `INVALID_NO_NETWORK` and exit code 2 mean, the baseline numbers); add this plan.

- [ ] **Step 1: Check the network first**: `curl -sS -o /dev/null -w '%{http_code}' -m 8 https://www.aljazeera.com/` → `200`.
- [ ] **Step 2: Run** `$PY -m scripts.audit_source_registry --rss --workers 8 --output artifacts/source_audit_2026-12-13.json --object-root /private/tmp/claude-501/s/887857017865/scratchpad/registry-evidence`. Expected: exit 0 and `"status": "COMPLETE"`. If it exits 2, stop: the network is down; do not commit the report.
- [ ] **Step 3: Summarise** from the report: counts per status; `FAILED` grouped by `error_type`; `HTTP_*` codes; the sources with collected RSS feeds and their entry counts. Put the summary table in `PROJECT_STATE.md` and the PR body.
- [ ] **Step 4: Verify**: full suite `162 passed, 6 skipped`; `git diff --stat dev` touches only the files named in Tasks 1–4.
- [ ] **Step 5: Commit** `docs(collection): baseline source check of 2026-12-13 (#89)`, push the branch, open the PR to `dev` with "Closes #89, refs #15", the test evidence (red then green per task) and the baseline summary.
