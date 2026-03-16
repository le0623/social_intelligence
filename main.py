"""
Telegram channel scraper CLI.
"""
import argparse
import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from config import API_ID, API_HASH, DEFAULT_CHANNEL, OUTPUT_DIR
from scraper import (
    channel_to_slug,
    deduplicate_messages,
    get_max_message_id,
    load_messages,
    save_messages,
    scrape_channel,
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Scrape messages from a Telegram channel.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py @channel              # Scrape all messages (full history)
  python main.py @channel --limit 500  # Scrape last 500 messages
  python main.py @channel --update     # Fetch only new messages since last run
  python main.py @channel -o data.json # Save to specific file
        """,
    )
    parser.add_argument(
        "channel",
        nargs="?",
        default=None,
        help="Channel username (e.g. @channelname) or t.me link",
    )
    parser.add_argument(
        "-l",
        "--limit",
        type=int,
        default=None,
        metavar="N",
        help="Max number of messages to fetch (default: all)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        metavar="FILE",
        help="Output file path (default: output/{channel}.json or output/{channel}_{timestamp}.json)",
    )
    parser.add_argument(
        "-u",
        "--update",
        action="store_true",
        help="Incremental: fetch only new messages since last run, merge with existing",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Minimal output",
    )
    return parser.parse_args()


def progress_callback(count: int, quiet: bool):
    if not quiet:
        print(f"\r  Scraped {count} messages...", end="", flush=True)


async def main():
    args = parse_args()

    channel = (args.channel or DEFAULT_CHANNEL or "").strip()
    if not channel:
        channel = input("Enter channel (e.g. @channelname): ").strip()
    if not channel:
        print("Error: No channel provided.", file=sys.stderr)
        sys.exit(1)

    if not API_ID or not API_HASH:
        print("Error: Missing TELEGRAM_API_ID or TELEGRAM_API_HASH in .env", file=sys.stderr)
        sys.exit(1)

    slug = channel_to_slug(channel)

    # Determine output path (JSON only)
    if args.output:
        out_path = args.output if args.output.suffix == ".json" else Path(str(args.output) + ".json")
    elif args.update:
        out_path = OUTPUT_DIR / f"{slug}.json"
    else:
        from datetime import datetime
        out_path = OUTPUT_DIR / f"{slug}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

    existing_messages: list[dict] = []
    min_id = 0

    if args.update:
        existing_messages = load_messages(out_path)
        min_id = get_max_message_id(existing_messages)
        if not args.quiet:
            print(f"Loaded {len(existing_messages)} existing messages. Max id: {min_id}")
            if min_id > 0:
                print(f"Fetching new messages (id > {min_id})...")
            else:
                print("No existing data. Fetching full history...")

    if not args.quiet:
        mode = "incremental update" if args.update else "full scrape"
        limit_str = f"limit={args.limit}" if args.limit else "all"
        print(f"Scraping {channel} ({mode}, {limit_str})...")

    def on_progress(count: int):
        progress_callback(count, args.quiet)

    new_messages, _ = await scrape_channel(
        channel,
        limit=args.limit,
        min_id=min_id,
        wait_time=5.0,
        output_path=out_path if not args.update else None,
        progress_callback=on_progress,
        save=not args.update,
    )

    if not args.quiet:
        print()

    if args.update and existing_messages:
        # Merge and deduplicate
        combined = existing_messages + new_messages
        merged = deduplicate_messages(combined)
        save_messages(merged, out_path)
        if not args.quiet:
            print(f"Done. Added {len(new_messages)} new, total {len(merged)} messages. Saved to {out_path}")
    else:
        # Fresh run or no existing data
        merged = deduplicate_messages(new_messages)
        save_messages(merged, out_path)
        if not args.quiet:
            print(f"Done. Saved {len(merged)} messages to {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
