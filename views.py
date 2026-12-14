"""Builds message text + inline keyboards. No Telegram I/O happens here."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup

from . import db, stats, utils
from .utils import bar, esc, fmt

HOME_ROW = [Btn("🏠 Home", callback_data="home")]


def _ctx(uid: int):
    user = db.get_user(uid)
    return user, utils.today_for(user["timezone"])


def streak_info(uid: int, today: date):
    totals = db.range_totals(uid)
    hits = {
        date.fromisoformat(d)
        for d, v in totals.items()
        if v["target"] > 0 and v["total"] >= v["target"]
    }
    return stats.streaks(hits, today), totals, hits


def quick_amounts(user: dict) -> list[float]:
    out = []
    for p in user["quick_amounts"].split(","):
        try:
            out.append(float(p))
        except ValueError:
            pass
    return out


def main_keyboard(user: dict) -> InlineKeyboardMarkup:
    btns = [
        Btn(f"+{utils.fmt(a)}", callback_data=f"add:{a:g}") for a in quick_amounts(user)
    ]
    rows = [btns[i : i + 3] for i in range(0, len(btns), 3)]
    rows.append(
        [
            Btn("✏️ Custom", callback_data="custom"),
            Btn("↩️ Undo", callback_data="undo"),
            Btn("📋 Log", callback_data="log"),
        ]
    )
    rows.append(
        [
            Btn("🔄 Refresh", callback_data="home"),
            Btn("📊 Stats", callback_data="stats"),
            Btn("⚙️ Settings", callback_data="settings"),
        ]
    )
    return InlineKeyboardMarkup(rows)


# ---------------- dashboard ----------------
def dashboard(uid: int, prefix: str = ""):
    user, today = _ctx(uid)
    day = today.isoformat()
    row = db.ensure_day(uid, day)
    total = db.day_total(uid, day)
    target, cur = row["target"], user["currency"]
    n = len(db.entries_for_day(uid, day))
    (cur_streak, _), _, _ = streak_info(uid, today)

    L = []
    if prefix:
        L += [prefix, ""]
    L.append(f"📅 <b>{today.strftime('%A, %d %b %Y')}</b>\n")

    if target <= 0:
        L.append("🎯 No target set yet. Tap ⚙️ Settings or send <code>/target 7500</code>")
        L.append(f"💰 Earned today: <b>{fmt(total, cur)}</b>")
    else:
        pct = total / target * 100
        L.append(f"🎯 Target: <b>{fmt(target, cur)}</b>")
        L.append(f"💰 Earned: <b>{fmt(total, cur)}</b>")
        L.append(f"{bar(pct)} {pct:.0f}%")
        if total >= target:
            extra = total - target
            L.append(
                "✅ <b>Target reached!</b>"
                + (f" +{fmt(extra, cur)} extra 🚀" if extra > 0 else "")
            )
        else:
            remaining = target - total
            L.append(f"⏳ Remaining: <b>{fmt(remaining, cur)}</b>")
            now = utils.now_in(user["timezone"])
            hours_left = 24 - now.hour - now.minute / 60
            if hours_left >= 1:
                L.append(
                    f"⚡ Pace needed: {fmt(remaining / hours_left, cur)}/hr "
                    f"({hours_left:.0f}h left)"
                )

    L.append(f"🧾 Entries: {n}" + (f" · avg {fmt(total / n, cur)}" if n else ""))
    if cur_streak:
        L.append(f"🔥 Streak: {cur_streak} day{'s' if cur_streak != 1 else ''}")
    L.append("\n<i>Tip: just send a number like</i> <code>750</code> <i>or</i> <code>750 tip</code>")
    return "\n".join(L), main_keyboard(user)


# ---------------- today's log ----------------
def log_view(uid: int):
    user, today = _ctx(uid)
    day, cur = today.isoformat(), user["currency"]
    tz = ZoneInfo(user["timezone"])
    entries = db.entries_for_day(uid, day)
    if not entries:
        return "📋 No entries yet today.", InlineKeyboardMarkup([HOME_ROW])

    L = [f"📋 <b>Today's log</b> ({today.strftime('%d %b')})\n"]
    for i, e in enumerate(entries, 1):
        t = datetime.fromisoformat(e["created_at"]).astimezone(tz).strftime("%H:%M")
        note = f" — {esc(e['note'])}" if e["note"] else ""
        L.append(f"{i}. <code>{t}</code>  <b>{fmt(e['amount'], cur)}</b>{note}")
    L.append(f"\n💰 Total: <b>{fmt(sum(e['amount'] for e in entries), cur)}</b>")
    L.append("<i>Tap a number below to delete that entry.</i>")

    recent = list(enumerate(entries, 1))[-8:]
    btns = [Btn(f"🗑 {i}", callback_data=f"del:{e['id']}") for i, e in recent]
    rows = [btns[i : i + 4] for i in range(0, len(btns), 4)]
    rows.append(
        [Btn("🧹 Clear today", callback_data="clear"), HOME_ROW[0]]
    )
    return "\n".join(L), InlineKeyboardMarkup(rows)


# ---------------- stats ----------------
def stats_view(uid: int):
    user, today = _ctx(uid)
    cur = user["currency"]
    (cur_streak, best_streak), totals, hits = streak_info(uid, today)
    iso = today.isoformat()

    def since(start: date) -> float:
        return sum(v["total"] for d, v in totals.items() if date.fromisoformat(d) >= start)

    week = since(today - timedelta(days=today.weekday()))
    month = since(today.replace(day=1))
    all_total = sum(v["total"] for v in totals.values())
    active = sum(1 for v in totals.values() if v["total"] > 0)
    last30 = sum(1 for h in hits if (today - h).days < 30)

    L = ["📊 <b>Your stats</b>\n"]
    t = totals.get(iso, {"total": 0, "target": user["default_target"]})
    L.append(f"Today: <b>{fmt(t['total'], cur)}</b> / {fmt(t['target'], cur)}")
    L.append(f"This week: <b>{fmt(week, cur)}</b>")
    L.append(f"This month: <b>{fmt(month, cur)}</b>")
    L.append(f"All time: <b>{fmt(all_total, cur)}</b> over {active} active day{"s" if active != 1 else ""}")
    if active:
        L.append(f"Daily average: <b>{fmt(all_total / active, cur)}</b>")
        bd, bv = max(totals.items(), key=lambda kv: kv[1]["total"])
        L.append(
            f"🏆 Best day: <b>{fmt(bv['total'], cur)}</b> "
            f"({date.fromisoformat(bd).strftime('%d %b %Y')})"
        )
    L.append(f"🔥 Streak: <b>{cur_streak}</b> (best {best_streak})")
    L.append(f"🎯 Target hit: <b>{last30}/30</b> days (last 30)")

    L.append("\n<b>Last 7 days</b>")
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        v = totals.get(d.isoformat())
        tot = v["total"] if v else 0
        tgt = v["target"] if v else user["default_target"]
        pct = tot / tgt * 100 if tgt > 0 else 0
        mark = "✅" if tgt > 0 and tot >= tgt else ""
        L.append(f"<code>{d.strftime('%a %d')}</code> {bar(pct, 8)} {fmt(tot, cur)} {mark}")

    kb = InlineKeyboardMarkup(
        [
            [
                Btn("📆 7 days", callback_data="hist:7"),
                Btn("📆 30 days", callback_data="hist:30"),
                Btn("⬇️ CSV", callback_data="export"),
            ],
            HOME_ROW,
        ]
    )
    return "\n".join(L), kb


def history_view(uid: int, n: int = 7):
    user, today = _ctx(uid)
    cur = user["currency"]
    totals = db.range_totals(uid, (today - timedelta(days=n - 1)).isoformat())
    L = [f"📆 <b>Last {n} days</b>\n"]
    grand = 0.0
    for i in range(n):
        d = today - timedelta(days=i)
        v = totals.get(d.isoformat())
        if v:
            grand += v["total"]
            ok = v["target"] > 0 and v["total"] >= v["target"]
            L.append(
                f"{'✅' if ok else '❌'} {d.strftime('%a %d %b')} — "
                f"{fmt(v['total'], cur)} / {fmt(v['target'], cur)}"
            )
        else:
            L.append(f"❌ {d.strftime('%a %d %b')} — no entries")
    L.append(f"\n💰 Total: <b>{fmt(grand, cur)}</b>  ·  avg/day {fmt(grand / n, cur)}")
    return "\n".join(L), InlineKeyboardMarkup([[Btn("📊 Stats", callback_data="stats"), HOME_ROW[0]]])


# ---------------- settings ----------------
def settings_view(uid: int):
    u = db.get_user(uid)
    cur = u["currency"]
    qa = ", ".join(utils.fmt(a) for a in quick_amounts(u))
    text = (
        "⚙️ <b>Settings</b>\n\n"
        f"🎯 Daily target: <b>{fmt(u['default_target'], cur)}</b>\n"
        f"💱 Currency: <b>{esc(cur)}</b>\n"
        f"🌍 Timezone: <b>{u['timezone']}</b>\n"
        f"⏰ Reminder: <b>{u['reminder_time'] or 'off'}</b>\n"
        f"🌙 Daily summary: <b>{u['summary_time'] or 'off'}</b>\n"
        f"⚡ Quick buttons: <b>{qa}</b>\n\n"
        "<b>Change with:</b>\n"
        "<code>/target 7500</code>\n"
        "<code>/currency ₦</code>\n"
        "<code>/timezone Africa/Lagos</code>\n"
        "<code>/reminder 18:00</code> (or <code>off</code>)\n"
        "<code>/summary 22:00</code> (or <code>off</code>)\n"
        "<code>/quick 200 500 1000 2500</code>"
    )
    kb = InlineKeyboardMarkup(
        [[Btn("🎯 Change target", callback_data="settarget")], HOME_ROW]
    )
    return text, kb


# ---------------- scheduled messages ----------------
def reminder_text(uid: int):
    user, today = _ctx(uid)
    day = today.isoformat()
    row = db.ensure_day(uid, day)
    total, target, cur = db.day_total(uid, day), row["target"], user["currency"]
    if target <= 0 or total >= target:
        return None
    return (
        "⏰ <b>Check-in</b>\n"
        f"You're at <b>{fmt(total, cur)}</b> of {fmt(target, cur)} "
        f"({total / target * 100:.0f}%).\n"
        f"Still need <b>{fmt(target - total, cur)}</b> today. You've got this 💪"
    )


def summary_text(uid: int) -> str:
    user, today = _ctx(uid)
    day = today.isoformat()
    row = db.ensure_day(uid, day)
    total, target, cur = db.day_total(uid, day), row["target"], user["currency"]
    (cur_streak, _), totals, _ = streak_info(uid, today)

    L = ["🌙 <b>Day wrap-up</b>\n"]
    if target > 0 and total >= target:
        L.append(f"✅ Target hit: <b>{fmt(total, cur)}</b> / {fmt(target, cur)}")
        L.append(f"🔥 Streak: {cur_streak} day{'s' if cur_streak != 1 else ''}")
        L.append(f"\n{utils.quote()}")
    else:
        short = max(target - total, 0)
        L.append(f"Finished at <b>{fmt(total, cur)}</b> / {fmt(target, cur)}")
        if target > 0:
            L.append(f"Short by {fmt(short, cur)}. Tomorrow is a fresh start 💪")

    if today.weekday() == 6:  # Sunday -> weekly recap
        start = today - timedelta(days=6)
        wk = {d: v for d, v in totals.items() if date.fromisoformat(d) >= start}
        wk_total = sum(v["total"] for v in wk.values())
        wk_hits = sum(1 for v in wk.values() if v["target"] > 0 and v["total"] >= v["target"])
        L.append(
            f"\n📆 <b>This week</b>: {fmt(wk_total, cur)} · "
            f"target hit {wk_hits}/7 days · avg {fmt(wk_total / 7, cur)}/day"
        )
    return "\n".join(L)
