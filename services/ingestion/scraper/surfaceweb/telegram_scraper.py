from contextlib import aclosing
from datetime import datetime, timedelta, timezone

from telethon import TelegramClient
from telethon.errors import FloodWaitError, ChannelPrivateError, UsernameInvalidError

from services.storage.common.text_cleaner import clean_text


class TelegramScraper:
    """Async Telegram collector (issue #76).

    Runs on the asyncio event loop that Scrapy's default reactor uses, so it never blocks other crawls. Problems are
    recorded in ``failures`` as ``{"channel", "reason", "retry_after_seconds"}`` instead of being slept through:

    - ``flood_wait``: Telegram rate-limited the account. The run stops, and the remaining channels are recorded as
      ``skipped_after_flood_wait``. Nothing is retried within the run; the next scheduled run is the retry.
    - ``unavailable``: a private, invalid or unknown channel. Collection continues with the next channel.
    - ``not_authorized``: the session isn't logged in. We never prompt for a phone number, which would block.
    """

    def __init__(self, api_id, api_hash, session_name="telegram_session", client=None):
        # flood_sleep_threshold=0: Telethon must raise FloodWaitError instead of sleeping by itself.
        self.client = client or TelegramClient(session_name, int(api_id), api_hash, flood_sleep_threshold=0)
        self.failures = []

    def _fail(self, channel, reason, retry_after_seconds=None):
        self.failures.append({"channel": channel, "reason": reason, "retry_after_seconds": retry_after_seconds})

    async def scrape_channels(self, channels, limit=50, days_back=7):
        since_date = datetime.now(timezone.utc) - timedelta(days=days_back)
        await self.client.connect()
        try:
            if not await self.client.is_user_authorized():
                for channel in channels:
                    self._fail(channel, "not_authorized")
                return
            for index, channel in enumerate(channels):
                try:
                    async with aclosing(self.scrape_channel(channel, limit, since_date)) as stream:
                        async for data in stream:
                            yield data
                except FloodWaitError as error:
                    self._fail(channel, "flood_wait", int(error.seconds))
                    for skipped in channels[index + 1:]:
                        self._fail(skipped, "skipped_after_flood_wait")
                    return
                except (ChannelPrivateError, UsernameInvalidError, ValueError):
                    self._fail(channel, "unavailable")
        finally:
            await self.client.disconnect()

    async def scrape_channel(self, channel, limit, since_date):
        entity = await self.client.get_entity(channel)
        async for message in self.client.iter_messages(entity, limit=limit):
            if message.date and message.date < since_date:
                continue
            data = self.parse_message(message, entity)
            if data:
                yield data

    def parse_message(self, message, entity):
        text = clean_text(message.message or "")

        if not text and not message.media:
            return None

        username = getattr(entity, "username", "") or ""

        return {
            "platform": "telegram",
            "channel_id": getattr(entity, "id", ""),
            "channel_title": getattr(entity, "title", ""),
            "channel_username": username,
            "message_id": message.id,
            "url": self.build_message_url(username, message.id),
            "text": text,
            "published_at": message.date.isoformat() if message.date else "",
            "views": getattr(message, "views", 0) or 0,
            "forwards": getattr(message, "forwards", 0) or 0,
            "replies": self.get_replies_count(message),
            "reactions": self.get_reactions(message),
            "media_type": self.get_media_type(message),
        }

    def build_message_url(self, username, message_id):
        if not username:
            return ""

        return f"https://t.me/{username}/{message_id}"

    def get_media_type(self, message):
        if not message.media:
            return ""

        return message.media.__class__.__name__

    def get_replies_count(self, message):
        replies = getattr(message, "replies", None)
        return getattr(replies, "replies", 0) if replies else 0

    def get_reactions(self, message):
        reactions = getattr(message, "reactions", None)

        if not reactions:
            return {}

        result = {}

        for reaction in reactions.results:
            emoji = getattr(reaction.reaction, "emoticon", "")
            count = getattr(reaction, "count", 0)

            if emoji:
                result[emoji] = count

        return result
