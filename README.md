# Telegram Channel Scraper

Scrapes messages from a Telegram channel to JSON.

## Setup

1. Get API credentials from [my.telegram.org](https://my.telegram.org) (create an app).
2. Copy `.env.example` to `.env` and fill in:

```
TELEGRAM_API_ID=your_id
TELEGRAM_API_HASH=your_hash
TELEGRAM_SESSION=scraper
TELEGRAM_CHANNEL=@channelname
OUTPUT_DIR=output
```

3. Install and run:

```bash
pip install -r requirements.txt
python main.py @channel
```

First run will prompt for phone number and login code. Session is saved for next runs.

## Usage

```bash
python main.py @channel              # Full history
python main.py @channel -l 500       # Last 500 messages
python main.py @channel -u           # Incremental: only new since last run
python main.py @channel -o out.json  # Custom output path
python main.py --help                # All options
```

Output goes to `output/` by default. With `-u`, uses `output/{channel}.json` so updates append to the same file.
