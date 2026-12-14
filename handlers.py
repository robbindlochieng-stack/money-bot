from __future__ import annotations

import csv
import io
import logging

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from . import db, jobs, utils, views
from .utils import esc, fmt

log = logging.getLogger(__name__)
HTML = ParseMode.HTML

HELP = (
    "💸 <b>Daily Money Target Bot</b>\n\n"
    "Set a daily target, then log every naira/dollar/rupee you make with one tap.\n\n"
    "<b>Logging</b>\n"
    "• Tap a quick button (+500, +1000…)\n"
    "• Or just send a number: <code>750</code>, <code>1.5k</code>, <code>2000 tip from Ade</code>\n"
    "• Negative = deduction: <code>-300 fuel</code>\n"
    "• <code>/add 500 note</code>  ·  <code>/undo</code>  ·  <code>/today</code> (log + delete)\n\n"
    "<b>Insights</b>\n"
    "• <code>/stats</code> totals, best day, streaks, 7-day chart\n"
    "• <code>/history 14</code> day-by-day hit/miss\n"
    "• <code>/export</code> CSV of everything\n\n"
    "<b>Setup</b>\n"
    "• <code>/target 7500</code>\n"
    "• <code>/currency ₦</code>  ·  <code>/timezone Africa/Lagos</code>\n"
    "• <code>/reminder 18:00</code>  ·  <code>/summary 22:00</code>  (or <code>off</code>)\n"
    "• <code>/quick 200 500 1000 2500</code> customise buttons\n"
    "• <code>/menu</code> dashboard  ·  <code>/settings</code>"
)


# ---------------- core logic ----------------
def resync_flags(uid: int, day: str) -> None:
    """Make milestone flags match reality (after undo / delete / target change),
    so crossing a milestone again re-triggers the notification."""
    row = db.ensure_day(uid, day)
    total, t = db.day_total(uid, day), row["target"]
    db.set_flags(
        uid, day,
        int(t > 0 and total >= t * 0.5),
        int(t > 0 and total >= t * 0.75),
        int(t > 0 and total >= t),
    )


def set_target(uid: int, amount: float) -> None:
    db.update_user(uid, default_target=amount)
    user = db.get_user(uid)
    day = utils.today_for(user["timezone"]).isoformat()
    db.set_day_target(uid, day, amount)  # past days keep their own target
    resync_flags(uid, day)


def apply_entry(uid: int, amount: float, note: str):
    """Record an entry. Returns (prefix_line, milestone_message_or_None)."""
    user = db.get_user(uid)
    today = utils.today_for(user["timezone"])
    day, cur = today.isoformat(), user["currency"]
    row = db.ensure_day(uid, day)
    db.add_entry(uid, day, amount, note)

    total, target = db.day_total(uid, day), row["target"]
    suffix = f" — {esc(note)}" if note else ""
    if amount >= 0:
        prefix = f"✅ <b>+{fmt(amount, cur)}</b> added{suffix}"
    else:
        prefix = f"➖ <b>{fmt(-amount, cur)}</b> deducted{suffix}"

    milestone = None
    if target > 0 and amount > 0:
        pct = total / target
        if pct >= 1 and not row["n100"]:
            db.set_flags(uid, day, 1, 1, 1)
            (streak, _), _, _ = views.streak_info(uid, today)
            milestone = (
                f"🎉🎉 <b>TARGET REACHED!</b> 🎉🎉\n"
                f"You hit {fmt(target, cur)} today"
                f"{f' (+{fmt(total - target, cur)} extra)' if total > target else ''}.\n"
                f"🔥 Streak: {streak} day{'s' if streak != 1 else ''}\n\n{utils.quote()}"
            )
        elif pct >= 0.75 and not row["n75"]:
            db.set_flags(uid, day, 1, 1, row["n100"])
            milestone = f"🔥 <b>75% done!</b> Only {fmt(target - total, cur)} to go. Push!"
        elif pct >= 0.5 and not row["n50"]:
            db.set_flags(uid, day, 1, row["n75"], row["n100"])
            milestone = f"💪 <b>Halfway there!</b> {fmt(target - total, cur)} left."
    return prefix, milestone


async def _send_dashboard(update: Update, prefix: str = "") -> None:
    text, kb = views.dashboard(update.effective_user.id, prefix)
    await update.effective_message.reply_text(text, reply_markup=kb, parse_mode=HTML)


async def _safe_edit(q, text: str, kb) -> None:
    try:
        await q.edit_message_text(text, reply_markup=kb, parse_mode=HTML)
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            raise


# ---------------- commands ----------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = db.get_user(update.effective_user.id)
    await update.message.reply_text(HELP, parse_mode=HTML)
    if user["default_target"] <= 0:
        context.user_data["awaiting"] = "target"
        await update.message.reply_text(
            "🎯 Let's start. <b>What's your daily target?</b>\nSend a number, e.g. <code>7500</code>",
            parse_mode=HTML,
        )
    else:
        await _send_dashboard(update)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(HELP, parse_mode=HTML)


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _send_dashboard(update)


async def target_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    parsed = utils.parse_amount(" ".join(context.args)) if context.args else None
    if not parsed or parsed[0] <= 0:
        context.user_data["awaiting"] = "target"
        await update.message.reply_text(
            "🎯 Send your new daily target, e.g. <code>7500</code>", parse_mode=HTML
        )
        return
    set_target(uid, parsed[0])
    cur = db.get_user(uid)["currency"]
    await _send_dashboard(update, f"🎯 Daily target set to <b>{fmt(parsed[0], cur)}</b>")


async def add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    parsed = utils.parse_amount(" ".join(context.args))
    if not parsed:
        await update.message.reply_text(
            "Usage: <code>/add 500 optional note</code>", parse_mode=HTML
        )
        return
    await _record(update, *parsed)


async def undo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    prefix = _undo(update.effective_user.id)
    await _send_dashboard(update, prefix)


async def today_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text, kb = views.log_view(update.effective_user.id)
    await update.message.reply_text(text, reply_markup=kb, parse_mode=HTML)


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text, kb = views.stats_view(update.effective_user.id)
    await update.message.reply_text(text, reply_markup=kb, parse_mode=HTML)


async def history_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        n = max(1, min(60, int(context.args[0]))) if context.args else 7
    except ValueError:
        n = 7
    text, kb = views.history_view(update.effective_user.id, n)
    await update.message.reply_text(text, reply_markup=kb, parse_mode=HTML)


async def settings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text, kb = views.settings_view(update.effective_user.id)
    await update.message.reply_text(text, reply_markup=kb, parse_mode=HTML)


async def export_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _export(context, update.effective_user.id)


async def currency_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not context.args:
        await update.message.reply_text("Usage: <code>/currency ₦</code>", parse_mode=HTML)
        return
    db.update_user(uid, currency=context.args[0][:5])
    await _send_dashboard(update, "💱 Currency updated")


async def timezone_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not context.args or not utils.valid_tz(context.args[0]):
        await update.message.reply_text(
            "Usage: <code>/timezone Africa/Lagos</code>\n"
            "Use an IANA name like Europe/London, Asia/Kolkata, America/New_York.",
            parse_mode=HTML,
        )
        return
    db.update_user(uid, timezone=context.args[0])
    jobs.schedule_user_jobs(context.job_queue, db.get_user(uid))
    await _send_dashboard(update, f"🌍 Timezone set to {esc(context.args[0])}")


async def _time_setting(update, context, field: str, label: str):
    uid = update.effective_user.id
    arg = context.args[0].lower() if context.args else ""
    if arg == "off":
        value = None
    elif utils.parse_hhmm(arg):
        h, m = utils.parse_hhmm(arg)
        value = f"{h:02d}:{m:02d}"
    else:
        cmd = "reminder" if field == "reminder_time" else "summary"
        await update.message.reply_text(
            f"Usage: <code>/{cmd} 18:00</code> (24h, your timezone) or <code>/{cmd} off</code>",
            parse_mode=HTML,
        )
        return
    db.update_user(uid, **{field: value})
    jobs.schedule_user_jobs(context.job_queue, db.get_user(uid))
    await update.message.reply_text(
        f"{label} {'set to <b>' + value + '</b>' if value else 'turned <b>off</b>'} ✅",
        parse_mode=HTML,
    )


async def reminder_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _time_setting(update, context, "reminder_time", "⏰ Reminder")


async def summary_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _time_setting(update, context, "summary_time", "🌙 Daily summary")


async def quick_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    vals = []
    for tok in " ".join(context.args).replace(",", " ").split():
        p = utils.parse_amount(tok)
        if p and p[0] > 0:
            vals.append(p[0])
    if not vals:
        await update.message.reply_text(
            "Usage: <code>/quick 200 500 1000 2500</code> (up to 9 amounts)", parse_mode=HTML
        )
        return
    db.update_user(uid, quick_amounts=",".join(f"{v:g}" for v in vals[:9]))
    await _send_dashboard(update, "⚡ Quick buttons updated")


# ---------------- shared actions ----------------
def _undo(uid: int) -> str:
    user = db.get_user(uid)
    day = utils.today_for(user["timezone"]).isoformat()
    e = db.last_entry(uid, day)
    if not e:
        return "Nothing to undo today."
    db.delete_entry(uid, e["id"])
    resync_flags(uid, day)
    return f"↩️ Removed <b>{fmt(e['amount'], user['currency'])}</b>"


async def _record(update: Update, amount: float, note: str):
    uid = update.effective_user.id
    prefix, milestone = apply_entry(uid, amount, note)
    await _send_dashboard(update, prefix)
    if milestone:
        await update.effective_message.reply_text(milestone, parse_mode=HTML)


async def _export(context, uid: int):
    rows = db.export_rows(uid)
    if not rows:
        await context.bot.send_message(uid, "Nothing to export yet.")
        return
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "time_utc", "amount", "note", "day_target"])
    for r in rows:
        w.writerow([r["day"], r["created_at"], r["amount"], r["note"], r["target"]])
    data = io.BytesIO(buf.getvalue().encode("utf-8-sig"))
    await context.bot.send_document(uid, document=data, filename="money_tracker_export.csv")


# ---------------- plain text = quick add ----------------
async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    parsed = utils.parse_amount(update.message.text)
    awaiting = context.user_data.pop("awaiting", None)

    if awaiting == "target":
        if parsed and parsed[0] > 0:
            set_target(uid, parsed[0])
            cur = db.get_user(uid)["currency"]
            await _send_dashboard(update, f"🎯 Daily target set to <b>{fmt(parsed[0], cur)}</b>")
        else:
            context.user_data["awaiting"] = "target"
            await update.message.reply_text("Please send a positive number, e.g. <code>7500</code>", parse_mode=HTML)
        return

    if not parsed:
        await update.message.reply_text(
            "Send an amount like <code>500</code> or <code>500 note</code>. /help for everything.",
            parse_mode=HTML,
        )
        return
    await _record(update, *parsed)


# ---------------- inline buttons ----------------
async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    action, _, arg = q.data.partition(":")
    toast = None

    if action == "add":
        amount = float(arg)
        prefix, milestone = apply_entry(uid, amount, "")
        text, kb = views.dashboard(uid, prefix)
        await _safe_edit(q, text, kb)
        toast = f"+{fmt(amount)} ✅"
        if milestone:
            await context.bot.send_message(uid, milestone, parse_mode=HTML)

    elif action in ("home", "refresh"):
        text, kb = views.dashboard(uid)
        await _safe_edit(q, text, kb)

    elif action == "undo":
        prefix = _undo(uid)
        text, kb = views.dashboard(uid, prefix)
        await _safe_edit(q, text, kb)

    elif action == "log":
        await _safe_edit(q, *views.log_view(uid))

    elif action == "del":
        e = db.get_entry(uid, int(arg))
        if e:
            db.delete_entry(uid, e["id"])
            resync_flags(uid, e["day"])
        await _safe_edit(q, *views.log_view(uid))
        toast = "Deleted 🗑"

    elif action == "clear":
        await _safe_edit(
            q,
            "🧹 Delete <b>all</b> of today's entries? This can't be undone.",
            InlineKeyboardMarkup(
                [[Btn("Yes, clear", callback_data="clearyes"), Btn("Cancel", callback_data="log")]]
            ),
        )

    elif action == "clearyes":
        user = db.get_user(uid)
        day = utils.today_for(user["timezone"]).isoformat()
        db.clear_day(uid, day)
        resync_flags(uid, day)
        text, kb = views.dashboard(uid, "🧹 Today's entries cleared")
        await _safe_edit(q, text, kb)

    elif action == "stats":
        await _safe_edit(q, *views.stats_view(uid))

    elif action == "hist":
        await _safe_edit(q, *views.history_view(uid, int(arg)))

    elif action == "settings":
        await _safe_edit(q, *views.settings_view(uid))

    elif action == "export":
        await _export(context, uid)

    elif action == "custom":
        await context.bot.send_message(
            uid,
            "✏️ Send the amount, e.g. <code>750</code> or <code>750 tip from Ade</code>",
            parse_mode=HTML,
        )

    elif action == "settarget":
        context.user_data["awaiting"] = "target"
        await context.bot.send_message(uid, "🎯 Send your new daily target, e.g. <code>7500</code>", parse_mode=HTML)

    await q.answer(toast)


async def on_error(update, context: ContextTypes.DEFAULT_TYPE):
    log.exception("Unhandled error", exc_info=context.error)
