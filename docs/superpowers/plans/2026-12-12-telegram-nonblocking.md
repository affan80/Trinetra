# Telegram Non-blocking Collection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Telegram spider never blocks the Scrapy reactor. FloodWaits and other channel errors are recorded as
bounded failures, and Telethon session files are gitignored.

**Architecture:** `TelegramScraper` becomes an async generator over Telethon's asyncio client, which is injectable
for tests. `TelegramSpider.parse` becomes an `async def` callback on Scrapy's default asyncio reactor. Failures are
collected in `scraper.failures`, then logged and counted in Scrapy stats by the spider.

**Tech Stack:** Python 3.12, Scrapy 2.16 (default `AsyncioSelectorReactor`), Telethon 1.36, pytest. No new
dependencies.

**Spec:** `docs/superpowers/specs/2026-12-12-telegram-nonblocking-design.md`

## Global Constraints

- No `telethon.sync`, `time.sleep` or `asyncio.sleep` in `telegram_scraper.py` or `telegram_spider.py`.
- Telethon `flood_sleep_threshold=0`.
- A FloodWait **stops the whole run**. Remaining channels are recorded as `skipped_after_flood_wait`, and nothing is
  retried within the run.
- The failure record shape is exactly `{"channel": str, "reason": str, "retry_after_seconds": int | None}`.
- Reasons: `flood_wait`, `skipped_after_flood_wait`, `unavailable`, `not_authorized`.
- Stats key: `telegram/failures/<reason>`.
- Item fields and the channel allowlist are unchanged.
- Test with a fake client. No network.

## Review Focus

1. **An unauthorized session.** Telethon's `start()` prompts for a phone number on stdin, which blocks forever in a
   crawl. Expected: connect only, check `is_user_authorized()`, and if that's false, record `not_authorized` for every
   channel and stop without prompting. Tested in Task 2.
2. **A FloodWait on the first channel.** Expected: nothing yielded, one `flood_wait` record, and every other channel
   `skipped_after_flood_wait`. Tested in Task 2.
3. **A FloodWait partway through a channel**, after some messages were yielded. Expected: the yielded items are kept;
   the record and skips are as in 2. Tested in Task 2.
4. **The client always disconnects**, even after an error. Tested in Task 2.
5. **Messages older than `days_back`** are still filtered out, as before. Tested in Task 2.

---

### Task 1: Gitignore Telethon session files

**Files:**
- Modify: `.gitignore` (append a "Telethon sessions" block)
- Test: `tests/scraper/test_telegram.py` (new)

- [ ] **Step 1: Write the failing test** `test_telethon_session_files_are_gitignored`. It runs
  `git check-ignore -q x.session` and `git check-ignore -q sub/x.session-journal` from the repository root, and asserts
  the return code is 0 for both.
- [ ] **Step 2: Run it.** `.venv/bin/python -m pytest tests/scraper/test_telegram.py -q` should FAIL with return code 1.
- [ ] **Step 3: Implement.** Add `*.session` and `*.session-journal` to `.gitignore`.
- [ ] **Step 4: Run it.** It should PASS.
- [ ] **Step 5: Commit** `chore: gitignore Telethon session files (#76)`.

### Task 2: Async `TelegramScraper` with bounded failures

**Files:**
- Modify: `services/ingestion/scraper/surfaceweb/telegram_scraper.py`
- Test: `tests/scraper/test_telegram.py`

**Interfaces:**
- Produces:
  - `TelegramScraper(api_id, api_hash, session_name="telegram_session", client=None)`. When `client` is None, it builds
    `telethon.TelegramClient(session_name, int(api_id), api_hash, flood_sleep_threshold=0)`.
  - `scraper.failures: list[dict]`
  - `async def scrape_channels(self, channels, limit=50, days_back=7) -> AsyncIterator[dict]`, yielding the same dicts
    `parse_message` builds today.
- The client protocol the scraper uses, and the fake implements:
  - `async connect()`
  - `async is_user_authorized() -> bool`
  - `async get_entity(channel)`
  - `iter_messages(entity, limit=...)`, an async iterator
  - `async disconnect()`

- [ ] **Step 1: Write the failing tests.** They use a `FakeClient`. It is configured per channel with a list of
  messages, or with an exception to raise from `get_entity`, or with an exception to raise after N messages. It
  records `disconnect` calls. Use a `SimpleNamespace` message with `id`, `message`, `date` (UTC), `media=None` and so
  on. Drive the async generator with `asyncio.run`. The tests:
  - `test_collects_messages_from_healthy_channels`: 2 channels × 2 recent messages give 4 dicts, with `url`
    `https://t.me/<user>/<id>`, `platform == "telegram"`, and `failures == []`.
  - `test_flood_wait_is_recorded_once_and_stops_the_run`: the first channel raises `FloodWaitError(None, capture=120)`.
    Expect no items, and `failures == [{"channel": "a", "reason": "flood_wait", "retry_after_seconds": 120},
    {"channel": "b", "reason": "skipped_after_flood_wait", "retry_after_seconds": None}]`.
  - `test_flood_wait_mid_channel_keeps_collected_items`: 1 message, then a FloodWait. Expect 1 item and the same
    failures shape.
  - `test_flood_wait_never_sleeps`: monkeypatch `time.sleep` and `asyncio.sleep` to raise `AssertionError`. Use the
    same scenario as the flood-wait test; it must complete.
  - `test_unavailable_channel_is_recorded_and_next_channel_collected`: `ChannelPrivateError(None)` on `a`. Expect the
    items from `b`, and the failure `{"channel": "a", "reason": "unavailable", "retry_after_seconds": None}`.
  - `test_unauthorized_session_never_prompts`: `is_user_authorized` returns False. Expect no items, and
    `not_authorized` recorded for each channel. Monkeypatch `builtins.input` to raise.
  - `test_old_messages_are_filtered`: a message older than `days_back` is not yielded.
  - `test_client_disconnects_after_errors`: after the flood-wait scenario, `disconnect` was called once.
- [ ] **Step 2: Run them.** They should FAIL, because `scrape_channels` is synchronous and the constructor has no
  `client` argument.
- [ ] **Step 3: Implement.**
  - Replace the `telethon.sync` import with `from telethon import TelegramClient`.
  - Use `connect`, then `is_user_authorized`, inside `try`/`finally: await disconnect()`.
  - On `FloodWaitError`, record its `seconds` and then the skipped channels, and return.
  - On `ChannelPrivateError`, `UsernameInvalidError` or `ValueError`, record `unavailable` and continue.
  - Remove `max_flood_wait` and `import time`. Keep `parse_message` and the helpers unchanged.
- [ ] **Step 4: Run them.** All should PASS.
- [ ] **Step 5: Commit** `fix(telegram): async scraper with bounded FloodWait handling (#76)`.

### Task 3: Async spider callback, stats, and no blocking calls

**Files:**
- Modify: `services/ingestion/crawlers/spiders/telegram_spider.py`
- Modify: `docs/architecture/inventory/2026-12-12-repository-baseline.md` (mark R-28 fixed in both rows)
- Modify: `docs/superpowers/specs/2026-12-12-telegram-nonblocking-design.md` (add the `not_authorized` reason)
- Test: `tests/scraper/test_telegram.py`

**Interfaces:**
- Consumes: Task 2's `TelegramScraper(..., client=...)`, `scrape_channels` and `failures`.
- Produces:
  - `TelegramSpider._make_scraper(self) -> TelegramScraper`, which tests override.
  - `async def parse(self, response)`, an async generator of `NewsItem`.
  - Stats: `self.crawler.stats.inc_value(f"telegram/failures/{reason}")` when a crawler is attached.

- [ ] **Step 1: Write the failing tests.** Build the spider with
  `monkeypatch.setenv("TELEGRAM_API_ID", "1")`, `TELEGRAM_API_HASH` and `TELEGRAM_CHANNELS="a,b"`, and point
  `_make_scraper` at a fake-backed scraper.
  - `test_parse_is_an_async_generator`: `inspect.isasyncgenfunction(TelegramSpider.parse)`.
  - `test_flood_wait_does_not_block_other_work`:
    - The fake's `get_entity` for `a` awaits an `asyncio.Event` and then raises `FloodWaitError(None, capture=300)`.
    - Run `parse` concurrently with a ticker task that increments a counter 5 times with `await asyncio.sleep(0)` and
      then sets the event.
    - Assert the ticker reached 5 before `parse` finished, `parse` yielded no items, and the whole thing finished in
      under 1 s.
  - `test_spider_items_keep_their_fields`: one message gives a `NewsItem` with `source_type == "telegram"` and with
    `metadata["message_id"]` set.
  - `test_failures_are_counted_in_stats`: attach a `SimpleNamespace(stats=StatsCollector-like)` crawler. After the
    flood-wait scenario, `telegram/failures/flood_wait == 1` and `telegram/failures/skipped_after_flood_wait == 1`.
  - `test_no_blocking_calls_remain`: read both source files and assert that `telethon.sync`, `time.sleep` and
    `asyncio.sleep(` are absent.
- [ ] **Step 2: Run them.** They should FAIL, because `parse` is synchronous.
- [ ] **Step 3: Implement.**
  - `parse` becomes `async def`: `async for data in scraper.scrape_channels(...): yield self.build_item(data)`.
  - After the loop, for each failure, `self.logger.warning(...)` and increment the stat.
  - `_make_scraper` builds `TelegramScraper(api_id, api_hash, session_name)`.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest tests/scraper/test_telegram.py tests/smoke -q`. Everything should
  PASS. Then run the full `.venv/bin/python -m pytest -q`, which should pass, with 80 + the new tests.
- [ ] **Step 5: Docs.**
  - In R-28's tracking column, write `#76: **fixed**`. Note "fixed in #76" in the spiders row.
  - Add `not_authorized` to the spec's design §2.
- [ ] **Step 6: Commit** `fix(telegram): non-blocking async spider callback with failure stats (#76)`.
