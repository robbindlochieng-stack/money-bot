# 💸 Daily Money Target Bot (Telegram)

Set a daily target (e.g. 7500), tap to add every amount you earn, and watch the progress bar fill up until you hit it.

## Setup (5 minutes)

1. Open Telegram → **@BotFather** → `/newbot` → copy the **token**.
2. Message **@userinfobot** to get your numeric **user ID**.
3. ```bash
   cp .env.example .env      # then fill BOT_TOKEN and ALLOWED_USER_IDS
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   python main.py
   ```
4. Open your bot in Telegram → `/start` → send your target (e.g. `7500`).

Docker: `docker compose up -d --build` (data persists in `./data`).

## Features

| Feature | How |
|---|---|
| Daily target + live progress bar | `/target 7500` |
| One-tap quick add | Buttons: +100 +500 +1000 +2000 +5000 (change with `/quick`) |
| Type any amount | Send `750`, `1.5k`, `2000 tip from Ade` |
| Deductions | `-300 fuel` |
| Undo / delete any entry / clear day | `/undo`, `/today` |
| Milestone alerts | 50%, 75% and 🎉 target reached (re-arm if you undo) |
| Extra beyond target | Shown as "+X extra 🚀" |
| Pace meter | "You need X/hr for the rest of the day" |
| Streaks | Current + best streak of target-hit days |
| Stats | Week, month, all-time, average, best day, 7-day chart, 30-day hit rate |
| History | `/history 14` ✅/❌ per day |
| Reminder | `/reminder 18:00`, only fires if you haven't hit target yet |
| Nightly summary | `/summary 22:00` (Sundays include a weekly recap) |
| Timezone & currency | `/timezone Africa/Lagos`, `/currency ₦` |
| CSV export | `/export` |
| Privacy lock | `ALLOWED_USER_IDS` in `.env` |

Changing your target only affects today onward; past days keep the target they had, so history stays accurate.

## Project layout

```
main.py            entry point, handler wiring, access lock
bot/config.py      env settings
bot/db.py          SQLite layer (users, days, entries)
bot/handlers.py    commands, buttons, quick-add logic
bot/views.py       message text + keyboards
bot/jobs.py        scheduled reminders / summaries
bot/stats.py       streak logic
bot/utils.py       parsing, formatting, timezones
```

## Ideas to extend

Per-weekday targets, income categories (`#tips`), weekly/monthly targets, multi-currency, a web dashboard reading the same SQLite file.
