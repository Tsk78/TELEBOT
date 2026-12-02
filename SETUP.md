# Set up your own TELEBOT (no coding needed)

TELEBOT reads the Telegram group chats you pick, finds events you'd care about, and
messages you each one with **Accept / Reject / Snooze** buttons. Accepted events come with
a calendar file and reminders before every deadline.

You get your **own private copy**: it runs on your own small server, and nobody else ever
sees your Telegram login or your chats.

**Time:** about 20 minutes. **Cost:** about US$7.25 a month for the server, plus a few cents a
month for the AI (Claude). You'll need a payment card for both.

---

## Part 1: Collect five things

Open a notes app and paste each of these in as you go.

### 1. A bot token (2 minutes)
1. In Telegram, search for **@BotFather** (it has a blue tick) and open it.
2. Send `/newbot`.
3. Give your bot a name (anything, like "My Event Finder") and a username ending in `bot`
   (like `alex_events_bot`).
4. BotFather replies with a **token** that looks like `123456789:AAH...`. Copy it.
   Keep it secret: anyone with it controls your bot.

### 2. Telegram API ID and API hash (3 minutes)
These let your copy read your chats.
1. Go to **https://my.telegram.org** and log in with your phone number. Telegram sends the
   code to your Telegram app.
2. Click **API development tools**.
3. Fill in the form: App title `TELEBOT`, Short name `telebot`, Platform **Other**. The other
   fields can stay empty. Click **Create application**.
4. Copy the **App api_id** (a number) and **App api_hash** (letters and numbers).
   Keep the hash secret.

### 3. A Claude API key (5 minutes)
Claude is the AI that reads messages and spots events.
1. Go to **https://platform.claude.com** and sign up.
2. Under **Billing**, add a payment card and buy a small amount of credit (US$5 lasts a long time).
3. Under **API keys**, click **Create key**, name it `telebot`, and copy the key (starts with `sk-ant-`).

### 4. A setup code
Make up a password, like `purple-tiger-42`. You'll send it to your bot once to prove it's yours.

### 5. Your timezone
For example `Asia/Singapore`, `Europe/London` or `America/New_York`
([full list](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones), "TZ identifier" column).

---

## Part 2: Start your server (5 minutes)

1. Click this button:

   [![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Tsk78/TELEBOT)

2. Sign up for Render (signing in with Google or GitHub is quickest) and add a payment card.
3. Render shows a form. Paste in what you collected:

   | Field | What to paste |
   |---|---|
   | `TELEGRAM_BOT_TOKEN` | the token from BotFather |
   | `TELEGRAM_API_ID` | the api_id number |
   | `TELEGRAM_API_HASH` | the api_hash |
   | `ANTHROPIC_API_KEY` | the Claude key (`sk-ant-...`) |
   | `SETUP_CODE` | the password you made up |
   | `TIMEZONE` | your timezone (change it if you're not in Singapore) |

4. Click **Apply** / **Deploy**. Wait until it says **Live** (a few minutes).

---

## Part 3: Finish in Telegram (5 minutes)

1. Open your bot in Telegram (search for the username you picked) and tap **Start**.
2. Send your **setup code**. The bot is now yours and ignores everyone else.
3. **Connect your account.** The bot asks how you're reading:
   - **On a computer:** it shows a QR code. On your phone, open Telegram → **Settings →
     Devices → Link Desktop Device** and scan it.
   - **Only on your phone:** send your phone number, then the login code Telegram sends you,
     **typed with spaces between the digits** (like `1 2 3 4 5`). Telegram cancels codes
     sent in a normal message.
   - If you have two-step verification, the bot asks for that password too and deletes your
     message right away.
4. **Pick your chats.** Tap the groups and channels where events get announced (✅ = on),
   then tap **Done**. Your private chats are never read.
5. **Describe your interests** in one message, like *"AI and coding workshops, hackathons,
   internship talks, free food. Not sports."*

That's it! The bot checks your chats now and every 30 minutes after that.

---

## Using it

When an event comes in, tap a button:
- **✅ Accept:** you get a calendar file (tap it to add the event and deadlines to your
  calendar), and reminders 1 day and 1 hour before each deadline and the start.
- **❌ Reject:** it's dropped.
- **💤 Snooze:** the bot asks again in 3 hours, 1 day or 3 days.

| Command | What it does |
|---|---|
| `/check` | Check your chats right now |
| `/pending` | Show events you haven't decided on |
| `/upcoming` | List events you've accepted |
| `/chats` | Change which chats are read |
| `/interests` | Change what you care about |
| `/pause` / `/resume` | Stop or restart checking (reminders still come) |
| `/status` | See how everything is set up |
| `/logout` | Disconnect your Telegram account |

## How often it checks

- **Chats:** every **30 minutes**, plus right away when the bot starts, when you finish
  setup, when you send `/check`, and when you send `/resume`. Nothing is checked while paused.
- **Reminders and snoozed events:** every minute, so they arrive within about a minute of
  their time.

**To change it:** in Render, open your service → **Environment**, set
`CHECK_INTERVAL_MINUTES` to the number of minutes you want, and save (the bot restarts by
itself).

- **30 minutes** suits most people: events are usually announced days ahead.
- **10–15 minutes** if your groups post same-day sign-ups that fill up fast.
- **Not below 5 minutes.** Each check reads every chat you picked, and checking very often
  can make Telegram temporarily slow your account down.

Checking more often barely changes the AI cost: a check with no new messages doesn't use
Claude at all.

## Something wrong?

- **The bot doesn't reply:** in Render, open your service and check it says **Live**. Open
  **Logs** to see errors.
- **"Not logged in":** send `/start` and connect your account again.
- **It misses events:** make sure the chat is ✅ in `/chats`, and make your `/interests`
  broader. For a smarter (pricier) AI, change `CLAUDE_MODEL` in Render's **Environment**
  tab to `claude-sonnet-5-5`.
- **"Check failed … credit balance":** add credit at platform.claude.com.

## Stopping for good

1. Send `/logout` to your bot.
2. In Render, delete the service (this deletes all its data).
3. In Telegram, check **Settings → Devices** and end any session you don't recognise.
