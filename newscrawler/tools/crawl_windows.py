from datetime import datetime, time, timedelta, timezone
from typing import Optional

WIB = timezone(timedelta(hours=7))
CRAWL_WINDOWS = (
    (time(6, 50), time(10, 30), "07:00 crawl window (06:50-10:30 WIB)"),
    (time(18, 50), time(22, 0), "19:00 crawl window (18:50-22:00 WIB)"),
)


def crawl_window(now: datetime) -> Optional[str]:
    local = now.replace(tzinfo=WIB) if now.tzinfo is None else now.astimezone(WIB)
    t = local.time()
    return next((name for start, end, name in CRAWL_WINDOWS if start <= t < end), None)
