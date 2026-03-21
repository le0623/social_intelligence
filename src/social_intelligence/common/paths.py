from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SRC_ROOT = PROJECT_ROOT / "src"

DATA_ROOT = PROJECT_ROOT / "data"
RAW_DATA_ROOT = DATA_ROOT / "raw"
REPORTS_ROOT = DATA_ROOT / "reports"

RUNTIME_ROOT = PROJECT_ROOT / ".data"
DISCORD_RUNTIME_ROOT = RUNTIME_ROOT / "discord"
DISCORD_DB_DIR = DISCORD_RUNTIME_ROOT / "db"
DISCORD_ARCHIVE_DB = DISCORD_DB_DIR / "archive.sqlite3"
DISCORD_EXPORTS_DIR = DISCORD_RUNTIME_ROOT / "exports"
DISCORD_STATE_DIR = DISCORD_RUNTIME_ROOT / "state"
DISCORD_CHROME_PROFILE_DIR = DISCORD_RUNTIME_ROOT / "chrome-profile"


def ensure_runtime_dirs() -> None:
    for directory in (
        RAW_DATA_ROOT,
        REPORTS_ROOT,
        DISCORD_DB_DIR,
        DISCORD_EXPORTS_DIR,
        DISCORD_STATE_DIR,
        DISCORD_CHROME_PROFILE_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)
