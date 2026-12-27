"""Environment-driven settings for the Telegram growth-analytics tool."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_TRUE_VALUES = {"1", "true", "yes", "on"}


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in _TRUE_VALUES


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Immutable snapshot of runtime configuration."""

    api_id: int | None
    api_hash: str | None
    session_name: str
    bot_token: str | None
    enable_telethon: bool
    enable_bot_probe: bool
    flood_sleep_threshold: int
    config_path: Path
    output_dir: Path
    random_seed: int
    log_level: str

    def redacted(self) -> dict:
        """Safe-to-log view: never exposes secrets."""
        return {
            "api_id_set": self.api_id is not None,
            "api_hash_set": bool(self.api_hash),
            "bot_token_set": bool(self.bot_token),
            "session_name": self.session_name,
            "enable_telethon": self.enable_telethon,
            "enable_bot_probe": self.enable_bot_probe,
            "flood_sleep_threshold": self.flood_sleep_threshold,
            "config_path": str(self.config_path),
            "output_dir": str(self.output_dir),
            "random_seed": self.random_seed,
        }


def load_settings() -> Settings:
    """Read all settings from the environment (`.env` is loaded if present)."""
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:  # python-dotenv is optional
        pass

    api_id_raw = (os.getenv("TELEGRAM_API_ID") or "").strip()
    api_id = int(api_id_raw) if api_id_raw.isdigit() else None

    return Settings(
        api_id=api_id,
        api_hash=(os.getenv("TELEGRAM_API_HASH") or "").strip() or None,
        session_name=os.getenv("TELEGRAM_SESSION", "growth_analytics"),
        bot_token=(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip() or None,
        enable_telethon=_env_bool("ENABLE_TELETHON", False),
        enable_bot_probe=_env_bool("ENABLE_BOT_PROBE", False),
        flood_sleep_threshold=_env_int("FLOOD_SLEEP_THRESHOLD", 60),
        config_path=Path(os.getenv("CONFIG_PATH", "config.json")),
        output_dir=Path(os.getenv("OUTPUT_DIR", "reports")),
        random_seed=_env_int("RANDOM_SEED", 1337),
        log_level=(os.getenv("LOG_LEVEL", "INFO") or "INFO").upper(),
    )
