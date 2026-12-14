import logging

from telegram import BotCommand, Update
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CallbackQueryHandler,
    CommandHandler,
    MessageHandler,
    TypeHandler,
    filters,
)

from bot import config, db, handlers, jobs

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)


async def gatekeeper(update: Update, context):
    """If ALLOWED_USER_IDS is set, silently ignore everyone else."""
    if not config.ALLOWED_USER_IDS:
        return
    user = update.effective_user
    if user is None or user.id not in config.ALLOWED_USER_IDS:
        raise ApplicationHandlerStop


async def post_init(app: Application) -> None:
    for u in db.all_users():
        jobs.schedule_user_jobs(app.job_queue, u)
    await app.bot.set_my_commands(
        [
            BotCommand("menu", "Show today's dashboard"),
            BotCommand("add", "Add an amount: /add 500 note"),
            BotCommand("undo", "Remove last entry"),
            BotCommand("today", "Today's log (delete entries)"),
            BotCommand("stats", "Totals, streaks, 7-day chart"),
            BotCommand("history", "Day-by-day history"),
            BotCommand("target", "Set daily target"),
            BotCommand("reminder", "Daily reminder time"),
            BotCommand("summary", "Nightly summary time"),
            BotCommand("timezone", "Set timezone"),
            BotCommand("currency", "Set currency symbol"),
            BotCommand("quick", "Customise quick buttons"),
            BotCommand("export", "Export CSV"),
            BotCommand("settings", "View settings"),
            BotCommand("help", "How to use"),
        ]
    )


def main() -> None:
    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN is missing. Copy .env.example to .env and fill it in.")

    db.init()
    app = Application.builder().token(config.BOT_TOKEN).post_init(post_init).build()

    app.add_handler(TypeHandler(Update, gatekeeper), group=-1)

    for name, fn in [
        ("start", handlers.start),
        ("help", handlers.help_cmd),
        ("menu", handlers.menu),
        ("target", handlers.target_cmd),
        ("add", handlers.add_cmd),
        ("undo", handlers.undo_cmd),
        ("today", handlers.today_cmd),
        ("stats", handlers.stats_cmd),
        ("history", handlers.history_cmd),
        ("settings", handlers.settings_cmd),
        ("export", handlers.export_cmd),
        ("currency", handlers.currency_cmd),
        ("timezone", handlers.timezone_cmd),
        ("reminder", handlers.reminder_cmd),
        ("summary", handlers.summary_cmd),
        ("quick", handlers.quick_cmd),
    ]:
        app.add_handler(CommandHandler(name, fn))

    app.add_handler(CallbackQueryHandler(handlers.on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handlers.on_text))
    app.add_error_handler(handlers.on_error)

    logging.info("Bot is running. Press Ctrl+C to stop.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
