# TELEBOT

Watches your Telegram group chats for events (workshops, talks, hackathons, sign-ups…),
uses Claude to pick out the ones that match your interests, and messages you each one
through your own Telegram bot with **Accept / Reject / Snooze** buttons.

- **Accept** → you get a calendar file (event + every deadline) and the bot reminds you
  1 day and 1 hour before each deadline and before the event starts.
- **Reject** → it's dropped.
- **Snooze** (3 hours / 1 day / 3 days) → the bot asks you again later.

## Set it up

**No coding experience? Follow [SETUP.md](SETUP.md)**: about 20 minutes, all in a browser
and Telegram. You get your own private copy on a small server (about US$7/month).

**Running it on your own computer instead:**
1. `pip install -r requirements.txt`
2. Copy `.env.example` to `.env` and fill in the values (SETUP.md explains where to get each).
3. `python bot.py`, then open your bot in Telegram and send `/start`. Everything else
   (logging in, picking chats, interests) happens in the chat.

The bot only answers its owner. Commands: `/check`, `/pending`, `/upcoming`, `/chats`,
`/interests`, `/pause`, `/resume`, `/status`, `/logout`.
It must keep running to send reminders.

**How often it checks:** chats every `CHECK_INTERVAL_MINUTES` (default 30), plus
immediately on startup, after setup, on `/check` and on `/resume`; nothing while paused.
Reminders and snoozed events are checked every minute. 10–60 minutes is a sensible range:
going below about 5 minutes across many chats risks Telegram rate limits, and the Claude
cost barely changes because checks with no new messages don't call Claude.

Each check sends new group/channel messages (and poster images) to Claude. It uses
Claude Haiku 5.5 by default, which costs cents a month at normal group-chat volume; set
`CLAUDE_MODEL=claude-sonnet-5-5` in `.env` if it misses events. A batch Haiku declines is
retried once on Sonnet 5.5. Checks with no new messages cost nothing. Private chats are
never sent to Claude.

## Using the scraper on its own (advanced)

```bash
pip install -r requirements.txt
cp .env.example .env   # then fill in TELEGRAM_API_ID and TELEGRAM_API_HASH from https://my.telegram.org
python teleBot.py --list                       # first run asks for your phone number and login code
cp allowed_chats.example.txt allowed_chats.txt # then add the IDs of the chats to scrape
python teleBot.py
```

## Which chats are read

Only chats picked in the bot with `/chats`, plus any listed in `allowed_chats.txt` (by ID or
exact name). With no allowlist the
scripts refuse to run, so your DMs and other chats are never read by accident.
`--list` shows chat names and IDs only; it reads no messages.

## Files

- `bot.py` — the event bot: setup chat, scraping, event alerts, reminders.
- `settings.py` — `settings.json`: owner, chats and interests chosen in the setup chat.
- `Dockerfile`, `render.yaml` — one-click server deploy (see SETUP.md).
- `extract_events.py` — asks Claude to find events in new messages (also runs on its own).
- `event_store.py` — `events.json`: found events, your decisions and reminders.
- `calendar_file.py` — builds the `.ics` file sent when you accept.
- `teleBot.py` — main scraper for allowlisted chats. Only fetches messages newer than the last saved one per chat,
  saves after every chat, and downloads photos/documents to `downloads/`.
  Set `"ignore": true` on a chat in `messages.json` to skip it.
- `test.py` — one-off exporter for allowlisted private chats and groups (100 messages per chat).
- `allowlist.py` — reads `allowed_chats.txt`.
- `reqMain.py` — helper for scraping a logged-in web portal with saved cookies.
- `config.py` — reads the API credentials from the environment / `.env`.

## Keep these out of git

`*.session` files are logins to your Telegram account (and your bot), `.env` holds your
API keys, and `messages.json` / `events.json` hold other people's messages. All are listed
in `.gitignore`.
