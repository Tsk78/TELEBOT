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


# Folder for everything the bot saves: logins, messages, events, settings.
# Local default is this folder; the Docker/Render setup uses a persistent disk at /data.
DATA_DIR = os.environ.get("DATA_DIR") or "."
os.makedirs(DATA_DIR, exist_ok=True)


def data_path(*parts):
    return os.path.join(DATA_DIR, *parts)


API_ID = int(_require("TELEGRAM_API_ID"))
API_HASH = _require("TELEGRAM_API_HASH")


def optional(name, default=None):
    return os.environ.get(name) or default


# Event bot settings (only needed by bot.py)
TIMEZONE = optional("TIMEZONE", "Asia/Singapore")
CHECK_INTERVAL_MINUTES = int(optional("CHECK_INTERVAL_MINUTES", "30"))
# Claude model that finds events. Haiku 5.5 is cheapest; claude-sonnet-5-5 or
# claude-opus-5-5 are stronger at vague dates and posters.
CLAUDE_MODEL = optional("CLAUDE_MODEL", "claude-haiku-5-5")
