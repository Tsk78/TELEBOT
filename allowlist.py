"""Which Telegram chats the scripts are allowed to read (allowed_chats.txt)."""
import os

ALLOWLIST_PATH = "allowed_chats.txt"


def load_allowlist(path=ALLOWLIST_PATH):
    """Read chat IDs or exact chat names, one per line. '#' starts a comment."""
    if not os.path.exists(path):
        return set()
    entries = set()
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            entry = line.split("#", 1)[0].strip()
            if entry:
                entries.add(entry.casefold())
    return entries


def is_allowed(dialog, allowlist):
    return str(dialog.id) in allowlist or (dialog.name or "").casefold() in allowlist
