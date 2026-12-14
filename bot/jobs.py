from __future__ import annotations

import logging
from datetime import time as dtime
from zoneinfo import ZoneInfo

from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from . import utils, views

log = logging.getLogger(__name__)


def schedule_user_jobs(job_queue, user: dict) -> None:
    """(Re)create this user's reminder + summary jobs from their settings."""
    uid = user["user_id"]
    for prefix in ("rem", "sum"):
        for job in job_queue.get_jobs_by_name(f"{prefix}:{uid}"):
            job.schedule_removal()

    tz = ZoneInfo(user["timezone"])
    for prefix, field, cb in (
        ("rem", "reminder_time", reminder_job),
        ("sum", "summary_time", summary_job),
    ):
        hhmm = utils.parse_hhmm(user[field] or "")
        if hhmm:
            job_queue.run_daily(
                cb,
                time=dtime(hhmm[0], hhmm[1], tzinfo=tz),
                name=f"{prefix}:{uid}",
                chat_id=uid,
            )


async def reminder_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = context.job.chat_id
    text = views.reminder_text(uid)
    if text:  # skipped automatically once today's target is hit
        _, kb = views.dashboard(uid)
        await _send(context, uid, text, kb)


async def summary_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = context.job.chat_id
    await _send(context, uid, views.summary_text(uid))


async def _send(context, uid, text, kb=None):
    try:
        await context.bot.send_message(uid, text, parse_mode=ParseMode.HTML, reply_markup=kb)
    except Exception:
        log.exception("Failed to send scheduled message to %s", uid)
