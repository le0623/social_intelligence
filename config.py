from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Config:
    api_id: int
    api_hash: str
    session_name: str = "scraper"
    default_channel: str = ""
    output_dir: Path = field(default_factory=lambda: Path("output"))
    wait_time: float = 5.0
    flood_sleep_threshold: float = 300.0
    max_flood_retries: int = 10
    progress_every: int = 100

    def __post_init__(self):
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls) -> Config:
        raw_id = os.getenv("TELEGRAM_API_ID", "")
        if not raw_id or not raw_id.isdigit():
            raise ValueError("TELEGRAM_API_ID must be set to a valid integer in .env")
        api_hash = os.getenv("TELEGRAM_API_HASH", "")
        if not api_hash:
            raise ValueError("TELEGRAM_API_HASH must be set in .env")

        return cls(
            api_id=int(raw_id),
            api_hash=api_hash,
            session_name=os.getenv("TELEGRAM_SESSION", "scraper"),
            default_channel=os.getenv("TELEGRAM_CHANNEL", ""),
            output_dir=Path(os.getenv("OUTPUT_DIR", "output")),
        )
