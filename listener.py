"""Real-time listener: append new channel messages to JSON as they arrive."""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv
from telethon import TelegramClient, events

load_dotenv()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Listen for new messages and append to JSON.",
        epilog="Run scraper first for history. Listener appends new messages in real time.",
    )
    p.add_argument("channel", nargs="?", help="@username or t.me link")
    p.add_argument("-o", "--output", type=Path, default=None, help="Output JSON path")
    p.add_argument("-v", "--verbose", action="store_true", help="Debug logging")
    return p.parse_args()


def channel_to_slug(channel: str) -> str:
    return "".join(c for c in channel if c.isalnum() or c in "_-")[:50]


async def run() -> None:
    from config import Config
    from scraper import MessageRecord, channel_to_slug, deduplicate, load_messages, save_messages

    args = parse_args()
    logging.basicConfig(
        format="%(asctime)s [%(levelname)s] %(message)s",
        level=logging.DEBUG if args.verbose else logging.INFO,
    )
    logger = logging.getLogger(__name__)

    try:
        cfg = Config.from_env()
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    channel = (args.channel or cfg.default_channel or "").strip()
    if not channel:
        channel = input("Enter channel (e.g. @channelname): ").strip()
    if not channel:
        print("Error: no channel provided.", file=sys.stderr)
        sys.exit(1)

    slug = channel_to_slug(channel)
    out_path = args.output or cfg.output_dir / f"{slug}.json"
    if out_path.suffix != ".json":
        out_path = out_path.with_suffix(".json")

    client = TelegramClient(
        cfg.session_name,
        cfg.api_id,
        cfg.api_hash,
        flood_sleep_threshold=cfg.flood_sleep_threshold,
    )

    async def on_new_message(event: events.NewMessage.Event) -> None:
        msg = event.message
        record = await MessageRecord.from_telethon(msg)
        data = record.to_dict()
        existing = load_messages(out_path)
        merged = deduplicate(existing + [data])
        save_messages(merged, out_path)
        logger.info("Appended msg %d (%d total)", msg.id, len(merged))

    client.add_event_handler(
        on_new_message,
        events.NewMessage(chats=[channel]),
    )

    print(f"Listening to {channel} -> {out_path}")
    print("Ctrl+C to stop")
    async with client:
        await client.run_until_disconnected()


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        sys.exit(0)


if __name__ == "__main__":
    main()
