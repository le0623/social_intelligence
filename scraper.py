import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from telethon import TelegramClient
from telethon.errors import FloodWaitError, FloodPremiumWaitError, SlowModeWaitError

from config import API_ID, API_HASH, OUTPUT_DIR, SESSION_NAME

logger = logging.getLogger(__name__)


def channel_to_slug(channel: str) -> str:
    """Convert channel identifier to safe filename slug."""
    return "".join(c for c in channel if c.isalnum() or c in "_-")[:50]


async def _message_to_dict(msg) -> dict[str, Any]:
    sender = await msg.get_sender()
    username = getattr(sender, "username", None) if sender else None

    return {
        "id": msg.id,
        "date": msg.date.isoformat() if msg.date else None,
        "text": msg.text or "",
        "sender_id": msg.sender_id,
        "sender_username": username,
        "reply_to_msg_id": msg.reply_to.reply_to_msg_id if msg.reply_to else None,
        "media": bool(msg.media),
        "views": getattr(msg, "views", None),
        "forwards": getattr(msg, "forwards", None),
    }

async def _with_flood_retry(coro_factory, max_retries: int = 10):
    "retry on Floodwait/ FloodPremiumwait / SlowModeWait"
    retries = 0
    while True:
        try:
            return await coro_factory()
        except (FloodWaitError, FloodPremiumWaitError, SlowModeWaitError) as e:
            wait_seconds = getattr(e, "seconds", 60)
            retries += 1
            if retries > max_retries:
                logger.error(f"Max retries ({max_retries}) exceeded. Giving up")
                raise
            logger.warning(
                f"Rate limited: waiting {wait_seconds}s before retry"
                f"(attempt {retries}/{max_retries})"
            )
            await asyncio.sleep(wait_seconds)
        
async def scrape_channel(
    channel: str,
    *,
    limit: Optional[int] = None,
    min_id: int = 0,
    wait_time: float = 5.0,
    output_path: Optional[Path] = None,
    progress_callback: Optional[Callable[[int], None]] = None,
    save: bool = True,
) -> tuple[list[dict], Path]:
    """
    Scrape messages from a Telegram channel.
    """
    client = TelegramClient(
        SESSION_NAME,
        int(API_ID) if API_ID else 0,
        API_HASH,
        flood_sleep_threshold=300.0,
    )

    messages: list[dict] = []
    count = 0

    async def _iterate():
        nonlocal messages, count
        async with client:
            async for msg in client.iter_messages(
                channel,
                limit=limit,
                min_id=min_id,
                wait_time=wait_time,
            ):
                messages.append(await _message_to_dict(msg))
                count += 1
                if progress_callback and count % 100 == 0:
                    progress_callback(count)

    await _with_flood_retry(_iterate)

    if progress_callback and count % 100 != 0:
        progress_callback(count)

    slug = channel_to_slug(channel)
    out_path = output_path or (OUTPUT_DIR / f"{slug}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")

    if save:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(messages, f, ensure_ascii=False, indent=2)
        logger.info(f"Saved {len(messages)} messages to {out_path}")
    return messages, out_path


def load_messages(path: Path) -> list[dict]:
    """Load messages from JSON file."""
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_messages(messages: list[dict], path: Path) -> None:
    """Save messages to JSON file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(messages, f, ensure_ascii=False, indent=2)


def deduplicate_messages(messages: list[dict]) -> list[dict]:
    """Deduplicate by message id, keeping newer (higher id) on conflict."""
    by_id: dict[int, dict] = {}
    for m in messages:
        mid = m.get("id")
        if mid is not None:
            mid = int(mid) if isinstance(mid, str) else mid
            if mid not in by_id or (by_id[mid].get("date") or "") < (m.get("date") or ""):
                by_id[mid] = m
    return sorted(by_id.values(), key=lambda x: int(x["id"]) if isinstance(x.get("id"), str) else (x.get("id") or 0))


def get_max_message_id(messages: list[dict]) -> int:
    """Get the highest message id from a list."""
    if not messages:
        return 0
    ids = [m.get("id") for m in messages if m.get("id") is not None]
    if not ids:
        return 0
    return max(int(i) if isinstance(i, str) else i for i in ids)