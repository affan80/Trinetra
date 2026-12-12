"""Tests for issue #78 (R-30): failed items are written to the dead-letter queue and dropped. No Redis needed."""
import json
import subprocess
import sys
from pathlib import Path

import pytest
from scrapy.exceptions import DropItem

from services.processing.parser.pipelines import DLQPipeline
from services.storage.shared.redis_queue import RedisQueue

ROOT = Path(__file__).resolve().parents[2]


class FakeRedis:
    """The three list commands RedisQueue's dead-letter path uses."""

    def __init__(self, fail=False):
        self.lists = {}
        self.fail = fail

    def lpush(self, key, value):
        if self.fail:
            raise ConnectionError("redis down")
        self.lists.setdefault(key, []).insert(0, value)
        return len(self.lists[key])

    def llen(self, key):
        return len(self.lists.get(key, []))

    def lrange(self, key, start, end):
        return self.lists.get(key, [])[start:end + 1]


def failed_item(url="https://example.org/bad"):
    return {"url": url, "text": "x", "metadata": {"validation_status": "failed", "validation_errors": ["no title"]}}


def pipeline(redis_client):
    return DLQPipeline(queue=RedisQueue("raw_items", redis_client=redis_client))


def test_failed_item_is_dead_lettered_and_dropped():
    redis_client = FakeRedis()
    dlq = pipeline(redis_client)
    with pytest.raises(DropItem, match="https://example.org/bad"):
        dlq.process_item(failed_item(), spider=None)
    [entry] = dlq.queue.get_dead_letters()
    assert entry["reason"] == "validation_failed"
    assert entry["item"]["url"] == "https://example.org/bad"
    assert entry["item"]["metadata"]["validation_errors"] == ["no title"]


def test_valid_item_passes_through_without_dead_letter():
    redis_client = FakeRedis()
    dlq = pipeline(redis_client)
    item = {"url": "https://example.org/ok", "metadata": {"validation_status": "valid"}}
    assert dlq.process_item(item, spider=None) is item
    assert redis_client.lists == {}


def test_failed_item_is_still_dropped_when_the_dead_letter_write_fails(caplog):
    dlq = pipeline(FakeRedis(fail=True))
    with pytest.raises(DropItem):
        dlq.process_item(failed_item(), spider=None)
    assert "dead-letter write failed" in caplog.text


def test_failed_item_is_still_dropped_without_redis():
    dlq = DLQPipeline(queue=None)
    dlq.redis_available = False
    with pytest.raises(DropItem):
        dlq.process_item(failed_item(), spider=None)


CRAWL_SCRIPT = r'''
import json
import scrapy
from scrapy import signals
from scrapy.crawler import CrawlerProcess
from services.processing.parser.pipelines import DLQPipeline
from services.storage.shared.redis_queue import RedisQueue
from tests.scraper.test_dlq_pipeline import FakeRedis, failed_item

REDIS = FakeRedis()

class InjectedDLQ(DLQPipeline):
    def __init__(self):
        super().__init__(queue=RedisQueue("raw_items", redis_client=REDIS))

class TwoItems(scrapy.Spider):
    name = "two_items"
    async def start(self):
        yield scrapy.Request("data:text/plain,x", dont_filter=True)
    def parse(self, response):
        yield {"url": "https://example.org/ok", "metadata": {"validation_status": "valid"}}
        yield failed_item()

scraped, dropped = [], []
def on_scraped(item, **_):
    scraped.append(item["url"])
def on_dropped(item, **_):
    dropped.append(item["url"])

process = CrawlerProcess(settings={"LOG_LEVEL": "ERROR", "TELNETCONSOLE_ENABLED": False,
                                   "ITEM_PIPELINES": {"__main__.InjectedDLQ": 500}})
crawler = process.create_crawler(TwoItems)
crawler.signals.connect(on_scraped, signal=signals.item_scraped)
crawler.signals.connect(on_dropped, signal=signals.item_dropped)
process.crawl(crawler)
process.start()
print(json.dumps({"scraped": scraped, "dropped": dropped,
                  "dead_letters": [e["item"]["url"] for e in RedisQueue("raw_items", redis_client=REDIS).get_dead_letters()]}))
'''


def test_failed_item_is_excluded_from_crawl_output():
    result = subprocess.run([sys.executable, "-c", CRAWL_SCRIPT], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr[-2000:]
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report == {"scraped": ["https://example.org/ok"], "dropped": ["https://example.org/bad"],
                      "dead_letters": ["https://example.org/bad"]}
