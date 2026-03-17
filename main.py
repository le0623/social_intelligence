"""Telegram channel scraper CLI."""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Scrape Telegram channel messages to JSON.",
        epilog=(
            "Examples:\n"
            "  python main.py @channel\n"
            "  python main.py @channel -l 500\n"
            "  python main.py @channel -u\n"
            "  python main.py @channel -o data.json\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("channel", nargs="?", help="@username or t.me link")
    p.add_argument("-l", "--limit", type=int, default=None, metavar="N", help="Max messages (default: all)")
    p.add_argument("-o", "--output", type=Path, default=None, metavar="FILE", help="Output path")
    p.add_argument("-u", "--update", action="store_true", help="Incremental update (fetch new only)")
    p.add_argument("-q", "--quiet", action="store_true", help="Suppress progress output")
    p.add_argument("-v", "--verbose", action="store_true", help="Debug logging")
    return p.parse_args()


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.WARNING
    logging.basicConfig(
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        level=level,
    )


def resolve_channel(args: argparse.Namespace, default: str) -> str:
    channel = (args.channel or default or "").strip()
    if not channel:
        channel = input("Enter channel (e.g. @channelname): ").strip()
    if not channel:
        print("Error: no channel provided.", file=sys.stderr)
        sys.exit(1)
    return channel


def resolve_output(args: argparse.Namespace, slug: str, output_dir: Path) -> Path:
    if args.output:
        p = args.output
        return p if p.suffix == ".json" else p.with_suffix(".json")
    if args.update:
        return output_dir / f"{slug}.json"
    return output_dir / f"{slug}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"


async def run() -> None:
    load_dotenv()

    from config import Config
    from scraper import (
        ChannelScraper,
        channel_to_slug,
        deduplicate,
        load_messages,
        max_message_id,
        save_messages,
    )

    args = parse_args()
    setup_logging(args.verbose)

    try:
        cfg = Config.from_env()
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    channel = resolve_channel(args, cfg.default_channel)
    slug = channel_to_slug(channel)
    out_path = resolve_output(args, slug, cfg.output_dir)

    existing: list[dict] = []
    min_id = 0

    if args.update:
        existing = load_messages(out_path)
        min_id = max_message_id(existing)
        if not args.quiet:
            print(f"Loaded {len(existing)} existing messages (max id: {min_id})")

    if not args.quiet:
        mode = "update" if args.update else "full"
        limit_s = str(args.limit) if args.limit else "all"
        print(f"Scraping {channel} ({mode}, {limit_s})...")

    def on_progress(n: int) -> None:
        if not args.quiet:
            print(f"\r  {n} messages scraped...", end="", flush=True)

    scraper = ChannelScraper(cfg)
    new_messages = await scraper.scrape(
        channel,
        limit=args.limit,
        min_id=min_id,
        progress=on_progress,
    )

    if not args.quiet:
        print()

    if args.update and existing:
        merged = deduplicate(existing + new_messages)
        save_messages(merged, out_path)
        if not args.quiet:
            print(f"Done. +{len(new_messages)} new, {len(merged)} total -> {out_path}")
    else:
        merged = deduplicate(new_messages)
        save_messages(merged, out_path)
        if not args.quiet:
            print(f"Done. {len(merged)} messages -> {out_path}")


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        sys.exit(130)


if __name__ == "__main__":
    main()
