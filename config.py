import os
from pathlib import Path

# Telegram API Credential
API_ID = os.getenv("TELEGRAM_API_ID", "")
API_HASH = os.getenv("TELEGRAM_API_HASH", "")
SESSION_NAME = os.getenv("TELEGRAM_SESSION", "scraper")

# Default channel
DEFAULT_CHANNEL = os.getenv("TELEGRAM_CHANNEL", "")

# Output
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "output"))
OUTPUT_DIR.mkdir(exist_ok=True)
