from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from social_intelligence.common.paths import DISCORD_CHROME_PROFILE_DIR, ensure_runtime_dirs


@dataclass(slots=True)
class Settings:
    discord_chrome_profile_dir: Path
    chrome_executable_path: str | None
    discord_headless: bool = True


def load_settings() -> Settings:
    env_path = Path.cwd() / ".env"
    if env_path.exists():
        load_dotenv(env_path)

    ensure_runtime_dirs()

    profile_default = str(DISCORD_CHROME_PROFILE_DIR)
    profile_dir = Path(os.getenv("SOCIAL_INTELLIGENCE_DISCORD_CHROME_PROFILE_DIR", profile_default)).expanduser()
    chrome_executable_path = os.getenv("CHROME_EXECUTABLE_PATH") or None
    discord_headless = os.getenv("SOCIAL_INTELLIGENCE_DISCORD_HEADLESS", "true").strip().lower() not in {
        "0",
        "false",
        "no",
    }
    return Settings(
        discord_chrome_profile_dir=profile_dir,
        chrome_executable_path=chrome_executable_path,
        discord_headless=discord_headless,
    )
