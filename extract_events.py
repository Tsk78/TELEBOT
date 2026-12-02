"""Use Claude to find events of interest in newly scraped group-chat messages.

Reads messages.json, sends each chat's unprocessed messages (and poster images) to Claude,
and adds the events it finds to events.json. Run on its own with `python extract_events.py`,
or let bot.py run it on a schedule.
"""
import asyncio
import base64
import logging
import mimetypes
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import anthropic
from pydantic import BaseModel

from config import CLAUDE_MODEL, TIMEZONE, data_path
from settings import load_settings
from event_store import add_events, load_store, save_store
from teleBot import DATE_FORMAT, load_log

log = logging.getLogger("extract")

# Haiku has no server-side fallback, so a batch it declines is retried once on Sonnet.
HAIKU_FALLBACK_MODEL = "claude-sonnet-5-5"
INTERESTS_PATH = data_path("interests.txt")
BATCH_SIZE = 100          # messages per Claude request
MAX_IMAGES_PER_BATCH = 8  # posters often carry the event details
MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}


class Step(BaseModel):
    step: str
    link: str | None
    deadline: str | None  # ISO 8601 with UTC offset


class Event(BaseModel):
    name: str
    start: str | None     # ISO 8601 with UTC offset
    end: str | None
    location: str | None
    description: str
    why_relevant: str
    steps: list[Step]
    source_message_ids: list[int]


class Extraction(BaseModel):
    events: list[Event]


SYSTEM_PROMPT = """You read messages from Telegram group chats and channels and find events \
the user might want to attend or act on: workshops, talks, competitions, hackathons, \
info sessions, socials, sign-ups, applications and other opportunities.

For each event, return:
- name: a short, clear title.
- start / end: ISO 8601 with the UTC offset of the user's timezone, e.g. 2026-10-08T19:30:00+08:00. \
Resolve relative dates ("this Thursday", "tmr") against the date each message was sent. \
Use null if the message gives no time.
- location, description (one or two sentences), why_relevant (one sentence tied to the user's \
interests).
- steps: things the user must do before the event, such as filling in a sign-up form, \
with the link and deadline when given. If a sign-up has no stated deadline, use null.
- source_message_ids: the IDs of the messages the event came from.

Rules:
- Only include real upcoming events or opportunities with something to attend or do. \
Skip chit-chat, announcements with nothing to act on, and events that already ended.
- When an event is posted several times or updated, return it once with the latest details.
- Skip events listed under "Already known" unless a message changes their details.
- When unsure whether the user would be interested, include it: they will accept or reject it.
- Never invent links, times or places that are not in the messages or images."""


def load_interests():
    interests = load_settings()["interests"].strip()
    if interests:
        return interests  # set in the bot with /interests
    if os.path.exists(INTERESTS_PATH):
        with open(INTERESTS_PATH, "r", encoding="utf-8") as f:
            text = f.read().strip()
            if text:
                return text
    return "Anything a university student might want to attend or sign up for."


def format_message(message, tz):
    sent = datetime.strptime(message["dateTime"], DATE_FORMAT).replace(tzinfo=timezone.utc)
    header = f"[msg {message['id']} | {sent.astimezone(tz):%a %Y-%m-%d %H:%M %Z}"
    if message.get("author"):
        header += f" | {message['author']}"
    if message.get("replyID"):
        header += f" | reply to {message['replyID']}"
    header += "]"
    if message.get("media"):
        header += f" [attachment: {os.path.basename(message['media'])}]"
    return f"{header}\n{message.get('text') or ''}".strip()


def image_block(path):
    media_type = mimetypes.guess_type(path)[0]
    if media_type not in IMAGE_TYPES or not os.path.exists(path):
        return None
    if os.path.getsize(path) > MAX_IMAGE_BYTES:
        return None
    with open(path, "rb") as f:
        data = base64.standard_b64encode(f.read()).decode("utf-8")
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}}


def build_content(chat, messages, known_events, tz):
    today = datetime.now(tz)
    known = "\n".join(f"- {e['name']} ({e.get('start') or 'no date'})" for e in known_events) or "(none)"
    text = (f"Today is {today:%A %Y-%m-%d %H:%M} ({tz.key}).\n"
            f"Chat: {chat['name']}\n\nAlready known events from this chat:\n{known}\n\n"
            "Messages, oldest first:\n\n" + "\n\n".join(format_message(m, tz) for m in messages))
    content = [{"type": "text", "text": text}]

    images = 0
    for message in messages:
        if images >= MAX_IMAGES_PER_BATCH or not message.get("media"):
            continue
        block = image_block(message["media"])
        if block:
            content += [{"type": "text", "text": f"Image attached to msg {message['id']}:"}, block]
            images += 1
    return content


async def call_claude(client, model, system, content):
    request = dict(
        model=model,
        max_tokens=16000,
        output_config={"effort": "medium"},
        system=system,
        messages=[{"role": "user", "content": content}],
        output_format=Extraction,
    )
    if model.startswith("claude-haiku"):
        return await client.messages.parse(**request)
    # Sonnet / Opus: if Claude declines, the API retries on a fallback model by itself.
    return await client.beta.messages.parse(
        **request, betas=["server-side-fallback-2026-07-01"], fallbacks="default")


async def extract_batch(client, chat, messages, known_events, interests, tz, model=None):
    model = model or CLAUDE_MODEL
    system = f"{SYSTEM_PROMPT}\n\nThe user's interests:\n{interests}"
    content = build_content(chat, messages, known_events, tz)

    response = await call_claude(client, model, system, content)
    if response.stop_reason == "refusal" and model.startswith("claude-haiku"):
        log.warning("%s declined a batch from %s; retrying on %s", model, chat["name"],
                    HAIKU_FALLBACK_MODEL)
        response = await call_claude(client, HAIKU_FALLBACK_MODEL, system, content)

    if response.stop_reason in ("refusal", "max_tokens") or response.parsed_output is None:
        log.warning("Claude stopped with %s on %s; skipping this batch", response.stop_reason, chat["name"])
        return []
    return response.parsed_output.events


async def extract_new_events(client=None, lock=None):
    """Process all unprocessed group-chat messages. Returns the newly added events.

    events.json is re-read and saved under `lock` around each batch, so decisions made in the
    bot while Claude is working are never overwritten.
    """
    client = client or anthropic.AsyncAnthropic()
    lock = lock or asyncio.Lock()
    tz = ZoneInfo(TIMEZONE)
    interests = load_interests()
    added = []

    for chat in load_log():
        if chat.get("ignore") or chat.get("type") == "private":
            continue  # events come from groups and channels, not DMs
        chat_key = str(chat["id"])

        while True:
            store = load_store()
            last_done = store["processed"].get(chat_key, 0)
            batch = [m for m in chat["messages"] if m["id"] > last_done][:BATCH_SIZE]
            if not batch:
                break
            known = [e for e in store["events"] if e.get("source", {}).get("chat_id") == chat["id"]]
            events = await extract_batch(client, chat, batch, known, interests, tz)

            async with lock:
                store = load_store()
                for event in events:
                    event = event.model_dump()
                    event["source"] = {"chat_id": chat["id"], "chat_name": chat["name"],
                                       "message_ids": event.pop("source_message_ids")}
                    added += add_events(store, [event])
                store["processed"][chat_key] = batch[-1]["id"]
                save_store(store)  # progress survives a crash between batches
            log.info("%s: %d messages read, %d events found", chat["name"], len(batch), len(events))

    return added


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    new_events = asyncio.run(extract_new_events())
    print(f"Found {len(new_events)} new events.")
    for e in new_events:
        print(f"- {e['name']} ({e.get('start') or 'no date'})")
