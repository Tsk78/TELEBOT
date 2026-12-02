"""TELEBOT event bot.

Every CHECK_INTERVAL_MINUTES it scrapes your allowlisted chats, asks Claude to find events
of interest, and messages you each one with Accept / Reject / Snooze buttons.
Accepting sends a calendar file and schedules reminders before deadlines and the start.

Commands (only you can use them): /check  /pending  /upcoming  /help
"""
import asyncio
import html
import logging
import os
from datetime import timedelta
from zoneinfo import ZoneInfo

from telethon import Button, TelegramClient, events

import teleBot
from allowlist import load_allowlist
from calendar_file import build_ics
from config import API_HASH, API_ID, CHECK_INTERVAL_MINUTES, TIMEZONE, optional
from event_store import (due_for_notification, due_reminders, find_event, load_store,
                         now_utc, parse_iso, save_store, set_status)
from extract_events import extract_new_events

log = logging.getLogger("bot")

BOT_TOKEN = optional("TELEGRAM_BOT_TOKEN")
OWNER_ID = int(optional("TELEGRAM_OWNER_ID", "0"))
CALENDAR_DIR = "calendar"
REMINDER_CHECK_SECONDS = 60
SNOOZE_OPTIONS = {"3h": ("3 hours", timedelta(hours=3)),
                  "1d": ("1 day", timedelta(days=1)),
                  "3d": ("3 days", timedelta(days=3))}
HELP = ("I check your allowlisted group chats every {interval} minutes and send you events "
        "I find.\n\n/check – check chats now\n/pending – resend events you haven't decided on\n"
        "/upcoming – events you've accepted")

tz = ZoneInfo(TIMEZONE)
bot = TelegramClient("bot", API_ID, API_HASH)
store_lock = asyncio.Lock()     # every read-modify-write of events.json goes through this
check_lock = asyncio.Lock()     # one chat check at a time
user_client = None


# ---------- formatting ----------

def fmt_time(iso):
    when = parse_iso(iso)
    if not when:
        return None
    when = when.astimezone(tz)
    hour = when.hour % 12 or 12  # portable: %-I doesn't work on Windows
    return f"{when:%a} {when.day} {when:%b}, {hour}:{when:%M %p}"


def format_event(event, status_line=None):
    e = lambda text: html.escape(str(text))
    lines = [f"🗓 <b>{e(event['name'])}</b>"]
    start, end = fmt_time(event.get("start")), fmt_time(event.get("end"))
    if start:
        lines.append(f"<b>When:</b> {start}" + (f" – {end}" if end else ""))
    if event.get("location"):
        lines.append(f"<b>Where:</b> {e(event['location'])}")
    lines.append("")
    lines.append(e(event.get("description", "")))
    if event.get("why_relevant"):
        lines.append(f"<i>Why you might care: {e(event['why_relevant'])}</i>")
    if event.get("steps"):
        lines.append("\n<b>To do:</b>")
        for step in event["steps"]:
            line = f"• {e(step['step'])}"
            if step.get("deadline"):
                line += f" — by {fmt_time(step['deadline'])}"
            if step.get("link"):
                line += f"\n   {e(step['link'])}"
            lines.append(line)
    lines.append(f"\n<i>From: {e(event.get('source', {}).get('chat_name', 'unknown chat'))}</i>")
    if status_line:
        lines.append(f"\n<b>{status_line}</b>")
    return "\n".join(lines)


def decision_buttons(event_id):
    return [
        [Button.inline("✅ Accept", f"a:{event_id}"), Button.inline("❌ Reject", f"r:{event_id}")],
        [Button.inline(f"💤 {label}", f"s:{key}:{event_id}")
         for key, (label, _) in SNOOZE_OPTIONS.items()],
    ]


# ---------- sending ----------

async def send_for_decision(event):
    await bot.send_message(OWNER_ID, format_event(event), parse_mode="html",
                           buttons=decision_buttons(event["id"]), link_preview=False)


async def notify_due_events():
    async with store_lock:
        store = load_store()
        due = due_for_notification(store)
        for event in due:
            await send_for_decision(event)
            event["status"] = "pending"
        save_store(store)
    return len(due)


async def send_calendar_file(event):
    os.makedirs(CALENDAR_DIR, exist_ok=True)
    path = os.path.join(CALENDAR_DIR, f"{event['id']}.ics")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(build_ics(event))
    await bot.send_file(OWNER_ID, path, caption="Open this to add the event and its deadlines "
                                               "to your calendar.")


# ---------- background loops ----------

async def run_check():
    """Scrape chats, extract events with Claude, and send new ones. Returns a summary."""
    if check_lock.locked():
        return "A check is already running."
    async with check_lock:
        if not load_allowlist():
            return "No chats are allowlisted yet. Add chat IDs to allowed_chats.txt."
        new_messages = await teleBot.app(user_client)
        added = await extract_new_events(lock=store_lock)
        sent = await notify_due_events()
        return f"Read {new_messages} new messages, found {len(added)} new events, sent {sent}."


async def check_loop():
    while True:
        try:
            log.info(await run_check())
        except Exception:
            log.exception("Chat check failed; will try again next time")
        await asyncio.sleep(CHECK_INTERVAL_MINUTES * 60)


async def reminder_loop():
    while True:
        try:
            async with store_lock:
                store = load_store()
                for event, reminder in due_reminders(store):
                    reminder["sent"] = True
                    if parse_iso(reminder["due"]) < now_utc():
                        continue  # bot was offline past the deadline; don't send a stale alert
                    text = f"{html.escape(reminder['text'])}\n<b>At:</b> {fmt_time(reminder['due'])}"
                    if reminder.get("extra"):
                        text += f"\n{html.escape(reminder['extra'])}"
                    await bot.send_message(OWNER_ID, text, parse_mode="html", link_preview=False)
                save_store(store)
            # snoozed events coming due are sent here too, without waiting for the next check
            await notify_due_events()
        except Exception:
            log.exception("Reminder check failed")
        await asyncio.sleep(REMINDER_CHECK_SECONDS)


# ---------- handlers ----------

def is_owner(event):
    return OWNER_ID and event.sender_id == OWNER_ID


@bot.on(events.NewMessage(pattern=r"^/start|^/help"))
async def on_start(event):
    if not OWNER_ID:
        await event.reply(f"Your Telegram ID is {event.sender_id}. Put TELEGRAM_OWNER_ID="
                          f"{event.sender_id} in .env and restart the bot.")
    elif is_owner(event):
        await event.reply(HELP.format(interval=CHECK_INTERVAL_MINUTES))


@bot.on(events.NewMessage(pattern=r"^/check"))
async def on_check(event):
    if not is_owner(event):
        return
    await event.reply("Checking your chats…")
    try:
        await event.reply(await run_check())
    except Exception as error:
        log.exception("Manual check failed")
        await event.reply(f"Check failed: {error}")


@bot.on(events.NewMessage(pattern=r"^/pending"))
async def on_pending(event):
    if not is_owner(event):
        return
    pending = [e for e in load_store()["events"] if e["status"] == "pending"]
    if not pending:
        await event.reply("Nothing waiting for a decision.")
    for item in pending:
        await send_for_decision(item)


@bot.on(events.NewMessage(pattern=r"^/upcoming"))
async def on_upcoming(event):
    if not is_owner(event):
        return
    now = now_utc()
    accepted = [e for e in load_store()["events"] if e["status"] == "accepted"
                and (parse_iso(e.get("start")) or now) >= now]
    accepted.sort(key=lambda e: e.get("start") or "")
    if not accepted:
        await event.reply("No upcoming accepted events.")
        return
    lines = [f"• <b>{html.escape(e['name'])}</b> — {fmt_time(e.get('start')) or 'time TBC'}"
             for e in accepted]
    await event.reply("\n".join(lines), parse_mode="html")


@bot.on(events.CallbackQuery)
async def on_button(event):
    if not is_owner(event):
        await event.answer("This bot isn't for you.")
        return

    parts = event.data.decode().split(":")
    action, event_id = parts[0], parts[-1]

    async with store_lock:
        store = load_store()
        item = find_event(store, event_id)
        if item is None or item["status"] not in ("pending", "snoozed"):
            await event.answer("Already decided.")
            return
        if action == "a":
            item = set_status(store, event_id, "accepted")
            status_line = f"✅ Accepted — {len(item['reminders'])} reminders set"
        elif action == "r":
            item = set_status(store, event_id, "rejected")
            status_line = "❌ Rejected"
        else:
            label, delta = SNOOZE_OPTIONS[parts[1]]
            item = set_status(store, event_id, "snoozed", snooze_for=delta)
            status_line = f"💤 Snoozed for {label}"
        save_store(store)

    await event.edit(format_event(item, status_line), parse_mode="html", buttons=None,
                     link_preview=False)
    await event.answer(status_line)
    if action == "a":
        await send_calendar_file(item)


# ---------- main ----------

async def main():
    global user_client
    if not BOT_TOKEN:
        raise SystemExit("Missing TELEGRAM_BOT_TOKEN. Create a bot with @BotFather and add the "
                         "token to .env.")

    if OWNER_ID:
        # Your own account, used to read the allowlisted chats (asks for a login code once).
        user_client = teleBot.make_client()
        await user_client.start()

    await bot.start(bot_token=BOT_TOKEN)

    if not OWNER_ID:
        print("TELEGRAM_OWNER_ID is not set. Send /start to your bot to get your ID.")
    else:
        asyncio.create_task(check_loop())
        asyncio.create_task(reminder_loop())
        await bot.send_message(OWNER_ID, "TELEBOT is running. " +
                               HELP.format(interval=CHECK_INTERVAL_MINUTES))
    await bot.run_until_disconnected()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    bot.loop.run_until_complete(main())
