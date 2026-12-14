from __future__ import annotations

import html
import random
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

esc = html.escape

QUOTES = [
    "Discipline beats motivation. Keep stacking. 💪",
    "Small wins, every day. That's how empires are built.",
    "You showed up today. That's what counts.",
    "Consistency is your superpower. 🔥",
    "Another day, another target crushed.",
]


def quote() -> str:
    return random.choice(QUOTES)


def fmt(amount: float, cur: str = "") -> str:
    amount = round(float(amount), 2)
    sign = "-" if amount < 0 else ""
    amount = abs(amount)
    body = f"{amount:,.0f}" if amount == int(amount) else f"{amount:,.2f}"
    return f"{sign}{cur}{body}"


def bar(pct: float, width: int = 10) -> str:
    filled = max(0, min(width, int(pct // (100 / width))))
    return "▓" * filled + "░" * (width - filled)


_AMOUNT = re.compile(
    r"^\s*([+-])?\s*(\d[\d,]*(?:\.\d+)?)([km])?(?:\s+(.+))?\s*$", re.I | re.S
)


def parse_amount(text: str | None):
    """'500' -> (500, ''); '1.5k tips' -> (1500, 'tips'); '-200 fuel' -> (-200, 'fuel')."""
    m = _AMOUNT.match(text or "")
    if not m:
        return None
    sign, num, suffix, note = m.groups()
    try:
        value = float(num.replace(",", ""))
    except ValueError:
        return None
    if suffix:
        value *= 1_000 if suffix.lower() == "k" else 1_000_000
    if sign == "-":
        value = -value
    if value == 0:
        return None
    return round(value, 2), (note or "").strip()[:200]


def valid_tz(name: str) -> bool:
    try:
        ZoneInfo(name)
        return True
    except Exception:
        return False


def today_for(tzname: str) -> date:
    return datetime.now(ZoneInfo(tzname)).date()


def now_in(tzname: str) -> datetime:
    return datetime.now(ZoneInfo(tzname))


def parse_hhmm(s: str):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", (s or "").strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return None
    return h, mi
