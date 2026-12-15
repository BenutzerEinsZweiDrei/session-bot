"""Konfigurationsladen aus YAML."""
from pathlib import Path
from typing import Any

import yaml

from core.client import BotConfig

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"


def load_yaml(name: str) -> dict[str, Any]:
    path = CONFIG_DIR / name
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def load_bot_config() -> BotConfig:
    raw = load_yaml("bot.yml")
    bot = raw.get("bot", {})
    return BotConfig(
        name=bot.get("name", "SessionBot"),
        timezone=bot.get("timezone", "Europe/Berlin"),
        poll_interval_seconds=int(bot.get("poll_interval_seconds", 5)),
        proxy=bot.get("proxy") or None,
        modules=raw.get("modules", {}),
    )


def load_secrets() -> dict[str, Any]:
    """Liest optionale config/secrets.yml (per .gitignore ausgeschlossen)."""
    return load_yaml("secrets.yml")
