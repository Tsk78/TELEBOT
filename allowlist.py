"""Which Telegram chats the scripts are allowed to read.

Chats picked in the bot with /chats, plus any listed in allowed_chats.txt.
"""
import os

from config import data_path

ALLOWLIST_PATH = data_path("allowed_chats.txt")


def load_allowlist(path=ALLOWLIST_PATH):
    """Read chat IDs or exact chat names, one per line. '#' starts a comment."""
    from settings import load_settings  # imported here to avoid a circular import
    entries = {str(chat_id) for chat_id in load_settings()["chats"]}
    if not os.path.exists(path):
        return entries
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            entry = line.split("#", 1)[0].strip()
            if entry:
                entries.add(entry.casefold())
    return entries


def is_allowed(dialog, allowlist):
    return str(dialog.id) in allowlist or (dialog.name or "").casefold() in allowlist
