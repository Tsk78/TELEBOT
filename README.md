# TELEBOT

Scrapes Telegram chats into `messages.json` so announcements (events, sign-up links,
deadlines) can be turned into structured entries like `deterministoc.json`.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # then fill in TELEGRAM_API_ID and TELEGRAM_API_HASH from https://my.telegram.org
python teleBot.py      # first run asks for your phone number and login code
```

## Files

- `teleBot.py` — main scraper. Only fetches messages newer than the last saved one per chat,
  saves after every chat, and downloads photos/documents to `downloads/`.
  Set `"ignore": true` on a chat in `messages.json` to skip it.
- `test.py` — one-off exporter for private chats and groups (100 messages per chat).
- `reqMain.py` — helper for scraping a logged-in web portal with saved cookies.
- `config.py` — reads the API credentials from the environment / `.env`.

## Keep these out of git

`*.session` files are logins to your Telegram account, `.env` holds your API keys, and
`messages.json` holds other people's messages. All are listed in `.gitignore`.
