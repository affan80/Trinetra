"""Tests for issue #76 (R-28): non-blocking Telegram collection with bounded failures. No network."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_telethon_session_files_are_gitignored():
    for path in ("x.session", "sub/x.session-journal"):
        result = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
        assert result.returncode == 0, f"{path} is not gitignored"


# --- fake Telethon client ----------------------------------------------------------------------

import asyncio
import builtins
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from telethon.errors import ChannelPrivateError, FloodWaitError

from services.ingestion.scraper.surfaceweb.telegram_scraper import TelegramScraper


def message(message_id, text="hello", age_days=0):
    return SimpleNamespace(id=message_id, message=text, date=datetime.now(timezone.utc) - timedelta(days=age_days),
                           media=None, views=3, forwards=1, replies=None, reactions=None)


class FakeClient:
    """Implements only the Telethon calls the scraper uses. `channels` maps a channel name to a dict with
    `messages` (list), optional `error` (raised by get_entity), optional `error_after` ((n, exc): raise after n
    messages) and optional `gate` (an asyncio.Event awaited in get_entity)."""

    def __init__(self, channels, authorized=True):
        self.channels = channels
        self.authorized = authorized
        self.connected = 0
        self.disconnected = 0

    async def connect(self):
        self.connected += 1

    async def is_user_authorized(self):
        return self.authorized

    async def get_entity(self, channel):
        config = self.channels[channel]
        if config.get("gate"):
            await config["gate"].wait()
        if config.get("error"):
            raise config["error"]
        return SimpleNamespace(id=hash(channel) % 1000, title=f"Title {channel}", username=channel)

    async def iter_messages(self, entity, limit=None):
        config = self.channels[entity.username]
        stop_after, error = config.get("error_after", (None, None))
        for index, item in enumerate(config.get("messages", [])[:limit]):
            if stop_after is not None and index == stop_after:
                raise error
            yield item
        if stop_after is not None and stop_after >= len(config.get("messages", [])):
            raise error

    async def disconnect(self):
        self.disconnected += 1


def collect(scraper, channels, **kwargs):
    async def run():
        return [item async for item in scraper.scrape_channels(channels, **kwargs)]
    return asyncio.run(run())


def make(channels, authorized=True):
    client = FakeClient(channels, authorized)
    return TelegramScraper(api_id="1", api_hash="hash", client=client), client


def flood(seconds):
    return FloodWaitError(None, capture=seconds)


FLOOD_FAILURES = [
    {"channel": "a", "reason": "flood_wait", "retry_after_seconds": 120},
    {"channel": "b", "reason": "skipped_after_flood_wait", "retry_after_seconds": None},
]


# --- scraper -----------------------------------------------------------------------------------

def test_collects_messages_from_healthy_channels():
    scraper, _ = make({"a": {"messages": [message(1), message(2)]}, "b": {"messages": [message(3), message(4)]}})
    items = collect(scraper, ["a", "b"])
    assert [item["message_id"] for item in items] == [1, 2, 3, 4]
    assert items[0]["url"] == "https://t.me/a/1"
    assert items[0]["platform"] == "telegram"
    assert scraper.failures == []


def test_flood_wait_is_recorded_once_and_stops_the_run():
    scraper, _ = make({"a": {"error": flood(120)}, "b": {"messages": [message(1)]}})
    assert collect(scraper, ["a", "b"]) == []
    assert scraper.failures == FLOOD_FAILURES


def test_flood_wait_mid_channel_keeps_collected_items():
    scraper, _ = make({"a": {"messages": [message(1), message(2)], "error_after": (1, flood(120))},
                       "b": {"messages": [message(3)]}})
    items = collect(scraper, ["a", "b"])
    assert [item["message_id"] for item in items] == [1]
    assert scraper.failures == FLOOD_FAILURES


def test_flood_wait_never_sleeps(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("must not sleep on FloodWait")
    monkeypatch.setattr(time, "sleep", forbidden)
    monkeypatch.setattr(asyncio, "sleep", forbidden)
    scraper, _ = make({"a": {"error": flood(120)}, "b": {"messages": [message(1)]}})
    collect(scraper, ["a", "b"])
    assert scraper.failures == FLOOD_FAILURES


def test_unavailable_channel_is_recorded_and_next_channel_collected():
    scraper, _ = make({"a": {"error": ChannelPrivateError(None)}, "b": {"messages": [message(5)]}})
    items = collect(scraper, ["a", "b"])
    assert [item["message_id"] for item in items] == [5]
    assert scraper.failures == [{"channel": "a", "reason": "unavailable", "retry_after_seconds": None}]


def test_unauthorized_session_never_prompts(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("must not prompt for login")
    monkeypatch.setattr(builtins, "input", forbidden)
    scraper, client = make({"a": {"messages": [message(1)]}, "b": {"messages": [message(2)]}}, authorized=False)
    assert collect(scraper, ["a", "b"]) == []
    assert scraper.failures == [
        {"channel": "a", "reason": "not_authorized", "retry_after_seconds": None},
        {"channel": "b", "reason": "not_authorized", "retry_after_seconds": None},
    ]
    assert client.disconnected == 1


def test_old_messages_are_filtered():
    scraper, _ = make({"a": {"messages": [message(1), message(2, age_days=30)]}})
    assert [item["message_id"] for item in collect(scraper, ["a"], days_back=7)] == [1]


def test_client_disconnects_after_errors():
    scraper, client = make({"a": {"error": flood(120)}, "b": {"messages": []}})
    collect(scraper, ["a", "b"])
    assert client.connected == 1
    assert client.disconnected == 1


def test_real_client_does_not_auto_sleep_on_flood_wait():
    # Telethon needs a running loop at construction; the spider builds the scraper inside its async callback.
    async def build():
        return TelegramScraper(api_id="1", api_hash="hash", session_name=":memory:")
    assert asyncio.run(build()).client.flood_sleep_threshold == 0


# --- spider ------------------------------------------------------------------------------------

import inspect

from services.ingestion.crawlers.spiders.telegram_spider import TelegramSpider


class FakeStats:
    def __init__(self):
        self.values = {}

    def inc_value(self, key, count=1, start=0):
        self.values[key] = self.values.get(key, start) + count


def make_spider(monkeypatch, channels):
    monkeypatch.setenv("TELEGRAM_API_ID", "1")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash")
    monkeypatch.setenv("TELEGRAM_CHANNELS", "a,b")
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHANNELS", "a,b")
    spider = TelegramSpider()
    client = FakeClient(channels)
    spider._make_scraper = lambda: TelegramScraper(api_id="1", api_hash="hash", client=client)
    return spider


async def drain(spider):
    return [item async for item in spider.parse(response=None)]


def test_parse_is_an_async_generator():
    assert inspect.isasyncgenfunction(TelegramSpider.parse)


def test_flood_wait_does_not_block_other_work(monkeypatch):
    async def scenario():
        gate = asyncio.Event()
        spider = make_spider(monkeypatch, {"a": {"gate": gate, "error": flood(300)}, "b": {"messages": [message(1)]}})
        ticks = []

        async def ticker():
            for _ in range(5):
                ticks.append(len(ticks))
                await asyncio.sleep(0)
            gate.set()

        started = time.monotonic()
        items, _ = await asyncio.wait_for(asyncio.gather(drain(spider), ticker()), timeout=1)
        return items, ticks, time.monotonic() - started

    items, ticks, elapsed = asyncio.run(scenario())
    assert len(ticks) == 5, "other work must keep running while Telegram is handled"
    assert items == []
    assert elapsed < 1


def test_spider_items_keep_their_fields(monkeypatch):
    spider = make_spider(monkeypatch, {"a": {"messages": [message(7)]}, "b": {"messages": []}})
    [item] = asyncio.run(drain(spider))
    assert item["source_type"] == "telegram"
    assert item["url"] == "https://t.me/a/7"
    assert item["metadata"]["message_id"] == 7


def test_failures_are_counted_in_stats(monkeypatch):
    spider = make_spider(monkeypatch, {"a": {"error": flood(120)}, "b": {"messages": [message(1)]}})
    spider.crawler = SimpleNamespace(stats=FakeStats())
    asyncio.run(drain(spider))
    assert spider.crawler.stats.values == {"telegram/failures/flood_wait": 1,
                                           "telegram/failures/skipped_after_flood_wait": 1}


def test_no_blocking_calls_remain():
    for path in ("services/ingestion/scraper/surfaceweb/telegram_scraper.py",
                 "services/ingestion/crawlers/spiders/telegram_spider.py"):
        source = (ROOT / path).read_text(encoding="utf-8")
        for banned in ("telethon.sync", "time.sleep", "asyncio.sleep("):
            assert banned not in source, f"{banned} in {path}"


# --- real Scrapy crawl (review finding: Scrapy 2.16 never calls start_requests) ---------------

import json
import subprocess
import sys

CRAWL_SCRIPT = r'''
import json, os
os.environ.update(TELEGRAM_API_ID="1", TELEGRAM_API_HASH="hash", TELEGRAM_CHANNELS="a,b", TELEGRAM_ALLOWED_CHANNELS="a,b")
from scrapy import signals
from scrapy.crawler import CrawlerProcess
from services.ingestion.crawlers.spiders.telegram_spider import TelegramSpider
from services.ingestion.scraper.surfaceweb.telegram_scraper import TelegramScraper
from tests.scraper.test_telegram import FakeClient, flood, message

class FakeTelegramSpider(TelegramSpider):
    name = "telegram_fake"
    def _make_scraper(self):
        return TelegramScraper(api_id="1", api_hash="hash",
                               client=FakeClient({"a": {"messages": [message(1), message(2)]}, "b": {"error": flood(60)}}))

items = []
process = CrawlerProcess(settings={"LOG_LEVEL": "ERROR", "TELNETCONSOLE_ENABLED": False})
crawler = process.create_crawler(FakeTelegramSpider)
def on_item(item, **_):  # a named function: Scrapy keeps only weak references to signal handlers
    items.append(item["metadata"]["message_id"])
crawler.signals.connect(on_item, signal=signals.item_scraped)
process.crawl(crawler)
process.start()
stats = crawler.stats.get_stats()
print(json.dumps({"items": items, "flood": stats.get("telegram/failures/flood_wait")}))
'''


def test_spider_collects_in_a_real_scrapy_crawl():
    result = subprocess.run([sys.executable, "-c", CRAWL_SCRIPT], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr[-2000:]
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report == {"items": [1, 2], "flood": 1}


def test_closing_parse_early_disconnects_immediately(monkeypatch):
    spider = make_spider(monkeypatch, {"a": {"messages": [message(1), message(2)]}, "b": {"messages": [message(3)]}})
    client = spider._make_scraper().client
    spider._make_scraper = lambda: TelegramScraper(api_id="1", api_hash="hash", client=client)

    async def scenario():
        stream = spider.parse(response=None)
        await stream.__anext__()
        await stream.aclose()  # what Scrapy does on CloseSpider or shutdown
        return client.disconnected  # checked before any garbage collection or extra loop ticks

    assert asyncio.run(scenario()) == 1


def test_failures_are_reported_even_when_another_error_escapes(monkeypatch):
    spider = make_spider(monkeypatch, {"a": {"error": ChannelPrivateError(None)},
                                       "b": {"error": ConnectionError("network down")}})
    spider.crawler = SimpleNamespace(stats=FakeStats())
    with pytest.raises(ConnectionError):
        asyncio.run(drain(spider))
    assert spider.crawler.stats.values == {"telegram/failures/unavailable": 1}
