"""Real-time listener: append new channel messages to JSON as they arrive."""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv
from telethon import TelegramClient, events
from telethon import utils as tg_utils

load_dotenv()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Listen for new messages and append to JSON.",
        epilog="Run scraper first for history. Listener appends new messages in real time.",
    )
    p.add_argument(
        "channels",
        nargs="*",
        help="@username or t.me link (one or more)",
    )
    p.add_argument("-o", "--output", type=Path, default=None, help="Output path (single channel only)")
    p.add_argument("-v", "--verbose", action="store_true", help="Debug logging")
    return p.parse_args()


def channel_to_slug(channel: str) -> str:
    return "".join(c for c in channel if c.isalnum() or c in "_-")[:50]


async def run() -> None:
    from .config import Config
    from .scraper import MessageRecord, channel_to_slug, deduplicate, load_messages, save_messages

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

    channels = [c.strip() for c in args.channels if c.strip()]
    if not channels and cfg.default_channel:
        channels = [cfg.default_channel.strip()]
    if not channels:
        channels = [input("Enter channel (e.g. @channelname): ").strip()]
    if not channels or not any(channels):
        print("Error: no channel provided.", file=sys.stderr)
        sys.exit(1)

    single_output = len(channels) == 1 and args.output
    if single_output:
        out_path = args.output if args.output.suffix == ".json" else args.output.with_suffix(".json")
        channel_map = None
    else:
        out_path = None
        channel_map = {}

    client = TelegramClient(
        cfg.session_name,
        cfg.api_id,
        cfg.api_hash,
        flood_sleep_threshold=cfg.flood_sleep_threshold,
    )

    async def on_new_message(event: events.NewMessage.Event) -> None:
        msg = event.message
        if channel_map is not None:
            path = channel_map.get(event.chat_id)
            if not path:
                return
        else:
            path = out_path

        record = await MessageRecord.from_telethon(msg)
        data = record.to_dict()
        existing = load_messages(path)
        merged = deduplicate(existing + [data])
        save_messages(merged, path)
        logger.info("[%s] msg %d (%d total)", path.stem, msg.id, len(merged))

    async with client:
        if channel_map is not None:
            print("Listening:")
            for ch in channels:
                entity = await client.get_entity(ch)
                peer_id = tg_utils.get_peer_id(entity)
                path = cfg.output_dir / f"{channel_to_slug(ch)}_realtime.json"
                channel_map[peer_id] = path
                print(f"  {ch} -> {path}")
        else:
            print(f"Listening to {channels[0]} -> {out_path}")

        client.add_event_handler(on_new_message, events.NewMessage(chats=channels))
        print("Ctrl+C to stop")
        await client.run_until_disconnected()


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        sys.exit(0)


if __name__ == "__main__":
    main()
