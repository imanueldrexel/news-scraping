import re
from dateutil import parser
from datetime import datetime, date, timedelta, timezone


class DateTimeReader:
    def __init__(self, default_year=date.today().year):
        self.century = 2000
        self.default_year = default_year
        self.gmt_offset = timezone(timedelta(hours=0))

    @staticmethod
    def convert_date(text: str):
        dt = parser.parse(text)
        gmt_plus_7 = timezone(timedelta(hours=7))

        # If the parsed date doesn't have timezone info, set it to GMT+7
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=gmt_plus_7)
        else:
            # Convert to GMT+7 if it already has timezone info
            dt = dt.astimezone(gmt_plus_7)

        return dt

    @staticmethod
    def get_time_now():
        return datetime.now().replace(tzinfo=timezone(timedelta(hours=0)))


_HAS_TIME = re.compile(r"\d{1,2}:\d{2}")


def parse_published_at(value):
    """SYS-114: the publication instant of a sitemap's news:publication_date, or None
    when the value is a bare date (no time of day to keep). An offset is honoured;
    none means WIB, as in DateTimeReader.convert_date. Unparseable text is None too."""
    if not value or not _HAS_TIME.search(value):
        return None
    try:
        return DateTimeReader.convert_date(value)
    except (ValueError, OverflowError):
        return None
