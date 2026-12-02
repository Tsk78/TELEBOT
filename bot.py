"""TELEBOT event bot.

Set up entirely from Telegram: send /start to your bot and it walks you through logging in,
picking the group chats to watch, and describing your interests. After that, every
CHECK_INTERVAL_MINUTES it reads those chats, asks Claude to find events of interest, and
messages you each one with Accept / Reject / Snooze buttons. Accepting sends a calendar file
and schedules reminders before deadlines and the start.
"""
import asyncio
import html
import io
import logging
import os
import re
from datetime import timedelta
from zoneinfo import ZoneInfo

import qrcode
from telethon import Button, TelegramClient, errors, events

import teleBot
from allowlist import load_allowlist
from calendar_file import build_ics
from config import API_HASH, API_ID, CHECK_INTERVAL_MINUTES, TIMEZONE, data_path, optional
from event_store import (due_for_notification, due_reminders, find_event, load_store,
                         now_utc, parse_iso, save_store, set_status)
from extract_events import extract_new_events
from settings import load_settings, update_settings

log = logging.getLogger("bot")

BOT_TOKEN = optional("TELEGRAM_BOT_TOKEN")
SETUP_CODE = optional("SETUP_CODE")           # password chosen when deploying; guards /start
ENV_OWNER_ID = int(optional("TELEGRAM_OWNER_ID", "0"))
CALENDAR_DIR = data_path("calendar")
REMINDER_CHECK_SECONDS = 60
CHATS_PER_PAGE = 8
MAX_SETUP_CODE_TRIES = 5
QR_ATTEMPTS = 6                               # each QR code is valid for about 30 seconds
SNOOZE_OPTIONS = {"3h": ("3 hours", timedelta(hours=3)),
                  "1d": ("1 day", timedelta(days=1)),
                  "3d": ("3 days", timedelta(days=3))}
HELP = ("I read the group chats you picked every {interval} minutes and send you events "
        "that match your interests.\n\n"
        "/check – check now\n/pending – events waiting for your decision\n"
        "/upcoming – events you've accepted\n/chats – change which chats I read\n"
        "/interests – change what you care about\n/pause and /resume – stop or restart checks\n"
        "/status – how things are set up\n/logout – disconnect your Telegram account")

tz = ZoneInfo(TIMEZONE)
bot = TelegramClient(data_path("bot"), API_ID, API_HASH)
store_lock = asyncio.Lock()     # every read-modify-write of events.json goes through this
check_lock = asyncio.Lock()     # one chat check at a time
user_client = None              # your own account, used to read chats

# In-memory wizard state (single owner, so one conversation at a time)
waiting_for = {"step": None}    # "setup_code" | "phone" | "code" | "password" | "interests"
login = {}                      # phone and phone_code_hash during a code login
code_tries = {}                 # sender ID -> wrong setup codes
chat_choices = []               # [(id, name)] shown in the /chats picker


def owner_id():
    return ENV_OWNER_ID or load_settings()["owner_id"]


def is_owner(sender_id):
    return bool(owner_id()) and sender_id == owner_id()


async def logged_in():
    return user_client is not None and await user_client.is_user_authorized()


async def say(text, **kwargs):
    return await bot.send_message(owner_id(), text, parse_mode="html", link_preview=False, **kwargs)


# ---------- event formatting ----------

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


# ---------- sending events and reminders ----------

async def send_for_decision(event):
    await say(format_event(event), buttons=decision_buttons(event["id"]))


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
    await bot.send_file(owner_id(), path, caption="Open this to add the event and its deadlines "
                                                  "to your calendar.")


async def run_check():
    """Read chats, find events with Claude, and send new ones. Returns a summary."""
    if check_lock.locked():
        return "A check is already running."
    async with check_lock:
        if not await logged_in():
            return "Not logged in to Telegram yet. Send /start to finish setup."
        if not load_allowlist():
            return "No chats picked yet. Send /chats to choose some."
        new_messages = await teleBot.app(user_client)
        added = await extract_new_events(lock=store_lock)
        sent = await notify_due_events()
        return f"Read {new_messages} new messages, found {len(added)} new events, sent {sent}."


async def check_loop():
    while True:
        try:
            if owner_id() and not load_settings()["paused"] and await logged_in():
                log.info(await run_check())
        except Exception:
            log.exception("Chat check failed; will try again next time")
        await asyncio.sleep(CHECK_INTERVAL_MINUTES * 60)


async def reminder_loop():
    while True:
        try:
            if owner_id():
                async with store_lock:
                    store = load_store()
                    for event, reminder in due_reminders(store):
                        reminder["sent"] = True
                        if parse_iso(reminder["due"]) < now_utc():
                            continue  # bot was offline past the deadline; skip the stale alert
                        text = (f"{html.escape(reminder['text'])}\n"
                                f"<b>At:</b> {fmt_time(reminder['due'])}")
                        if reminder.get("extra"):
                            text += f"\n{html.escape(reminder['extra'])}"
                        await say(text)
                    save_store(store)
                await notify_due_events()  # snoozed events coming due
        except Exception:
            log.exception("Reminder check failed")
        await asyncio.sleep(REMINDER_CHECK_SECONDS)


# ---------- setup wizard ----------

async def continue_setup():
    """Ask for whatever is still missing: login, then chats, then interests."""
    if not await logged_in():
        await say("<b>Step 1 of 3: connect your Telegram account</b>\n"
                  "I need to read your group chats to find events. Your login stays on your "
                  "own server. How are you reading this?",
                  buttons=[[Button.inline("💻 On a computer (scan a QR code)", "login:qr")],
                           [Button.inline("📱 Only on my phone (use a login code)", "login:code")]])
    elif not load_settings()["chats"]:
        await say("<b>Step 2 of 3: pick your chats</b>\nTap the groups and channels where "
                  "events get announced. I'll only ever read these.")
        await show_chat_picker()
    elif not load_settings()["interests"].strip():
        await ask_interests(step_label="<b>Step 3 of 3: your interests</b>\n")
    else:
        await say("🎉 <b>All set!</b> I'm checking your chats now, then every "
                  f"{CHECK_INTERVAL_MINUTES} minutes.\n\n" + HELP.format(interval=CHECK_INTERVAL_MINUTES))
        asyncio.create_task(check_and_report())


async def check_and_report():
    try:
        await say(await run_check())
    except Exception as error:
        log.exception("Check failed")
        await say(f"Check failed: {html.escape(str(error))}")


async def claim_owner(sender_id):
    update_settings(owner_id=sender_id)
    waiting_for["step"] = None
    await say("👋 Hi! This bot is now yours; it will ignore everyone else.\n"
              "Setup takes three quick steps.")
    await continue_setup()


async def login_finished():
    me = await user_client.get_me()
    waiting_for["step"] = None
    login.clear()
    await say(f"✅ Connected as <b>{html.escape(me.first_name or 'you')}</b>.")
    await continue_setup()


async def ask_password():
    waiting_for["step"] = "password"
    await say("Your account has two-step verification. Send me your <b>Telegram cloud "
              "password</b>. I'll delete your message right after using it.")


async def qr_login_flow():
    qr = await user_client.qr_login()
    for _ in range(QR_ATTEMPTS):
        image = io.BytesIO()
        qrcode.make(qr.url).save(image, format="PNG")
        image.name = "login.png"
        image.seek(0)
        shown = await bot.send_file(owner_id(), image, caption=(
            "On your <b>phone</b>, open Telegram → Settings → Devices → <b>Link Desktop Device</b>, "
            "and scan this code. A new one comes every 30 seconds."), parse_mode="html")
        try:
            await qr.wait(timeout=30)
            await shown.delete()
            await login_finished()
            return
        except errors.SessionPasswordNeededError:
            await shown.delete()
            await ask_password()
            return
        except asyncio.TimeoutError:
            await shown.delete()
            await qr.recreate()
    await say("The QR codes expired. Send /start to try again.")


async def start_code_login():
    waiting_for["step"] = "phone"
    await say("Send me your <b>phone number</b> with the country code, like <code>+65 9123 4567</code>.")


async def handle_phone(text):
    phone = re.sub(r"[^\d+]", "", text)
    try:
        sent = await user_client.send_code_request(phone)
    except errors.PhoneNumberInvalidError:
        await say("That number didn't work. Send it again with the country code, like +65 9123 4567.")
        return
    login.update(phone=phone, hash=sent.phone_code_hash)
    waiting_for["step"] = "code"
    await say("Telegram just sent you a login code (look for a message from <b>Telegram</b>).\n\n"
              "⚠️ Send it here <b>with spaces between the digits</b>, like <code>1 2 3 4 5</code>. "
              "Telegram cancels codes that are sent in a normal message.")


async def handle_code(text):
    code = re.sub(r"\D", "", text)
    try:
        await user_client.sign_in(login["phone"], code, phone_code_hash=login["hash"])
    except errors.SessionPasswordNeededError:
        await ask_password()
        return
    except errors.PhoneCodeInvalidError:
        await say("That code wasn't right. Send it again, with spaces between the digits.")
        return
    except errors.PhoneCodeExpiredError:
        await say("That code expired (this happens if it's sent without spaces). Let's get a new one.")
        await start_code_login()
        return
    await login_finished()


async def handle_password(text):
    try:
        await user_client.sign_in(password=text)
    except errors.PasswordHashInvalidError:
        await say("Wrong password. Try again.")
        return
    await login_finished()


async def show_chat_picker(page=0, message=None):
    global chat_choices
    if message is None or not chat_choices:
        chat_choices = [(d.id, d.name or "Unnamed chat") async for d in user_client.iter_dialogs()
                        if d.is_group or d.is_channel]
    chosen = load_settings()["chats"]
    pages = max(1, -(-len(chat_choices) // CHATS_PER_PAGE))
    page = min(max(page, 0), pages - 1)

    rows = []
    for chat_id, name in chat_choices[page * CHATS_PER_PAGE:(page + 1) * CHATS_PER_PAGE]:
        mark = "✅" if str(chat_id) in chosen else "▫️"
        rows.append([Button.inline(f"{mark} {name[:40]}", f"c:{chat_id}:{page}")])
    if pages > 1:
        rows.append([Button.inline("◀️", f"cp:{page - 1}"),
                     Button.inline(f"Page {page + 1}/{pages}", f"cp:{page}"),
                     Button.inline("▶️", f"cp:{page + 1}")])
    rows.append([Button.inline(f"Done ({len(chosen)} picked)", "cd")])

    text = "Tap a chat to turn it on or off. ✅ means I'll read it."
    if not chat_choices:
        text = "You aren't in any groups or channels yet. Join some, then send /chats."
    if message:
        await message.edit(text, buttons=rows)
    else:
        await say(text, buttons=rows)


async def ask_interests(step_label=""):
    waiting_for["step"] = "interests"
    current = load_settings()["interests"].strip()
    await say(step_label + "Tell me in a message what kinds of events you want to hear about, "
              "and anything you don't. For example:\n<i>Software and AI workshops, hackathons, "
              "internship talks, free food. Not sports tryouts.</i>"
              + (f"\n\nRight now: <i>{html.escape(current)}</i>" if current else ""))


# ---------- message handlers ----------

@bot.on(events.NewMessage(pattern=r"^/start"))
async def on_start(event):
    if is_owner(event.sender_id):
        await continue_setup()
    elif owner_id():
        return  # someone else's bot: stay silent
    elif SETUP_CODE:
        waiting_for["step"] = "setup_code"
        await event.reply("Hi! Send me the <b>setup code</b> you chose when you deployed this bot.",
                          parse_mode="html")
    else:
        await claim_owner(event.sender_id)


@bot.on(events.NewMessage(incoming=True,
                          func=lambda e: e.is_private and not (e.raw_text or "").startswith("/")))
async def on_text(event):
    step, text = waiting_for["step"], (event.raw_text or "").strip()

    if step == "setup_code" and not owner_id():
        tries = code_tries.get(event.sender_id, 0)
        if tries >= MAX_SETUP_CODE_TRIES:
            return
        if text == SETUP_CODE:
            await claim_owner(event.sender_id)
        else:
            code_tries[event.sender_id] = tries + 1
            await event.reply("That's not the setup code.")
        return

    if not is_owner(event.sender_id) or not step:
        return
    if step in ("phone", "code", "password"):
        try:
            await event.delete()  # don't leave login details sitting in the chat
        except Exception:
            pass
    if step == "phone":
        await handle_phone(text)
    elif step == "code":
        await handle_code(text)
    elif step == "password":
        await handle_password(text)
    elif step == "interests":
        update_settings(interests=text)
        waiting_for["step"] = None
        await say("👍 Saved your interests.")
        await continue_setup()


def owner_command(pattern):
    """Register a command that only the owner can use."""
    def register(handler):
        async def guarded(event):
            if is_owner(event.sender_id):
                await handler(event)
        bot.add_event_handler(guarded, events.NewMessage(pattern=pattern))
        return guarded
    return register


@owner_command(r"^/help")
async def on_help(event):
    await event.reply(HELP.format(interval=CHECK_INTERVAL_MINUTES))


@owner_command(r"^/check")
async def on_check(event):
    await event.reply("Checking your chats…")
    await check_and_report()


@owner_command(r"^/chats")
async def on_chats(event):
    if not await logged_in():
        await continue_setup()
    else:
        await show_chat_picker()


@owner_command(r"^/interests")
async def on_interests(event):
    await ask_interests()


@owner_command(r"^/pause")
async def on_pause(event):
    update_settings(paused=True)
    await event.reply("⏸ Paused. I won't check chats until you send /resume. "
                      "Reminders for accepted events still come.")


@owner_command(r"^/resume")
async def on_resume(event):
    update_settings(paused=False)
    await event.reply("▶️ Resumed.")
    await check_and_report()


@owner_command(r"^/status")
async def on_status(event):
    settings = load_settings()
    store = load_store()
    counts = {s: sum(e["status"] == s for e in store["events"])
              for s in ("pending", "snoozed", "accepted", "rejected")}
    me = await user_client.get_me() if await logged_in() else None
    await say(
        f"<b>Account:</b> {html.escape(me.first_name) if me else 'not connected'}\n"
        f"<b>Chats:</b> {', '.join(html.escape(n) for n in settings['chats'].values()) or 'none'}\n"
        f"<b>Interests:</b> {html.escape(settings['interests'] or 'not set')}\n"
        f"<b>Checks:</b> {'paused' if settings['paused'] else f'every {CHECK_INTERVAL_MINUTES} min'}\n"
        f"<b>Events:</b> {counts['pending']} waiting, {counts['snoozed']} snoozed, "
        f"{counts['accepted']} accepted, {counts['rejected']} rejected")


@owner_command(r"^/logout")
async def on_logout(event):
    if await logged_in():
        await user_client.log_out()
        await user_client.connect()  # ready for a fresh login
    await event.reply("Disconnected your Telegram account. Send /start to connect again.")


@owner_command(r"^/pending")
async def on_pending(event):
    pending = [e for e in load_store()["events"] if e["status"] == "pending"]
    if not pending:
        await event.reply("Nothing waiting for a decision.")
    for item in pending:
        await send_for_decision(item)


@owner_command(r"^/upcoming")
async def on_upcoming(event):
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


# ---------- button handlers ----------

@bot.on(events.CallbackQuery)
async def on_button(event):
    if not is_owner(event.sender_id):
        await event.answer("This bot isn't for you.")
        return
    parts = event.data.decode().split(":")
    kind = parts[0]

    if kind == "login":
        await event.answer()
        await event.edit("Connecting your Telegram account…", buttons=None)
        if parts[1] == "qr":
            asyncio.create_task(qr_login_flow())
        else:
            await start_code_login()
    elif kind == "c":
        chat_id, page = parts[1], int(parts[2])
        chats = load_settings()["chats"]
        if chat_id in chats:
            del chats[chat_id]
        else:
            chats[chat_id] = next((n for i, n in chat_choices if str(i) == chat_id), "Chat")
        update_settings(chats=chats)
        await event.answer()
        await show_chat_picker(page, message=event)
    elif kind == "cp":
        await event.answer()
        await show_chat_picker(int(parts[1]), message=event)
    elif kind == "cd":
        await event.answer("Saved")
        count = len(load_settings()["chats"])
        await event.edit(f"✅ I'll read {count} chat{'' if count == 1 else 's'}. "
                         "Change them any time with /chats.", buttons=None)
        await continue_setup()
    else:
        await handle_decision(event, kind, parts)


async def handle_decision(event, action, parts):
    event_id = parts[-1]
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
                         "token to your settings.")

    user_client = teleBot.make_client()
    await user_client.connect()  # login happens in the bot chat, never in the terminal
    await bot.start(bot_token=BOT_TOKEN)
    me = await bot.get_me()

    if not owner_id():
        log.info("Open https://t.me/%s and send /start to set up the bot.", me.username)
    asyncio.create_task(check_loop())
    asyncio.create_task(reminder_loop())
    log.info("TELEBOT is running as @%s", me.username)
    await bot.run_until_disconnected()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    bot.loop.run_until_complete(main())
