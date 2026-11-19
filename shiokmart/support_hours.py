"""Support hours and the outside-hours reply (founder reply, 17 Nov, point 5).

Support is open Monday to Saturday, 09:00 to 18:00 Singapore time, closed on public holidays.
Outside those hours the reply says when support is back. The clock is an argument, so tests can fix it.
Holiday dates come from shiokmart/public_holidays_sg_2026.json (MOM list).
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

SGT = ZoneInfo("Asia/Singapore")
OPEN_AT = time(9, 0)
CLOSE_AT = time(18, 0)
_HOLIDAY_FILES = sorted(Path(__file__).parent.glob("public_holidays_sg_*.json"))


@lru_cache(maxsize=1)
def holidays() -> frozenset[date]:
    dates: set[date] = set()
    for path in _HOLIDAY_FILES:
        dates |= {date.fromisoformat(d) for d in json.loads(path.read_text(encoding="utf-8"))["dates"]}
    return frozenset(dates)


def covered_years() -> set[int]:
    return {d.year for d in holidays()}


def _open_day(d: date) -> bool:
    return d.weekday() < 6 and d not in holidays()  # Monday=0 ... Saturday=5


def is_open(now: datetime) -> bool:
    now = now.astimezone(SGT)
    return _open_day(now.date()) and OPEN_AT <= now.time() < CLOSE_AT


def next_open(now: datetime) -> datetime:
    now = now.astimezone(SGT)
    if is_open(now):
        return now
    day = now.date() if now.time() < OPEN_AT and _open_day(now.date()) else now.date() + timedelta(days=1)
    while not _open_day(day):
        day += timedelta(days=1)
    return datetime.combine(day, OPEN_AT, tzinfo=SGT)


SUPPORT_LINE = ("contact support at support@shiokmart.sg or on WhatsApp, "
                "Monday to Saturday, 9am to 6pm, closed on public holidays.")
DISCLAIMER = "I can't confirm this product suits your allergy or guarantee it is free of an allergen. "


def suitability_note(now: datetime | None = None) -> str:
    now = (now or datetime.now(SGT)).astimezone(SGT)
    if is_open(now):
        return DISCLAIMER + "If you are unsure, " + SUPPORT_LINE
    back = next_open(now)
    when = back.strftime("%A %d %B at %I:%M%p").replace(" 0", " ").replace("AM", "am").replace("PM", "pm")
    return (DISCLAIMER + "If you are unsure, " + SUPPORT_LINE +
            f" Support is closed right now. We are back on {when}.")
