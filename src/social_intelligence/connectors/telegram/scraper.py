from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from telethon import TelegramClient
from telethon.errors import (
    FloodWaitError,
    FloodPremiumWaitError,
    SlowModeWaitError,
)

from .config import Config

logger = logging.getLogger(__name__)

RATE_LIMIT_ERRORS = (FloodWaitError, FloodPremiumWaitError, SlowModeWaitError)


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------

def channel_to_slug(channel: str) -> str:
    return "".join(c for c in channel if c.isalnum() or c in "_-")[:50]


def _extract_text(msg) -> str:
    """Extract text from message, including media captions and webpage content."""
    text = getattr(msg, "raw_text", None) or getattr(msg, "message", None) or getattr(msg, "text", None)
    text = (text or "").strip()

    if not text and msg.media:
        media = msg.media
        # MessageMediaWebPage: text can be in webpage title/description
        webpage = getattr(media, "webpage", None)
        if webpage:
            parts = []
            if getattr(webpage, "title", None):
                parts.append(str(webpage.title))
            if getattr(webpage, "description", None):
                parts.append(str(webpage.description))
            if parts:
                text = "\n".join(parts)
        # MessageMediaPoll: question + options
        if not text and getattr(media, "poll", None):
            poll = media.poll
            q = getattr(poll, "question", None) or ""
            if q and hasattr(q, "text"):
                text = getattr(q, "text", "") or str(q)

    return text or ""


@dataclass
class MessageRecord:
    id: int
    date: str | None
    text: str
    sender_id: int | None
    sender_username: str | None
    reply_to_msg_id: int | None
    has_media: bool
    views: int | None
    forwards: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "date": self.date,
            "text": self.text,
            "sender_id": self.sender_id,
            "sender_username": self.sender_username,
            "reply_to_msg_id": self.reply_to_msg_id,
            "has_media": self.has_media,
            "views": self.views,
            "forwards": self.forwards,
        }

    @classmethod
    async def from_telethon(cls, msg) -> MessageRecord:
        sender = await msg.get_sender()
        return cls(
            id=msg.id,
            date=msg.date.isoformat() if msg.date else None,
            text=_extract_text(msg),
            sender_id=msg.sender_id,
            sender_username=getattr(sender, "username", None) if sender else None,
            reply_to_msg_id=msg.reply_to.reply_to_msg_id if msg.reply_to else None,
            has_media=bool(msg.media),
            views=getattr(msg, "views", None),
            forwards=getattr(msg, "forwards", None),
        )


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def load_messages(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_messages(messages: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(messages, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def deduplicate(messages: list[dict]) -> list[dict]:
    seen: dict[int, dict] = {}
    for m in messages:
        mid = int(m["id"]) if isinstance(m.get("id"), str) else m.get("id")
        if mid is None:
            continue
        existing = seen.get(mid)
        if not existing or (existing.get("date") or "") < (m.get("date") or ""):
            seen[mid] = m
    return sorted(seen.values(), key=lambda x: x.get("id", 0))


def max_message_id(messages: list[dict]) -> int:
    if not messages:
        return 0
    ids = [int(m["id"]) if isinstance(m.get("id"), str) else m["id"]
           for m in messages if m.get("id") is not None]
    return max(ids) if ids else 0


# ---------------------------------------------------------------------------
# Scraper
# ---------------------------------------------------------------------------

@dataclass
class ScrapeResult:
    messages: list[dict] = field(default_factory=list)
    count: int = 0
    output_path: Path | None = None


class ChannelScraper:
    def __init__(self, config: Config):
        self._config = config

    def _make_client(self) -> TelegramClient:
        return TelegramClient(
            self._config.session_name,
            self._config.api_id,
            self._config.api_hash,
            flood_sleep_threshold=self._config.flood_sleep_threshold,
        )

    async def scrape(
        self,
        channel: str,
        *,
        limit: int | None = None,
        min_id: int = 0,
        wait_time: float | None = None,
        progress: Callable[[int], None] | None = None,
    ) -> list[dict]:
        wt = wait_time if wait_time is not None else self._config.wait_time
        client = self._make_client()
        messages: list[dict] = []
        count = 0
        interval = self._config.progress_every

        async def _run():
            nonlocal messages, count
            async with client:
                async for msg in client.iter_messages(
                    channel, limit=limit, min_id=min_id, wait_time=wt,
                ):
                    record = await MessageRecord.from_telethon(msg)
                    messages.append(record.to_dict())
                    count += 1
                    if progress and count % interval == 0:
                        progress(count)

        await self._with_retry(_run)

        if progress and count % interval != 0:
            progress(count)

        return messages

    async def scrape_and_save(
        self,
        channel: str,
        output_path: Path,
        **kwargs,
    ) -> ScrapeResult:
        messages = await self.scrape(channel, **kwargs)
        save_messages(messages, output_path)
        logger.info("Saved %d messages to %s", len(messages), output_path)
        return ScrapeResult(messages=messages, count=len(messages), output_path=output_path)

    async def _with_retry(self, coro_factory: Callable) -> Any:
        retries = 0
        max_retries = self._config.max_flood_retries
        while True:
            try:
                return await coro_factory()
            except RATE_LIMIT_ERRORS as exc:
                wait = getattr(exc, "seconds", 60)
                retries += 1
                if retries > max_retries:
                    logger.error("Max retries (%d) exceeded", max_retries)
                    raise
                logger.warning(
                    "Rate limited: sleeping %ds (attempt %d/%d)",
                    wait, retries, max_retries,
                )
                await asyncio.sleep(wait)
