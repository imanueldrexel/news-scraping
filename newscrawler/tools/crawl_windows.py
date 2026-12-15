from datetime import datetime, time, timedelta, timezone
from typing import Optional

WIB = timezone(timedelta(hours=7))
CRAWL_WINDOWS = (
    (time(6, 50), time(10, 30), "07:00 crawl window (06:50-10:30 WIB)"),
    (time(18, 50), time(22, 0), "19:00 crawl window (18:50-22:00 WIB)"),
)
# SYS-305: the other scheduled jobs that take the run lock or read the live stores. crawl_window()
# leaves them out: only a job that stops Qdrant or holds the lock for long has to avoid them.
QUIET_SLOTS = (
    (time(1, 20), time(3, 30), "01:30 index upkeep (01:20-03:30 WIB)"),
    (time(4, 50), time(5, 45), "05:00 pg_dump and 05:30 health check (04:50-05:45 WIB)"),
    (time(11, 50), time(12, 30), "12:00 newsletter (11:50-12:30 WIB)"),
    (time(20, 50), time(21, 15), "21:00 extraction start (20:50-21:15 WIB)"),
)


def _wib(now: datetime) -> datetime:
    return now.replace(tzinfo=WIB) if now.tzinfo is None else now.astimezone(WIB)


def crawl_window(now: datetime) -> Optional[str]:
    t = _wib(now).time()
    return next((name for start, end, name in CRAWL_WINDOWS if start <= t < end), None)


def next_conflict(now: datetime, minutes: float) -> Optional[str]:
    """The first crawl window or quiet slot that [now, now + minutes) overlaps, else None."""
    if minutes <= 0:
        return None
    begin = _wib(now)
    # every slot is daily, so one day finds the first overlap however long the interval is
    end = begin + timedelta(minutes=min(float(minutes), 1440.0))
    found = []
    for offset in range((end.date() - begin.date()).days + 1):
        day = begin.date() + timedelta(days=offset)
        for start, stop, name in CRAWL_WINDOWS + QUIET_SLOTS:
            opens = datetime.combine(day, start, WIB)
            if opens < end and begin < datetime.combine(day, stop, WIB):
                found.append((opens, name))
    return min(found)[1] if found else None
