"""settings.json: choices made through the bot's setup chat (owner, chats, interests, pause)."""
import json
import os

from config import data_path

SETTINGS_PATH = data_path("settings.json")
DEFAULTS = {
    "owner_id": None,       # Telegram user ID of the person who set the bot up
    "chats": {},            # chat ID (str) -> chat name, for chats picked with /chats
    "interests": "",        # what the owner cares about, used by Claude
    "paused": False,
}


def load_settings():
    settings = dict(DEFAULTS)
    if os.path.exists(SETTINGS_PATH):
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            settings.update(json.load(f))
    return settings


def save_settings(settings):
    tmp_path = SETTINGS_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=4)
    os.replace(tmp_path, SETTINGS_PATH)


def update_settings(**changes):
    settings = load_settings()
    settings.update(changes)
    save_settings(settings)
    return settings
