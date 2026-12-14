from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone

from . import config

_conn: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id        INTEGER PRIMARY KEY,
    default_target REAL    NOT NULL DEFAULT 0,
    currency       TEXT    NOT NULL,
    timezone       TEXT    NOT NULL,
    reminder_time  TEXT,
    summary_time   TEXT,
    quick_amounts  TEXT    NOT NULL DEFAULT '100,500,1000,2000,5000',
    created_at     TEXT    NOT NULL
);
-- one row per user per day; the target is snapshotted so changing it
-- later never rewrites history
CREATE TABLE IF NOT EXISTS days (
    user_id INTEGER NOT NULL,
    day     TEXT    NOT NULL,
    target  REAL    NOT NULL,
    n50     INTEGER NOT NULL DEFAULT 0,
    n75     INTEGER NOT NULL DEFAULT 0,
    n100    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);
CREATE TABLE IF NOT EXISTS entries (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    day        TEXT    NOT NULL,
    amount     REAL    NOT NULL,
    note       TEXT    NOT NULL DEFAULT '',
    created_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entries_user_day ON entries (user_id, day);
"""

USER_FIELDS = {
    "default_target", "currency", "timezone",
    "reminder_time", "summary_time", "quick_amounts",
}


def init(path: str | None = None) -> None:
    global _conn
    path = path or config.DB_PATH
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    _conn = sqlite3.connect(path)
    _conn.row_factory = sqlite3.Row
    _conn.executescript(SCHEMA)
    _conn.commit()


def _q(sql: str, args: tuple = ()) -> list[dict]:
    return [dict(r) for r in _conn.execute(sql, args).fetchall()]


def _x(sql: str, args: tuple = ()) -> int:
    cur = _conn.execute(sql, args)
    _conn.commit()
    return cur.lastrowid


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- users ----------
def get_user(uid: int) -> dict:
    rows = _q("SELECT * FROM users WHERE user_id=?", (uid,))
    if rows:
        return rows[0]
    _x(
        "INSERT INTO users (user_id, currency, timezone, created_at) VALUES (?,?,?,?)",
        (uid, config.DEFAULT_CURRENCY, config.DEFAULT_TIMEZONE, _now()),
    )
    return _q("SELECT * FROM users WHERE user_id=?", (uid,))[0]


def update_user(uid: int, **fields) -> None:
    get_user(uid)
    for k in fields:
        if k not in USER_FIELDS:
            raise ValueError(f"bad field {k}")
    sets = ", ".join(f"{k}=?" for k in fields)
    _x(f"UPDATE users SET {sets} WHERE user_id=?", (*fields.values(), uid))


def all_users() -> list[dict]:
    return _q("SELECT * FROM users")


# ---------- days ----------
def ensure_day(uid: int, day: str) -> dict:
    rows = _q("SELECT * FROM days WHERE user_id=? AND day=?", (uid, day))
    if rows:
        return rows[0]
    target = get_user(uid)["default_target"]
    _x("INSERT INTO days (user_id, day, target) VALUES (?,?,?)", (uid, day, target))
    return _q("SELECT * FROM days WHERE user_id=? AND day=?", (uid, day))[0]


def set_day_target(uid: int, day: str, target: float) -> None:
    ensure_day(uid, day)
    _x("UPDATE days SET target=? WHERE user_id=? AND day=?", (target, uid, day))


def set_flags(uid: int, day: str, n50: int, n75: int, n100: int) -> None:
    _x(
        "UPDATE days SET n50=?, n75=?, n100=? WHERE user_id=? AND day=?",
        (n50, n75, n100, uid, day),
    )


# ---------- entries ----------
def add_entry(uid: int, day: str, amount: float, note: str = "") -> int:
    return _x(
        "INSERT INTO entries (user_id, day, amount, note, created_at) VALUES (?,?,?,?,?)",
        (uid, day, amount, note, _now()),
    )


def entries_for_day(uid: int, day: str) -> list[dict]:
    return _q(
        "SELECT * FROM entries WHERE user_id=? AND day=? ORDER BY id", (uid, day)
    )


def last_entry(uid: int, day: str) -> dict | None:
    rows = _q(
        "SELECT * FROM entries WHERE user_id=? AND day=? ORDER BY id DESC LIMIT 1",
        (uid, day),
    )
    return rows[0] if rows else None


def get_entry(uid: int, entry_id: int) -> dict | None:
    rows = _q("SELECT * FROM entries WHERE user_id=? AND id=?", (uid, entry_id))
    return rows[0] if rows else None


def delete_entry(uid: int, entry_id: int) -> None:
    _x("DELETE FROM entries WHERE user_id=? AND id=?", (uid, entry_id))


def clear_day(uid: int, day: str) -> None:
    _x("DELETE FROM entries WHERE user_id=? AND day=?", (uid, day))


def day_total(uid: int, day: str) -> float:
    return _q(
        "SELECT COALESCE(SUM(amount),0) AS t FROM entries WHERE user_id=? AND day=?",
        (uid, day),
    )[0]["t"]


def range_totals(uid: int, start: str | None = None, end: str | None = None) -> dict:
    """{day: {'total': x, 'target': y}} for days that have entries."""
    sql = (
        "SELECT e.day AS day, SUM(e.amount) AS total, "
        "COALESCE(d.target, u.default_target) AS target "
        "FROM entries e JOIN users u ON u.user_id = e.user_id "
        "LEFT JOIN days d ON d.user_id = e.user_id AND d.day = e.day "
        "WHERE e.user_id=?"
    )
    args: list = [uid]
    if start:
        sql += " AND e.day>=?"
        args.append(start)
    if end:
        sql += " AND e.day<=?"
        args.append(end)
    sql += " GROUP BY e.day ORDER BY e.day"
    return {r["day"]: {"total": r["total"], "target": r["target"]} for r in _q(sql, tuple(args))}


def export_rows(uid: int) -> list[dict]:
    return _q(
        "SELECT e.day, e.created_at, e.amount, e.note, d.target "
        "FROM entries e LEFT JOIN days d ON d.user_id=e.user_id AND d.day=e.day "
        "WHERE e.user_id=? ORDER BY e.id",
        (uid,),
    )
