"""Incrementally scrape Telegram chats into messages.json.

Each run fetches only messages newer than the last one saved for each chat.
Set "ignore": true on a chat in messages.json to skip it.
"""
import json
import os
from datetime import datetime, timezone

from telethon import TelegramClient
from telethon.utils import get_display_name

from config import API_ID, API_HASH

LOG_PATH = "messages.json"
DOWNLOAD_DIR = "downloads/"
DATE_FORMAT = "%Y/%m/%d/%H/%M/%S/%f"
DEFAULT_START = datetime(2026, 9, 1, tzinfo=timezone.utc)

client = TelegramClient("ScrapeTest1", API_ID, API_HASH)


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


async def scrape_chat(dialog, log):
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


async def app():
    message_log = load_log()
    chats_by_id = {chat["id"]: chat for chat in message_log}

    async for dialog in client.iter_dialogs():
        log = chats_by_id.get(dialog.id)
        if log is None:
            log = {"id": dialog.id, "name": dialog.name, "ignore": False, "messages": []}
            message_log.append(log)
            chats_by_id[dialog.id] = log

        if log["ignore"]:
            continue

        await scrape_chat(dialog, log)
        save_log(message_log)  # save after every chat so progress survives a crash


if __name__ == "__main__":
    with client:
        client.loop.run_until_complete(app())
