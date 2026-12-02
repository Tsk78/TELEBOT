# TELEBOT

Watches your Telegram group chats for events (workshops, talks, hackathons, sign-ups…),
uses Claude to pick out the ones that match your interests, and messages you each one
through your own Telegram bot with **Accept / Reject / Snooze** buttons.

- **Accept** → you get a calendar file (event + every deadline) and the bot reminds you
  1 day and 1 hour before each deadline and before the event starts.
- **Reject** → it's dropped.
- **Snooze** (3 hours / 1 day / 3 days) → the bot asks you again later.

## Event bot setup

1. Do the setup below (API keys, `allowed_chats.txt`).
2. In Telegram, message **@BotFather**, send `/newbot`, and put the token in `.env` as
   `TELEGRAM_BOT_TOKEN`.
3. Add a Claude API key to `.env` as `ANTHROPIC_API_KEY` (from https://platform.claude.com).
4. Copy `interests.example.txt` to `interests.txt` and describe what you care about.
5. Run `python bot.py`, open your bot in Telegram and send `/start`. It replies with your
   user ID: put it in `.env` as `TELEGRAM_OWNER_ID` and run `python bot.py` again.
   (The first run also asks for your phone number and login code to read your chats.)

The bot then checks your allowlisted group chats every `CHECK_INTERVAL_MINUTES` (default 30)
and only answers you. Commands: `/check` (check now), `/pending`, `/upcoming`.
It must keep running to send reminders: leave it open, or run it on an always-on machine.

Each check sends new group/channel messages (and poster images) to Claude. It uses
Claude Haiku 5.5 by default, which costs cents a month at normal group-chat volume; set
`CLAUDE_MODEL=claude-sonnet-5-5` in `.env` if it misses events. A batch Haiku declines is
retried once on Sonnet 5.5. Checks with no new messages cost nothing. Private chats are
never sent to Claude.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # then fill in TELEGRAM_API_ID and TELEGRAM_API_HASH from https://my.telegram.org
python teleBot.py --list                       # first run asks for your phone number and login code
cp allowed_chats.example.txt allowed_chats.txt # then add the IDs of the chats to scrape
python teleBot.py
```

## Which chats are read

Only chats listed in `allowed_chats.txt` (by ID, or by exact name). With no allowlist the
scripts refuse to run, so your DMs and other chats are never read by accident.
`--list` shows chat names and IDs only; it reads no messages.

## Files

- `bot.py` — the event bot: scrapes, finds events, notifies you, sends reminders.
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
