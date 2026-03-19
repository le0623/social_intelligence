# Telegram Channel Scraper

Scrapes messages from a Telegram channel to JSON.

## Setup

1. Get API credentials from [my.telegram.org](https://my.telegram.org) (create an app).
2. Copy `.env.example` to `.env` and fill in your credentials.
3. Install and run:

```
pip install -r requirements.txt
python main.py @channel
```

First run prompts for phone number and login code. Session is saved for next runs.

## Usage

```
python main.py @channel              # full history
python main.py @channel -l 500       # last 500 messages
python main.py @channel -u           # incremental (new since last run)
python main.py @channel -o out.json  # custom output path
python main.py @channel -v           # debug logging
python main.py --help
```

Output goes to `output/` by default. With `-u`, uses a stable file (`output/{channel}.json`) so updates merge into the same file.

## Real-time listener

Append new messages as they arrive (no scraping):

```
python listener.py @channel
python listener.py @channel -o output/mychannel.json
```

Run scraper first for history. Listener appends to `output/{channel}.json` by default. Uses the same session as the scraper.

## Project structure

```
config.py     Config dataclass, loads and validates .env
scraper.py    ChannelScraper class, MessageRecord, persistence, dedup
main.py       CLI scraper (argparse)
listener.py   Real-time NewMessage hook, appends to JSON
```
