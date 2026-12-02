# TELEBOT

Scrapes Telegram chats into `messages.json` so announcements (events, sign-up links,
deadlines) can be turned into structured entries like `deterministoc.json`.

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

- `teleBot.py` — main scraper for allowlisted chats. Only fetches messages newer than the last saved one per chat,
  saves after every chat, and downloads photos/documents to `downloads/`.
  Set `"ignore": true` on a chat in `messages.json` to skip it.
- `test.py` — one-off exporter for allowlisted private chats and groups (100 messages per chat).
- `allowlist.py` — reads `allowed_chats.txt`.
- `reqMain.py` — helper for scraping a logged-in web portal with saved cookies.
- `config.py` — reads the API credentials from the environment / `.env`.

## Keep these out of git

`*.session` files are logins to your Telegram account, `.env` holds your API keys, and
`messages.json` holds other people's messages. All are listed in `.gitignore`.
