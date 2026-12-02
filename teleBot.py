"""Incrementally scrape allowlisted Telegram chats into messages.json.

Only chats listed in allowed_chats.txt are read; everything else is skipped.
Run `python teleBot.py --list` to see your chats and their IDs.
Each run fetches only messages newer than the last one saved for each chat.
Set "ignore": true on a chat in messages.json to pause it without removing it.
"""
import argparse
import json
import os
from datetime import datetime, timezone

from telethon import TelegramClient
from telethon.utils import get_display_name

from allowlist import ALLOWLIST_PATH, is_allowed, load_allowlist
from config import API_HASH, API_ID, data_path

LOG_PATH = data_path("messages.json")
DOWNLOAD_DIR = data_path("downloads") + "/"
DATE_FORMAT = "%Y/%m/%d/%H/%M/%S/%f"
DEFAULT_START = datetime(2026, 9, 1, tzinfo=timezone.utc)

SESSION_NAME = "ScrapeTest1"


def make_client():
    return TelegramClient(data_path(SESSION_NAME), API_ID, API_HASH)


def load_log():
    if not os.path.exists(LOG_PATH):
        return []
    with open(LOG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_log(message_log):
    # Write to a temp file first so a crash mid-write can't corrupt the log.
    tmp_path = LOG_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(message_log, f, ensure_ascii=False, indent=4)
    os.replace(tmp_path, LOG_PATH)


def chat_type(dialog):
    if dialog.is_user:
        return "private"
    if dialog.is_group:
        return "group"
    if dialog.is_channel:
        return "channel"
    return "other"


def parse_date(text):
    return datetime.strptime(text, DATE_FORMAT).replace(tzinfo=timezone.utc)


def should_download(message):
    """Download photos and real documents; skip stickers, GIFs, voice and video notes."""
    if message.photo:
        return True
    if message.document:
        return not (message.sticker or message.gif or message.voice or message.video_note)
    return False


async def describe_author(message):
    if message.post_author:  # signed channel post
        return message.post_author
    sender = await message.get_sender()
    return get_display_name(sender) if sender else None


async def scrape_chat(client, dialog, log):
    seen_ids = {m["id"] for m in log["messages"]}
    offset_date = parse_date(log["messages"][-1]["dateTime"]) if log["messages"] else DEFAULT_START

    async for message in client.iter_messages(dialog.id, reverse=True, offset_date=offset_date):
        if message.id in seen_ids:
            continue

        text = message.raw_text or None
        media = None
        if message.media and should_download(message):
            media = await message.download_media(file=DOWNLOAD_DIR)

        if not text and not media:
            continue

        log["messages"].append({
            "id": message.id,
            "author": await describe_author(message),
            "authorID": message.sender_id,
            "dateTime": message.date.strftime(DATE_FORMAT),
            "text": text,
            "media": media,
            "replyID": message.reply_to.reply_to_msg_id if message.reply_to else None,
        })
        seen_ids.add(message.id)


async def list_chats(client):
    """Print every chat's ID, type and name. Reads no messages."""
    allowlist = load_allowlist()
    print(f"{'allowed':<8} {'id':<16} {'type':<8} name")
    async for dialog in client.iter_dialogs():
        mark = "yes" if is_allowed(dialog, allowlist) else ""
        print(f"{mark:<8} {dialog.id:<16} {chat_type(dialog):<8} {dialog.name}")
    print(f"\nAdd the IDs you want scraped to {ALLOWLIST_PATH}, one per line.")


async def app(client):
    """Scrape all allowlisted chats. Returns the number of new messages saved."""
    allowlist = load_allowlist()
    if not allowlist:
        raise SystemExit(
            f"No chats allowed yet. Run `python teleBot.py --list`, then put the IDs "
            f"of the chats to scrape in {ALLOWLIST_PATH} (see allowed_chats.example.txt)."
        )

    message_log = load_log()
    chats_by_id = {chat["id"]: chat for chat in message_log}
    new_messages = 0

    async for dialog in client.iter_dialogs():
        if not is_allowed(dialog, allowlist):
            continue

        log = chats_by_id.get(dialog.id)
        if log is None:
            log = {"id": dialog.id, "name": dialog.name, "type": chat_type(dialog),
                   "ignore": False, "messages": []}
            message_log.append(log)
            chats_by_id[dialog.id] = log

        log.setdefault("type", chat_type(dialog))  # older logs predate this field
        if log["ignore"]:
            continue

        before = len(log["messages"])
        await scrape_chat(client, dialog, log)
        new_messages += len(log["messages"]) - before
        save_log(message_log)  # save after every chat so progress survives a crash

    return new_messages


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--list", action="store_true",
                        help="list your chats and their IDs without reading any messages")
    args = parser.parse_args()

    client = make_client()
    with client:
        result = client.loop.run_until_complete(list_chats(client) if args.list else app(client))
    if not args.list:
        print(f"Saved {result} new messages.")
