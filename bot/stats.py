from __future__ import annotations

from datetime import date, timedelta


def streaks(hit_days: set[date], today: date) -> tuple[int, int]:
    """Return (current_streak, longest_streak).

    The current streak isn't broken until the day ends, so if today isn't
    hit yet we count back from yesterday.
    """
    cur = 0
    d = today if today in hit_days else today - timedelta(days=1)
    while d in hit_days:
        cur += 1
        d -= timedelta(days=1)

    longest = run = 0
    prev = None
    for d in sorted(hit_days):
        run = run + 1 if prev and (d - prev).days == 1 else 1
        longest = max(longest, run)
        prev = d
    return cur, longest
