"""Loads Telegram API credentials from the environment (or a local .env file)."""
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # python-dotenv is optional; plain environment variables still work


def _require(name):
    value = os.environ.get(name)
    if not value:
        raise SystemExit(
            f"Missing {name}. Copy .env.example to .env and fill it in "
            "(get the values from https://my.telegram.org)."
        )
    return value


API_ID = int(_require("TELEGRAM_API_ID"))
API_HASH = _require("TELEGRAM_API_HASH")


def optional(name, default=None):
    return os.environ.get(name) or default


# Event bot settings (only needed by bot.py)
TIMEZONE = optional("TIMEZONE", "Asia/Singapore")
CHECK_INTERVAL_MINUTES = int(optional("CHECK_INTERVAL_MINUTES", "30"))
