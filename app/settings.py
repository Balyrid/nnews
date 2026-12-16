"""Ortam değişkenlerinden okunan ayarlar."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DEFAULT_UA = "Mozilla/5.0 (compatible; FinansHaberRadari/0.1; +https://github.com/balyrid/nnews)"


@dataclass(frozen=True)
class Settings:
    database_url: str
    config_dir: Path
    user_agent: str
    log_level: str


def get_settings() -> Settings:
    return Settings(
        database_url=os.getenv("DATABASE_URL", f"sqlite:///{ROOT / 'data' / 'nnews.db'}"),
        config_dir=Path(os.getenv("CONFIG_DIR", ROOT / "config")),
        user_agent=os.getenv("USER_AGENT") or DEFAULT_UA,
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
