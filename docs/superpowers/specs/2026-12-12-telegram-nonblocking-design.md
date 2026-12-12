# Telegram spider: non-blocking collection and bounded FloodWait (design)

- **Issue:** #76 (epic #15). Risk **R-28** from the #25 inventory.
- **Size:** small change, so this is the short design.
- **Approach chosen by the maintainer:** A, which fixes the existing spider in place.

## Intent

Telegram collection must not freeze the Scrapy crawler. A Telegram FloodWait (a rate-limit pause) is recorded as a
bounded failure, not slept through. Telethon session files, which hold a logged-in account's authorization key, can
never be committed.

## Constraints and findings

- `telegram_scraper.py` uses `telethon.sync.TelegramClient` and `time.sleep(error.seconds)`, both called from the
  spider's `parse` callback. Both block the reactor.
- Scrapy 2.16's default reactor is `AsyncioSelectorReactor`, and the project doesn't override it. An `async def`
  callback can therefore await Telethon's asyncio client directly, with no extra worker and no new dependency.
- Telethon sleeps by itself on a FloodWait shorter than `flood_sleep_threshold`, which is currently 60 s. That still
  stalls collection, so the threshold must be **0** for the error to reach our code.
- Nothing runs this spider in Compose, `run_tests.sh` or the backend. Its only test is an import smoke test.

## Approaches

| Approach | Trade-off | Decision |
|---|---|---|
| **A. Fix in place:** async Telethon inside an async Scrapy callback | Small and testable, closes #76. Output still doesn't reach the backend evidence store. | **Chosen** |
| B. Backend Telegram adapter next to RSS | The long-term home, with policy and evidence preservation. Several times larger, and overlaps #68. | Deferred to #68 |
| C. Separate async worker process outside Scrapy | A new process and queue, for no gain over A, since the reactor is already asyncio | Rejected |

## Design

1. **`TelegramScraper`**
   - Uses `telethon.TelegramClient` (async) with `flood_sleep_threshold=0`.
   - `scrape_channels(...)` becomes an **async generator**.
   - The client is injectable (`client=`), so tests can use a fake.
2. **FloodWait is bounded.**
   - The scraper never sleeps.
   - It records a failure: `{"channel", "reason": "flood_wait", "retry_after_seconds"}` in `scraper.failures`.
   - It **stops the whole run**, marking the remaining channels `skipped_after_flood_wait`. A FloodWait applies to the
     whole account, so calling Telegram again would only repeat it. *(My call.)*
   - Nothing is retried within the run. The next scheduled run is the retry.
3. **Unauthorized session** *(added during planning)*. The scraper only connects and checks `is_user_authorized()`.
   If the session isn't logged in, it records `not_authorized` for every channel and stops. It never prompts for a
   phone number, which would block a crawl forever.
4. **Other errors.** A private or invalid channel is recorded as `{"reason": "unavailable"}`, and collection continues
   with the next channel, as today, but no longer silently.
5. **Spider.** `parse` becomes `async def` and yields items from the async generator. Every failure is logged as a
   warning and counted in Scrapy stats as `telegram/failures/<reason>`.
6. **`.gitignore`.** Add `*.session` and `*.session-journal`.

## Tests (written first)

In `tests/scraper/test_telegram.py`, with a fake async client and no network:

- A FloodWait records one bounded failure, never calls `time.sleep` or `asyncio.sleep`, and skips the remaining
  channels.
- **A FloodWait doesn't block other work:** a concurrent asyncio task keeps making progress while the spider handles one.
- Messages from healthy channels are still yielded, with the same item fields as before.
- An unavailable channel is recorded, and the next channel is still collected.
- No `telethon.sync` import or `time.sleep` remains in the scraper or the spider.
- `git check-ignore` matches `x.session` and `x.session-journal`.

## Non-goals

- Moving Telegram into the backend (#68).
- Scheduling or deduplication.
- Changing item fields or the channel allowlist.
