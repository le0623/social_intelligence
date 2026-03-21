# Social Intelligence

Unified repository for platform data collection and reporting.

Current focus:

- Telegram history scraping and real-time listening
- Discord archive collection and archive query tooling
- A package layout that makes it clear where new Twitter, Discord, Telegram, and reporting work should live

This repository now keeps the legacy top-level Telegram scripts for compatibility, but new development should happen under `src/social_intelligence/`.

## Layout

```text
social_intelligence/
  src/social_intelligence/
    common/                     shared settings and path helpers
    connectors/
      telegram/                 Telegram scraper + listener
      discord/                  Discord archive collector
      twitter/                  reserved for Twitter/X connector
    data/
      archive.py                Discord archive SQLite store
    cli.py                      unified CLI entrypoint
  data/                         checked-in sample data and report outputs
  .data/                        runtime-only databases, browser profiles, exports
  SPEC.md                       architecture and delivery spec
```

## What Exists Today

### Telegram

- Historical scraping via Telethon
- Incremental update mode
- Real-time listener for new messages
- JSON output for archived messages

### Discord

- Browser-based archive collector using Playwright
- SQLite archive store for channels and messages
- CLI commands to scrape channels and subnets
- CLI commands to list archive targets and inspect stored messages

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
```

Required for Telegram:

- `TELEGRAM_API_ID`
- `TELEGRAM_API_HASH`

Required for Discord archive scraping:

- a logged-in Chrome profile path in `SOCIAL_INTELLIGENCE_DISCORD_CHROME_PROFILE_DIR`

Optional:

- `CHROME_EXECUTABLE_PATH`
- `SOCIAL_INTELLIGENCE_DISCORD_HEADLESS=true|false`

## CLI

Unified CLI:

```bash
PYTHONPATH=src python -m social_intelligence.cli --help
```

Telegram:

```bash
PYTHONPATH=src python -m social_intelligence.cli telegram scrape @channel
PYTHONPATH=src python -m social_intelligence.cli telegram scrape @channel -u
PYTHONPATH=src python -m social_intelligence.cli telegram listen @channel
```

Discord:

```bash
PYTHONPATH=src python -m social_intelligence.cli discord archive-channel --server Bittensor --channel general --limit 100
PYTHONPATH=src python -m social_intelligence.cli discord archive-subnets --server Bittensor --start-subnet 21 --end-subnet 128
PYTHONPATH=src python -m social_intelligence.cli discord targets
PYTHONPATH=src python -m social_intelligence.cli discord messages --target-id 1 --limit 50
PYTHONPATH=src python -m social_intelligence.cli discord subnet-summary --server Bittensor
```

## Legacy Entrypoints

These are still present and still work:

```bash
python main.py @channel
python listener.py @channel
```

They remain for compatibility while the codebase transitions to the package layout.

## Data Conventions

- `data/` holds checked-in sample outputs and report artifacts
- `.data/discord/` holds runtime-only Discord archive state:
  - SQLite archive database
  - Playwright browser profile
  - archive exports
  - resume state files

Runtime data should not be committed.

## Developer Guidance

- New connector work belongs under `src/social_intelligence/connectors/`
- Shared schemas and storage belong under `src/social_intelligence/data/`
- Shared configuration belongs under `src/social_intelligence/common/`
- Reporting code should be added later under `src/social_intelligence/reports/`

Architecture direction is documented in [SPEC.md](SPEC.md).
