"""Holding generated text to its sources: numbers, dates, subject (DBT-72 #344, ADR-017).

The one place a model's text is compared with the articles it was written from.
The summary (SYS-82), the editor's 60-second sentences (SYS-83), the story arcs
(SYS-148) and Tanya Berita's answers (SYS-99) all call these; none defines its own.

- `unsupported_number(text, source)`: the first number or date in `text` that
  the source does not state, or None. Numbers are compared by value (`values`):
  "Rp2.574.000" matches "Rp 2.574.000" and "2,574,000", "Rp1,5" never matches
  "Rp15" (SYS-87). A date counts as stated when the source names that day and
  month in any form (`_date_in`), whichever form the text wrote it in: "4/10",
  or "4 Oktober" / "4 Okt" (SYS-153: a written-out date used to be checked as
  the bare number 4, which any "4 persen" satisfied).
- `dates_in(text)`: the (day, month) of every date the text writes, in order --
  what the arcs' date rule compares with the timeline (SYS-148).
- `off_subject(judul, inti, related)`: the related articles that name none of a
  summary's subjects (SYS-80).

The month names come from `newsletter_copy` (the reader's tables), so a date is
read the way the newsletter writes one.
"""
import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from newscrawler.core import newsletter_copy as copy
from newscrawler.core import causal_check, story_words

ANCHOR_MIN_JUDUL_WORDS = 2     # SYS-80: or a name; see off_subject

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_SHORT_DATE = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])")
# Longest names first, so "Agustus" is not read as "Agu" + "stus"; the \b keeps "Mei" out of "Meikarta".
_MONTH_WORDS = sorted({m.lower() for m in copy.MONTHS + copy.MONTHS_SHORT}, key=len, reverse=True)
_MONTH_OF = {m.lower(): k for k, m in enumerate(copy.MONTHS, 1)}
_MONTH_OF.update({m.lower(): k for k, m in enumerate(copy.MONTHS_SHORT, 1)})
# "24 September", "24 Sep 2026": the year is part of the date, not a number of its own. Not inside a
# word: "M2 Agustus 2026" is the money supply of August (replay 2026-09-24), not 2 August.
_LONG_DATE = re.compile(rf"(?<![\w.,])(\d{{1,2}})\s+({'|'.join(_MONTH_WORDS)})\b(?:\s+(\d{{4}}))?", re.IGNORECASE)
# SYS-372/395: the first day of "18-23 Desember", "18 hingga 23 Desember", "18 dan 23 Desember", which `_date_in` does not see.
_RANGE_START = re.compile(rf"(?<![\w.,/])(\d{{1,2}})\s*(?:-|–|—|hingga|sampai(?:\s+dengan)?|s\.d\.|s/d|dan\b)\s*"
                          rf"\d{{1,2}}\s+({'|'.join(_MONTH_WORDS)})\b", re.IGNORECASE)
_ANY_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")       # a source that names any year (#424)


def _canonical(whole: str, fraction: str = "") -> str:
    whole, fraction = whole.lstrip("0") or "0", fraction.rstrip("0")
    return f"{whole},{fraction}" if fraction else whole


def values(number: str) -> Set[str]:
    """The values a written number can stand for, canonical ('2.574.000' ->
    {'2574000'}, '1,50' -> {'1,5'}), so separators may differ but the decimal
    position may not (SYS-87: 'Rp1,5 triliun' is not 'Rp15 triliun').
    Indonesian notation first ('.' thousands, ',' decimal). The English one is
    read where Indonesian cannot be ('2,574,000', '1.5') and also where both
    can ('1,500': 1,5 or 1500); '1.500' is 1500 only, as Indonesian prose writes it."""
    separators = re.findall(r"[.,]", number)
    if not separators:
        return {_canonical(number)}
    if len(set(separators)) == 2:                       # 2.574,5 / 2,574.5: the last one is the decimal point
        point = max(number.rfind("."), number.rfind(","))
        return {_canonical(re.sub(r"[.,]", "", number[:point]), number[point + 1:])}
    parts = number.split(separators[0])
    if len(parts) > 2:                                  # 2.574.000 / 2,574,000: thousands
        return {_canonical("".join(parts))}
    whole, fraction = parts
    if len(fraction) != 3 or not whole.strip("0"):      # 1,5 / 133,88 / 1.5 / 0,125: a decimal
        return {_canonical(whole, fraction)}
    if separators[0] == ".":
        return {_canonical(whole + fraction)}
    return {_canonical(whole + fraction), _canonical(whole, fraction)}


def _date_in(day: int, month: int, source: str) -> bool:
    """True when the source names the date `day/month`: as 4/10, 04/10/2026, or
    '4 Oktober' / '4 Okt'. The prompt asks for 'Minggu (4/10)', which an article
    may have written out. (A 'd/m' copied as it stands, say a score, passes too.)"""
    if re.search(rf"(?<!\d)0?{day}/0?{month}(?!\d)", source):
        return True
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return False
    names = f"(?:{copy.MONTHS[month - 1]}|{copy.MONTHS_SHORT[month - 1]})"
    return bool(re.search(rf"(?<!\d)0?{day}\s+{names}\b", source, re.IGNORECASE))


def _dates(text: str) -> List[Tuple[int, int, int, str]]:
    """(position, day, month, as written) of every date in `text`, both forms."""
    found = [(m.start(), int(m.group(1)), int(m.group(2)), m.group(0)) for m in _SHORT_DATE.finditer(text)]
    found += [(m.start(), int(m.group(1)), _MONTH_OF[m.group(2).lower()], m.group(0))
              for m in _LONG_DATE.finditer(text)]
    return sorted(found)


def date_mentions(text: str) -> List[Tuple[int, int, int, str]]:
    """(position, day, month, as written) of every date `text` writes, in order;
    a 'd/m' whose month is not 1-12 is left out (as `dates_in`). Where a date
    stands in a sentence is what makes it date-led (`arc_style`, SYS-160)."""
    return [found for found in _dates(text) if 1 <= found[2] <= 12]


def dates_in(text: str) -> List[Tuple[int, int]]:
    """(day, month) of every date `text` writes -- '24/9', '24 September',
    '24 Sep 2026' -- in the order written. A 'd/m' whose month is not 1-12 (a
    score, '3/13') is not a date and is left out."""
    return [(day, month) for _, day, month, _ in _dates(text) if 1 <= month <= 12]


def without_dates(text: str) -> str:
    """`text` with every date (short or written out, with its year) blanked: what is
    left are the numbers to compare by value. Lets a caller name a number problem
    and a date problem in one field separately (SYS-148)."""
    return _LONG_DATE.sub(" ", _SHORT_DATE.sub(" ", text))


_RP_BEFORE = re.compile(r"\bRp\.?\s?$")


def _rupiah(text: str) -> Iterable[Tuple[re.Match, List[Set[Decimal]]]]:
    """(match, values in rupiah of each of its numbers) of each `Rp` amount or range written plain, in ribu or in juta (SYS-408).
    An amount in any other scale is left out, never read as a plain one."""
    for m in _QUANTITY.finditer(text):
        word = (m.group("scale") or "").lower()
        rupiah = _RP_BEFORE.search(text, max(0, m.start() - 4), m.start())
        if not rupiah or m.group("letter") or word not in ("", "ribu", "juta"):
            continue
        found: List[Set[Decimal]] = []
        for number in filter(None, (m.group("a"), m.group("b"))):
            # "Rp1,500 juta" is one and a half million: with a scale, the comma is the decimal point.
            read = {_canonical(*number.split(","))} if word and re.fullmatch(r"\d+,\d+", number) else values(number)
            found.append({Decimal(v.replace(",", ".")).scaleb(_SCALES.get(word, 0)) for v in read})
        yield m, found


def _without_stated_rupiah(text: str, source: str) -> str:
    """`text` with each `Rp` amount the source states in another scale blanked ("Rp140 ribu", "Rp140.000")."""
    stated = {value for _, found in _rupiah(source) for number in found for value in number}
    for m, found in reversed(list(_rupiah(text))):
        if all(number & stated for number in found):
            text = f"{text[:m.start()]} {text[m.end():]}"
    return text


def unsupported_number(text: str, source: str, dates: Iterable[Tuple[int, int]] = ()) -> Optional[str]:
    """The first number in `text` that the source does not contain, or None.
    Numbers are compared by value (`values`). A date, short (4/10) or written
    out (4 Oktober, 4 Okt 2026), passes when the source names that date in any
    form, or when it is one of `dates` -- (day, month) pairs known to be right
    that no source text states, such as a timeline item's own date (SYS-148);
    they never make their numbers available. A date's day is never checked as
    a bare number (SYS-153). A written-out date's year must be a number of the
    source when the source names any year (#424: "24 September 2025" against
    "(24/9/2026)"); a source that names none cannot contradict it ("Kamis (24/9)").
    "18/12/2026" is read as a date in the same way (SYS-408). An `Rp` amount
    also passes when the source states it in another scale (`_rupiah`)."""
    available = {value for number in _NUMBER.findall(source) for value in values(number)}
    known = set(dates)
    for _, day, month, written in _dates(text):
        if (day, month) not in known and not _date_in(day, month, source):
            return written
    if _ANY_YEAR.search(source):
        for m in _LONG_DATE.finditer(text):
            if m.group(3) and not values(m.group(3)) & available:
                return m.group(0)
    # Not in `_SHORT_DATE`: `dates_in` keeps skipping these, or the market strip calls a cluster stale.
    wrong: List[str] = []

    def full_date(m):
        day, month, year = int(m.group(1)), int(m.group(2)), m.group(3)
        if not (year and 1 <= day <= 31 and 1 <= month <= 12):
            return m.group(0)
        if ((day, month) not in known and not _date_in(day, month, source)) or (
                _ANY_YEAR.search(source) and not values(year) & available):
            wrong.append(m.group(0))
        return " "

    rest = _SHORT_DATE_WITH_YEAR.sub(full_date, text)
    if wrong:
        return wrong[0]
    for number in _NUMBER.findall(without_dates(_without_stated_rupiah(rest, source))):
        if not values(number) & available:
            return number
    return None


# ── SYS-369: English text held to an Indonesian source, by scale ──────────────

_SCALES = {"thousand": 3, "ribu": 3, "rb": 3, "million": 6, "mn": 6, "juta": 6, "jt": 6,
           "billion": 9, "bn": 9, "miliar": 9, "milyar": 9, "trillion": 12, "tn": 12, "triliun": 12}
_SCALE_WORD = "|".join(sorted(_SCALES, key=len, reverse=True))
_MONEY = r"(?:Rp|IDR|US\$|USD|\$)\s?"
# A number, the other end of a range ("5-7", "5 to Rp7"), then the scale that applies to both.
_QUANTITY = re.compile(
    rf"(?P<a>\d+(?:[.,]\d+)*)(?:\s*(?:-|–|—|to|hingga|sampai)\s*(?:{_MONEY})?(?P<b>\d+(?:[.,]\d+)*))?"
    rf"(?:\s*(?i:(?P<scale>{_SCALE_WORD}))\b|(?<=\d)\s?(?P<letter>[TM])\b)?")
_EN_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
              "November", "December")
_EN_MONTH_OF = {name: n for n, month in enumerate(_EN_MONTHS, 1) for name in (month, month[:3])}
_EN_MONTH = "|".join(sorted(_EN_MONTH_OF, key=len, reverse=True))
# "27 December", "December 27": a capitalised month only, so "5 may rise" is no date.
_EN_DATE = re.compile(rf"(?<![\w.,])(?:(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<m1>{_EN_MONTH})\b"
                      rf"|(?P<m2>{_EN_MONTH})\b\.?\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?(?![\w]|[.,]\d))")


def _english_values(number: str, scaled: bool) -> Set[str]:
    """`values` for a number written in English: ',' thousands, '.' decimal. An unscaled "10.000" may be
    copied from Indonesian, so both readings stand; a scaled "10.075 billion" is a decimal only."""
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", number):
        whole, _, fraction = number.replace(",", "").partition(".")
        return {_canonical(whole, fraction)}
    if re.fullmatch(r"\d+\.\d+", number):
        whole, fraction = number.split(".")
        decimal = {_canonical(whole, fraction)}
        return decimal if scaled or len(fraction) != 3 else decimal | {_canonical(whole + fraction)}
    return values(number)


def _quantities(text: str, english: bool) -> Iterable[Tuple[str, Set[Decimal]]]:
    """(as written, the absolute values it can stand for) of every number in `text`, scale applied."""
    for m in _QUANTITY.finditer(text):
        word, letter = (m.group("scale") or "").lower(), m.group("letter")
        exponent = _SCALES.get(word) or ({"T": 12, "M": 9}.get(letter) if not english else None)
        for number in (m.group("a"), m.group("b")):
            if number is None:
                continue
            if english:
                found = _english_values(number, exponent is not None)
            elif exponent is not None and re.fullmatch(r"\d+,\d+", number):
                found = {_canonical(*number.split(","))}     # "Rp10,075 miliar" is ten and a fraction
            else:
                found = values(number)
            yield (f"{number} {word}".strip() if word else number,
                   {Decimal(v.replace(",", ".")).scaleb(exponent or 0) for v in found})


def unsupported_english_number(text: str, source: str) -> Optional[str]:
    """SYS-369: the first number or date of the English `text` that the Indonesian `source` does not
    state, or None. Numbers are compared by absolute value, so "Rp10.075 billion" is "Rp10,075 miliar"
    and "Rp10 trillion" is not "Rp10 miliar". A date passes when the source names that day and month, or
    opens a range or a "dan" pair of that month (SYS-372: "December 18-23" for "18-23 Desember"; SYS-395:
    "December 18 and 23" for "18 dan 23 Desember")."""
    starts = {(int(day), _MONTH_OF[month.lower()]) for day, month in _RANGE_START.findall(source)}

    def date_stated(m):
        day = int(m.group("d1") or m.group("d2"))
        month = _EN_MONTH_OF[m.group("m1") or m.group("m2")]
        if (day, month) in starts or _date_in(day, month, source):
            return " "
        missing.append(m.group(0))
        return " "

    missing: List[str] = []
    rest = _EN_DATE.sub(date_stated, text)
    for _, day, month, written in _dates(rest):
        if not _date_in(day, month, source):
            missing.append(written)
    if missing:
        return missing[0]
    available = {v for _, found in _quantities(source, english=False) for v in found}
    for written, found in _quantities(without_dates(rest), english=True):
        if not found & available:
            return written
    return None


def resolve(day: int, month: int, today: date) -> Optional[date]:
    """The calendar date a written day/month most likely means, seen from `today`: this year,
    or last year when that would be more than a month ahead. None for an impossible date."""
    for year in (today.year, today.year - 1):
        try:
            found = date(year, month, day)
        except ValueError:
            return None
        if found <= today + timedelta(days=31):
            return found
    return None


def _month_part(part: str, month: int, year: int) -> Tuple[date, date]:
    last = (date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)).day
    first, end = {"awal": (1, 10), "pertengahan": (11, 20), "akhir": (21, last)}[part.lower()]
    return date(year, month, first), date(year, month, end)


def _month_year(name: str, year: Optional[str], today: date) -> Tuple[int, int]:
    month = _MONTH_OF[name.lower()]
    return month, int(year) if year else today.year - (month > today.month)


def _previous_month(today: date) -> Tuple[int, int]:
    return (today.month - 1, today.year) if today.month > 1 else (12, today.year - 1)


def _whole_month(month: int, year: int) -> Tuple[date, date]:
    return _month_part("awal", month, year)[0], _month_part("akhir", month, year)[1]


def _part_of_month(m, today):
    part, name, which, year = m.group("part"), m.group("month"), (m.group("which") or "").lower(), m.group("year")
    if name:
        month, y = _month_year(name, year, today)
    elif which == "lalu":
        month, y = _previous_month(today)
    else:                                              # "awal bulan", "awal bulan ini"
        month, y = today.month, today.year
    return _month_part(part, month, y)


def _since_month(m, today):
    """"sejak Oktober": where it began, that month up to today. A start is never ahead, so the span never runs
    past today and is never taken for a schedule (SYS-174)."""
    first, last = _whole_month(*_month_year(m.group("month"), m.group("year"), today))
    return first, min(last, today)


def _days_back(today: date, n: int, slack: int) -> Tuple[date, date]:
    """The days `n` days before `today`, `slack` days either way, never today itself."""
    return today - timedelta(days=n + slack), today - timedelta(days=max(n - slack, 1))


def _last_days(n: int):
    return lambda m, today: (today - timedelta(days=n), today - timedelta(days=1))


def _last_week(m, today):
    monday = today - timedelta(days=today.weekday())
    return monday - timedelta(days=7), monday - timedelta(days=1)


def _weekday_last(m, today):
    back = (today.weekday() - copy.DAYS.index(m.group("day").capitalize())) % 7 or 7
    return today - timedelta(days=back), today - timedelta(days=back)


def _weekday_of_last_week(m, today):
    day = _last_week(m, today)[0] + timedelta(days=copy.DAYS.index(m.group("day").capitalize()))
    return day, day


# SYS-173 (#372): a part of last week, Monday = 0, narrowed like a month's part. "akhir pekan" is the weekend or the
# end of the week; Thursday-Sunday holds both readings.
_WEEK_PART = {"awal": (0, 2), "pertengahan": (1, 3), "akhir": (3, 6)}


def _part_of_last_week(m, today):
    monday = _last_week(m, today)[0]
    first, last = _WEEK_PART[m.group("part").lower()]
    return monday + timedelta(days=first), monday + timedelta(days=last)


_COUNT = {"satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7, "delapan": 8,
          "sembilan": 9, "sepuluh": 10, "sebelas": 11}
# A count no table can turn into days: matched so the shorter phrase inside it is not read, and left unread.
_VAGUE_COUNT = r"beberapa|sekian|belasan|puluhan|ratusan|\w+\s+(?:belas|puluh)"


def _count_ago(m, today) -> Optional[Tuple[date, date]]:
    """SYS-157 rework (#352): "tiga pekan lalu" is three weeks back, never "pekan lalu" (last week);
    "dua bulan lalu" is two calendar months back, never "bulan lalu". None for a vague count."""
    word = m.group("n").lower()
    n = _COUNT.get(word) or (int(word) if word.isdigit() else None)
    if not n:
        return None
    unit = m.group("unit").lower()
    if unit == "bulan":
        k = today.year * 12 + today.month - 1 - n
        return _whole_month(k % 12 + 1, k // 12)
    return _days_back(today, n, 1) if unit == "hari" else _days_back(today, 7 * n, 2 if n == 1 else 3)


_MONTH_NAME = "|".join(_MONTH_WORDS)
# A weekday as a time word: "Minggu" is the Sunday only with a capital M; "minggu" is a week.
_WEEKDAY_BUT_SUNDAY = "|".join(d for d in copy.DAYS if d != "Minggu")
_WEEKDAY = rf"{_WEEKDAY_BUT_SUNDAY}|(?-i:Minggu)"
# SYS-157 (#352): the relative time phrases a story arc may write instead of a calendar date, each with the
# days it can mean, seen from the edition's date (None: matched, so nothing shorter inside it is read, but
# not turned into days). Where two start together the longer is read: "dua pekan lalu" is not "pekan lalu".
_RELATIVE = [
    (rf"(?P<part>awal|pertengahan|akhir)\s+(?:(?P<month>{_MONTH_NAME})\b(?:\s+(?P<year>\d{{4}}))?"
     rf"|bulan(?:\s+(?P<which>ini|lalu))?\b(?!\s+(?:depan|mendatang)))",    # SYS-168: not "akhir bulan depan"
     _part_of_month),
    (rf"sejak\s+(?P<month>{_MONTH_NAME})\b(?:\s+(?P<year>\d{{4}}))?",
     _since_month),
    (r"bulan\s+lalu", lambda m, today: _whole_month(*_previous_month(today))),
    (r"dua\s+pekan\s+(?:terakhir|belakangan)", _last_days(14)),
    (r"(?:sepekan|seminggu)\s+(?:terakhir|belakangan)", _last_days(7)),
    (r"(?:sepekan|seminggu)\s+lalu", lambda m, today: _days_back(today, 7, 2)),
    (rf"(?P<n>{'|'.join(_COUNT)}|\d+|{_VAGUE_COUNT})\s+(?P<unit>hari|pekan|minggu|bulan)\s+lalu", _count_ago),
    (r"pekan\s+lalu|(?-i:minggu)\s+lalu", _last_week),
    # SYS-167 (#364): the modifier is part of the phrase, so "Senin pekan lalu, ..." opens on it and "sejak akhir
    # pekan lalu" is a frame. SYS-173 (#372): a part spans only its days of that week.
    (rf"(?P<day>{_WEEKDAY})\s+(?:pekan|(?-i:minggu))\s+lalu",
     _weekday_of_last_week),
    (r"(?P<part>awal|pertengahan|akhir)\s+(?:pekan|(?-i:minggu))\s+lalu", _part_of_last_week),
    (rf"(?P<day>{_WEEKDAY})\s+lalu", _weekday_last),
    (r"kemarin", lambda m, today: (today - timedelta(days=1), today - timedelta(days=1))),
]
_RELATIVE_EACH = [(re.compile(rf"\b(?:{pattern})\b", re.IGNORECASE), span) for pattern, span in _RELATIVE]


def _blank_dates(text: str) -> str:
    """`text` with every date blanked by as many spaces, so positions still point into `text`."""
    blank = lambda m: " " * len(m.group(0))  # noqa: E731
    return _LONG_DATE.sub(blank, _SHORT_DATE.sub(blank, text))


def _relative_matches(text: str) -> list:
    """(match, span function) of every relative time phrase in `text`, in order: leftmost first, then
    the longest of those starting together, and none inside another's text."""
    text = _blank_dates(text)
    matches = sorted(((m.start(), -m.end(), m, span) for pattern, span in _RELATIVE_EACH
                      for m in pattern.finditer(text)), key=lambda t: t[:2])
    found, taken = [], 0
    for start, neg_end, m, span in matches:
        if start >= taken:
            found.append((m, span))
            taken = -neg_end
    return found


def relative_phrases(text: str) -> List[Tuple[int, str]]:
    """(position, phrase as written) of every relative time phrase in `text`, whether or not its days
    can be told ("beberapa pekan lalu" is one): where a sentence names a past time without a calendar
    date (`arc_style`, SYS-164). No edition date is needed to find them."""
    return [(m.start(), m.group(0)) for m, _ in _relative_matches(text)]


def relative_times(text: str, today: date) -> List[Tuple[str, date, date]]:
    """(phrase as written, first day, last day) of every relative time phrase in `text` -- "awal
    Oktober", "akhir bulan lalu", "sejak September", "pekan lalu", "sepekan lalu", "dua pekan
    terakhir", "Kamis lalu", "kemarin", "tiga hari lalu" -- as the days it can mean seen from
    `today` (SYS-157 #352). A calendar date with its month ("24 September") is not one: `dates_in`
    reads those. The ranges, agreed in tests/unit/test_source_check.py:
      awal / pertengahan / akhir <bulan>   1-10 / 11-20 / 21-end of that month
      sejak <bulan>, bulan lalu            that whole month (where it began); this month up to today
      sepekan lalu                         5-9 days before
      N pekan lalu (N >= 2)                7N days before, 3 days either way (dua pekan lalu: 11-17)
      N bulan lalu                         the whole calendar month N months back
      sepekan / dua pekan terakhir         the 7 / 14 days before
      pekan lalu                           the previous Monday-Sunday week
      awal / pertengahan / akhir pekan lalu  Mon-Wed / Tue-Thu / Thu-Sun of that week (SYS-173)
      <hari> pekan lalu                    that weekday of the previous week
      <hari> lalu                          the last such weekday before today ("Minggu lalu" is a
                                           Sunday only with a capital M; "minggu lalu" is last week)
      kemarin; N hari lalu                 the day before; N days before, one day either way
    A longer phrase is never read as a shorter one inside it: "tiga pekan lalu" is not "pekan lalu",
    and a vague count ("beberapa pekan lalu", "dua puluh hari lalu") is not read at all (QA,
    2026-10-14). "sepekan sebelumnya", "dua hari sebelumnya" are not read: they count from the event
    the sentence just told, not from today (replay 2026-10-11, the Padang flood arc), and the prompt
    lets a sequence word stand without a source."""
    return [(phrase, first, last) for _, phrase, first, last in relative_times_at(text, today)]


def relative_times_at(text: str, today: date) -> List[Tuple[int, str, date, date]]:
    """`relative_times` with each phrase's position in `text`: SYS-177 reads the words before it."""
    found = []
    for m, span in _relative_matches(text):
        days = span(m, today)
        if days:
            found.append((m.start(), m.group(0), *days))
    return found


def relative_name(day: date, today: date) -> str:
    """The relative phrase for a past `day` seen from `today` that `relative_times` reads back as a
    span holding it: "kemarin", "pekan lalu" (the previous Monday-Sunday week), else "awal /
    pertengahan / akhir <bulan>". The story arcs show it beside each timeline item, so the model
    can write the time without a calendar date and the check accepts it (SYS-154/157)."""
    if day == today - timedelta(days=1):
        return "kemarin"
    first, last = _last_week(None, today)
    if first <= day <= last:
        return "pekan lalu"
    part = "awal" if day.day <= 10 else "pertengahan" if day.day <= 20 else "akhir"
    return f"{part} {copy.MONTHS[day.month - 1]}"


# The future times a story arc may write instead of a date (SYS-165/166/168). Bare "bulan ini" / "tahun ini" are not
# among them (owner, 2026-10-16): mostly past tense in news, and a whole month or year is no schedule. "esok harinya"
# is past narration ("the next day").
# SYS-171 (#370): a weekday ahead, "(hari) Kamis depan / mendatang", keyed apart from "pekan depan". The Sunday only
# as "hari Minggu depan": a bare "Minggu Depan" is next week in title-case headlines and at a sentence's start, and a
# reader cannot tell it apart either. A window ahead, "sepekan / dua bulan ke depan", is one too (owner, 2026-10-16).
_DAY_AHEAD = rf"(?:hari\s+(?:{'|'.join(copy.DAYS)})|{_WEEKDAY_BUT_SUNDAY})\s+(?:depan|mendatang)"
# SYS-171 rework (#370): a weekday of a named week, "(hari) Kamis pekan depan", "Senin minggu mendatang", "Rabu pekan
# ini", is that weekday, never the week alone. Keyed apart from "Kamis depan": that may be this week's Thursday. The
# week word after it leaves no doubt about the Sunday, so "Minggu pekan depan" is the Sunday in any case.
_DAY_OF_WEEK = rf"(?:hari\s+)?(?:{'|'.join(copy.DAYS)})\s+(?:pekan|minggu)\s+(?:depan|mendatang|ini)"
_WINDOW_AHEAD = rf"(?:se|(?:{'|'.join(_COUNT)}|\d+|{_VAGUE_COUNT})\s+)(?:hari|pekan|minggu|bulan|tahun)\s+ke\s+depan"
# SYS-179 (#378): a part of a future period is keyed with its part: an article's "pekan depan" does not back an
# invented "awal pekan depan" (55 corpus articles write the form). It was read as "pekan depan" alone.
_FUTURE_PART = r"(?:(?:awal|pertengahan|akhir)\s+)?"
# SYS-178 (#377): a bare "akhir tahun" / "akhir pekan" -- no ini, lalu, depan or year after it -- is this year's /
# this week's end (141 / 21 corpus articles: "ditargetkan rampung akhir tahun"). It was read by neither table, so an
# invented one was printed while "akhir tahun ini" was refused. Keyed as "akhir tahun ini" / "akhir pekan ini".
# SYS-190 (#391): "penghujung" is "akhir" ("penghujung tahun ini", keyed "akhir tahun ini").
_BARE_END = (r"(?:akhir|penghujung)\s+(?:tahun|pekan|minggu)"
             r"(?!\s+(?:(?:ini|lalu|depan|mendatang|kemarin|sebelumnya|berikutnya|ke\s+depan)\b|\d))")
_FUTURE = re.compile(rf"\b(?:{_DAY_AHEAD}|{_WINDOW_AHEAD}|"
                     rf"{_DAY_OF_WEEK}|"
                     rf"b?esok(?!\s+harinya)|lusa|{_FUTURE_PART}(?:pekan|minggu)\s+(?:depan|mendatang|ini)"
                     rf"|{_FUTURE_PART}(?:bulan|tahun)\s+(?:depan|mendatang)|(?:akhir|penghujung)\s+(?:bulan|tahun)\s+ini"
                     rf"|{_BARE_END})\b",
                     re.IGNORECASE)
_DAY_AHEAD_ONLY = re.compile(_DAY_AHEAD, re.IGNORECASE)
_DAY_OF_WEEK_ONLY = re.compile(_DAY_OF_WEEK, re.IGNORECASE)
_FUTURE_SYNONYMS = ((r"\bminggu\b", "pekan"), (r"\bmendatang\b", "depan"), (r"^esok\b", "besok"),
                    (r"\bseminggu\b", "sepekan"), (r"^penghujung\b", "akhir"))
_DAY_OF_WEEK_KEY = re.compile(r"hari \w+ (?P<week>pekan (?:depan|ini))")
_PART_KEY = re.compile(r"(?:awal|pertengahan|akhir) (?P<whole>(?:pekan|bulan|tahun) (?:depan|ini))")


def future_phrases(text: str) -> List[Tuple[int, str]]:
    """(position, phrase as written) of every future time in `text`: "besok", "pekan depan", "akhir tahun ini",
    "Kamis depan", "sepekan ke depan"."""
    return [(m.start(), m.group(0)) for m in _FUTURE.finditer(text or "")]


def future_key(phrase: str) -> str:
    """`phrase` keyed so synonyms meet: "Minggu  mendatang" is "pekan depan", "esok" is "besok", "Kamis
    mendatang" is "hari kamis depan", "hari Minggu depan" (the Sunday) is "hari minggu depan", "Kamis minggu
    mendatang" is "hari kamis pekan depan"."""
    key = " ".join(phrase.lower().split())
    if _DAY_OF_WEEK_ONLY.fullmatch(phrase):
        words = key.split()
        return f"hari {words[-3]} pekan {'ini' if words[-1] == 'ini' else 'depan'}"
    if _DAY_AHEAD_ONLY.fullmatch(phrase):
        return f"hari {key.split()[-2]} depan"
    for pattern, replacement in _FUTURE_SYNONYMS:
        key = re.sub(pattern, replacement, key)
    return f"{key} ini" if key in ("akhir tahun", "akhir pekan") else key      # SYS-178: the bare end is this one


def future_times(text: str) -> Set[str]:
    """The keys (`future_key`) of the future times `text` gives."""
    return {future_key(phrase) for _, phrase in future_phrases(text)}


def unstated_future_times(text: str, stated: str) -> List[str]:
    """SYS-169 (#366): the future times of `text` that `stated` -- today's `terkait` articles only, as
    `unbacked_times` for the past -- does not give under the same key. An article's "Kamis (15/10)" does
    not back the model's "besok": it is the step's time only as the article wrote it. A future time that
    is also a relative phrase ("akhir bulan ini") is judged here too, never by its span: from the 21st on,
    today is inside "akhir bulan ini" and would back any invented one (QA, 2026-10-16 evening). A stated weekday
    of a week also states the week: "Kamis pekan depan" backs "pekan depan", never the reverse (SYS-171); so does a
    stated part: "awal pekan depan" backs "pekan depan", never the reverse (SYS-179)."""
    given = future_times(stated)
    given |= {m.group("week") for m in map(_DAY_OF_WEEK_KEY.fullmatch, given) if m}
    given |= {m.group("whole") for m in map(_PART_KEY.fullmatch, given) if m}       # SYS-179: a part states its whole
    return [phrase for _, phrase in future_phrases(text) if future_key(phrase) not in given]


_ORDINAL_WORDS = {"kedua": 2, "ketiga": 3, "keempat": 4, "kelima": 5, "keenam": 6, "ketujuh": 7, "kedelapan": 8,
                  "kesembilan": 9, "kesepuluh": 10}
_ORDINAL = re.compile(rf"(?:\b(?P<before>[^\W\d_][\w-]*)\s+)?\b(?P<ordinal>{'|'.join(_ORDINAL_WORDS)}|ke-(?P<n>\d+))\b"
                      r"(?P<times>\s+kali(?:nya)?\b)?(?P<belah>\s+belah\b)?", re.IGNORECASE)
# What a collective "kedua"/"ketiga" ("both", "all three") follows: function words and adverbs ("Kini kelima
# tersangka ...", replay 2026-10-10). Time words stay nouns: "pekan kedua", "hari ketiga".
_NOT_A_NOUN = (story_words.STOPWORDS - {"hari", "tahun", "bulan", "pekan"}) | {
    "kini", "lalu", "kemudian", "akhirnya", "bahkan", "hanya", "sebanyak", "total", "seluruh", "sementara"}
# ... and verbs (`story_words.is_verb`): "menahan kedua tersangka", "memeriksa ketiga saksi", "bersama kedua menteri"
# (QA, 2026-10-14). A noun the verb rule misses leaves its claim unchecked, as before SYS-158; a verb read as a noun
# would cost a retry, so the rule leans to collective.
_SEKIAN = re.compile(r"\bkesekian\s+kali(?:nya)?\b", re.IGNORECASE)
_SERIES = re.compile(rf"\b(?P<n>dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh|\d+)\s+"
                     r"(?P<unit>hari|pekan|minggu|bulan|sesi|kuartal|tahun|kali)(?:\s+perdagangan)?\s+"
                     r"(?:beruntun|berturut-turut)\b", re.IGNORECASE)
_RECORD = re.compile(r"\b(?P<record>pertama\s+kali(?:nya)?|terendah|tertinggi)\s+sejak\s+", re.IGNORECASE)
_PART = r"(?:(?P<part>awal|pertengahan|akhir)\s+)?"
# The time a record runs from, whole, so "terendah sejak awal Maret" never licenses "terendah sejak awal tahun"
# (QA, 2026-10-14: the key used to be the one word after "sejak"). Else up to three words, to the next
# function word or punctuation (`_record_time`).
_RECORD_TIME = re.compile(
    rf"(?:(?P<day>\d{{1,2}})\s+)?{_PART}(?P<month>{_MONTH_NAME})\b(?:\s+(?P<year>\d{{4}}))?"
    rf"|(?P<dm>\d{{1,2}}/\d{{1,2}})(?:/(?P<dmyear>\d{{2,4}}))?"
    r"|(?:(?P<spanpart>awal|pertengahan|akhir)\s+)?(?P<span>tahun|bulan|pekan|minggu|kuartal|semester)\b"
    r"(?:\s+(?P<which>ini|lalu|\d{4}|[IVX]+\b|\d\b))?"
    r"|(?P<bare_year>\d{4})\b", re.IGNORECASE)
_SERIES_COUNT = {"dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9,
                 "sepuluh": 10}


def _record_time(rest: str) -> Tuple[str, str]:
    """(as written, key) of the time a record runs from; `rest` is the text after its "sejak".
    "awal tahun ini" is keyed "awal tahun"; a month's or a day's year stays in the key (see
    `stated_claims`)."""
    m = _RECORD_TIME.match(rest)
    if m:
        if m.group("month"):
            parts = [m.group("day"), m.group("part"), m.group("month"), m.group("year")]
        elif m.group("dm"):
            parts = [m.group("dm"), m.group("dmyear")]
        elif m.group("span"):
            which = m.group("which")
            parts = [m.group("spanpart"), m.group("span"), None if (which or "").lower() == "ini" else which]
        else:
            parts = [m.group("bare_year")]
        return m.group(0), " ".join(p.lower() for p in parts if p)
    written = []
    for word in re.findall(r"[\w-]+", re.match(r"[\w\s-]*", rest).group(0))[:3]:
        if word.lower() in story_words.STOPWORDS:
            break
        written.append(word)
    return " ".join(written), " ".join(written).lower()


def _collective(before: str, belah: bool) -> bool:
    """A word ordinal after `before` means "both"/"all N", not a count (`ordinal_claims`)."""
    return belah or before in _NOT_A_NOUN or story_words.is_verb(before)


def ordinal_claims(text: str) -> List[Tuple[str, Optional[int], str]]:
    """(claim as written, the count it implies, its key) of every ordinal or series claim in `text`
    (SYS-158 #353): a count the writer inferred, which no digit check sees.
    - "gelombang kedua", "untuk ketiga kalinya", "pemilu ke-5": N. A word ordinal claims a count only
      after a noun or before "kali". After a function word ("kedua negara", "dan ketiga tersangka"),
      after a verb ("menahan kedua tersangka") or before "belah" ("kedua belah pihak") it is a
      collective, not a claim;
    - "untuk kesekian kalinya": at least 3;
    - "tiga hari berturut-turut", "dua pekan beruntun", "tiga kali berturut-turut": N;
    - "pertama kali sejak Maret", "terendah sejak awal tahun": None -- a record, which no count proves.
    The key is what a source must state for the claim to be its own: the word before the ordinal
    and N ("kali N" for "kedua kalinya", "ke-N" for a written number), the series' unit and N, or
    the record with its whole time ("terendah sejak awal maret", "tertinggi sejak 9 januari 2026")."""
    out = []
    for m in _ORDINAL.finditer(text):
        n = int(m.group("n")) if m.group("n") else _ORDINAL_WORDS[m.group("ordinal").lower()]
        before = (m.group("before") or "").lower()
        if m.group("times"):
            key = f"kali {n}"
        elif m.group("n"):
            key = f"ke-{n}"
        elif before and not _collective(before, bool(m.group("belah"))):
            key = f"{before} {n}"
        else:
            continue
        start = m.start() if key == f"{before} {n}" else m.start("ordinal")
        out.append((text[start:m.end("times") if m.group("times") else m.end("ordinal")], n, key))
    out += [(m.group(0), 3, "kesekian") for m in _SEKIAN.finditer(text)]
    out += [(m.group(0), _SERIES_COUNT.get(m.group("n").lower()) or int(m.group("n")),
             f"beruntun {m.group('unit').lower()} {_SERIES_COUNT.get(m.group('n').lower()) or int(m.group('n'))}")
            for m in _SERIES.finditer(text)]
    for m in _RECORD.finditer(text):
        written, key = _record_time(text[m.end():])
        if key:
            record = " ".join(m.group("record").lower().replace("kalinya", "kali").split())
            out.append((m.group(0) + written, None, f"{record} sejak {key}"))
    return out


def stated_claims(source: str) -> Set[str]:
    """The claim keys `source` states (`ordinal_claims`), and each record's key without the year of
    its month or day: "terendah sejak Maret 2026" in a source states "terendah sejak Maret" too, never
    "terendah sejak Maret 2025"; a bare year ("sejak 2019") is the whole time and is kept."""
    keys = {key for _, _, key in ordinal_claims(source)}
    return keys | {key.rsplit(" ", 1)[0] for key in keys if re.search(r" sejak \S.* \d{4}$", key)}


_CHANGE_VERBS = (r"bertambah|naik|meningkat|turun|berkurang|menurun|melonjak|anjlok|merosot|menguat|melemah|"
                 r"membengkak|menyusut|tumbuh")
# "Kini jumlah personel yang dimutasi bertambah menjadi 199 orang": a figure told as the new value of an earlier one.
# SYS-170 (#367): news writes it with "hingga / sampai" (914 articles) and "ke angka / level / posisi" (320) as well
# as "(men)jadi" (3,462). "naik hingga 5%" may be a range ("up to"): the source side decides, as for "menjadi". The
# figure is never a date's day: "naik sejak 1 Oktober hingga 12 Oktober" claims no 12.
# SYS-172 (#371): bare "ke N" (425 articles, "melemah ke 17.930"), up to two words before N ("hingga mencapai",
# "menjadi total", "ke angka"), and a comma after the verb ("bertambah, menjadi 199").
_CHANGE_TO = r"(?:men)?jadi|hingga|sampai|ke"
_CHANGE_BEFORE_N = r"sekitar|sebesar|sebanyak|hampir|lebih\s+dari|lebih\s+kurang|mencapai|total|angka|level|posisi"
# SYS-175 (#374): "mencapai" is the to-word itself only right after the verb ("naik mencapai 13,74 persen", 55
# sentences in the corpus). After a gap it is mostly another noun's verb, often the earlier value: "turun 35,30% dari
# bulan sebelumnya yang mencapai 41.201 unit" (1,181 sentences).
_CHANGE_TO_AFTER = rf"(?:\s+\S+){{0,8}}?\s+(?:{_CHANGE_TO})|\s+mencapai"
_CHANGE_CLAIM = re.compile(rf"\b(?:{_CHANGE_VERBS})\b,?(?:{_CHANGE_TO_AFTER})\s+"
                           rf"(?:(?:{_CHANGE_BEFORE_N})\s+){{0,2}}"
                           r"(?:Rp|US\$|\$)?\s?(?P<number>\d+(?:[.,]\d+)*)"
                           rf"(?![.,]?\d)(?!\s*/|\s+(?:{_MONTH_NAME})\b)", re.IGNORECASE)
# SYS-176 (#375): a weekday may stand before the date, "Hingga Senin (12/10)", "per Senin, 12/10" (2,096 articles), but
# never alone: a bare "hingga Senin" may end a list.
_WEEKDAY_BEFORE_DATE = rf"(?:(?:hari\s+)?(?:{'|'.join(copy.DAYS)}),?\s*\(?(?=\d{{1,2}}(?:/|\s+(?:{_MONTH_NAME})\b)))?"
_TIME_AFTER = (rf"{_WEEKDAY_BEFORE_DATE}"
               rf"(?:(?:awal|pertengahan|akhir)\s+)?(?:{_MONTH_NAME}|tahun|kuartal|semester|periode|pekan|bulan|"
               rf"hari\s+ini|kini|saat\s+ini|\d{{1,2}}/\d{{1,2}}|\d{{1,2}}\s+(?:{_MONTH_NAME})|\d{{4}})\b")
# What makes a source's figure a running total or the result of a change: a change verb; an accumulation word;
# or a running period, "hingga / sampai / per / sepanjang / sejak" + a time. Not a bare "hingga": the 2026-10-11
# Polri headline "Rombak 199 Personel Polri, Kakorlantas hingga Wakabaintelkam Diganti" is a list, not a total.
# Not a bare "total" either: "Total ada 199 pejabat Polri yang dirotasi" (two 10-11 Polri articles) is the size
# of that one telegram, and it let the arc's "bertambah menjadi 199" through.
_TOTAL_OR_CHANGE = re.compile(rf"\b(?:{_CHANGE_VERBS}|kumulatif|akumulasi)\b"
                              rf"|\b(?:hingga|sampai|per|sepanjang|sejak|s\.d\.?|s/d)\s+{_TIME_AFTER}"
                              r"|\bdari\s+(?:Rp|US\$|\$)?\s?\d", re.IGNORECASE)


def _sentences(text: str) -> List[str]:
    """The sentences of `text`; "s.d." ("sampai dengan") ends none (SYS-191: "berlaku s.d. November 2026")."""
    return [s for s in re.split(r"(?<=[.!?])(?<!\bs\.d\.)\s+|\n+", text, flags=re.IGNORECASE) if s.strip()]


def unbacked_changes(text: str, source: str) -> List[str]:
    """SYS-161 (#356): the change claims of `text` -- "(bertambah|naik|turun|...) menjadi / hingga / ke
    (angka|mencapai|total) N" (SYS-170/172), "<verb> mencapai N" (SYS-175) -- whose N
    no source sentence states as a running total or a change: every sentence of `source` holding N (by
    value) lacks a change verb, an accumulation word and a running period (`_TOTAL_OR_CHANGE`). "Kini ... bertambah
    menjadi 199 orang" read two separate Polri telegrams (88, then 199) as a running total; the bansos,
    Bulog and PHK figures it was right for are each stated "hingga akhir September", "sampai awal
    Oktober", "sepanjang Januari-September". A claim whose N no source holds at all is left to
    `unsupported_number`."""
    held = [(s, {value for number in _NUMBER.findall(s) for value in values(number)}) for s in _sentences(source)]
    out = []
    for m in (m for sentence in _sentences(text) for m in _CHANGE_CLAIM.finditer(sentence)):
        wanted = values(m.group("number"))
        holding = [s for s, available in held if wanted & available]
        if holding and not any(_TOTAL_OR_CHANGE.search(s) for s in holding):
            out.append(m.group(0))
    return out


# SYS-186 (#387): "hingga / sampai <time>" states an END point. The live 10-16 edition printed "pembekuan ... masih
# berlanjut hingga review November 2026" where the source said the freeze runs on "setelah evaluasi indeks pada
# November 2026", "hingga semester II-2027". The date guard accepted it: the source names November 2026. So an end
# point must be one a source sentence states as an end: "hingga / sampai / s.d. / per" before it, or a range's dash
# ("Januari-September 2026"). "setelah", "sejak", "paling lambat" never are. Up to two words may stand between
# ("hingga review November 2026"), never a number ("naik hingga 5 persen pada Oktober" ends no period) nor a word
# that attaches the time to something else ("hingga level tertinggi pada Oktober"). Only an absolute time is read:
# a month, a date, a year, a semester or quarter. "hingga akhir pekan" / "hingga tahun depan" are future times,
# judged by key (`unstated_future_times`).
_YEAR = r"(?:19|20)\d{2}"
_ORDINAL_OF = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "1": 1, "2": 2, "3": 3, "4": 4, "pertama": 1, "kedua": 2,
               "ketiga": 3, "keempat": 4}
_END_TIME = (rf"(?:(?P<part>awal|pertengahan|akhir)\s+)?(?:"
             rf"(?:(?P<day>\d{{1,2}})\s+)?(?P<month>{_MONTH_NAME})\b(?:\s+(?P<month_year>{_YEAR}))?"
             rf"|(?P<period>semester|kuartal|triwulan)\s+(?P<ordinal>iv|i{{1,3}}|[1-4]|pertama|kedua|ketiga|keempat)\b"
             rf"(?:\s*[-/]?\s*(?P<period_year>{_YEAR}))?"
             rf"|(?:tahun\s+)?(?P<year>{_YEAR})"
             rf"|(?P<short_day>\d{{1,2}})/(?P<short_month>\d{{1,2}})(?:/(?P<short_year>\d{{2,4}}))?)(?![\w/])")
# SYS-186 send-back (#387): up to three gap words, the last of which may be "pada" ("hingga evaluasi indeks pada November
# 2026", the live false fact rephrased). A function word, a digit or a degree word ("hingga level tertinggi pada
# Oktober") in the gap still attaches the time to something else.
_END_GAP = (r"(?P<gap>(?:\s+(?!(?:pada|di|ke|dari|sejak|dengan|yang|dan|atau|setelah|sebelum|"
            r"(?:level|posisi|puncak|tertinggi|terendah|rekor)(?:nya)?)\b)[^\W\d_]+){0,3}?)(?:\s+pada)?")
# SYS-191 (#392): an end written without "hingga" -- "berakhir pada review November 2026", "baru dicabut pada November
# 2026", "berlaku s.d. November 2026" -- is an end point in the prose too, and states one in a source. Send-back
# (#403): the stop verbs too, "dihentikan / diakhiri / berhenti pada November 2026".
_END_OPEN = (r"hingga|sampai(?:\s+dengan)?|s\.d\.?|s/d|"
             r"(?:berakhir|diakhiri|selesai|dicabut|berhenti|terhenti|dihentikan)(?:\s+pada)?")
# A deadline ("paling lambat November 2026") is an end point in the prose. In a source it states when something is
# due, not until when something lasts, so it backs only a prose deadline (SYS-186's "Keputusan diumumkan paling lambat
# November 2026" backs no "Kebijakan berlanjut hingga November 2026").
_DEADLINE = r"paling\s+lambat|selambat-lambatnya"
# QA 2026-10-20 (#417): "rampung / tuntas / habis / ditutup pada <time>" ends a period too ("Pembekuan rampung pada
# November 2026"; corpus: "rampung pada" 401, "ditutup pada" 349). The time must follow "pada" at once: "IHSG ditutup
# melemah pada 12 Oktober" is a close of trading, not an end point.
# QA 2026-11-06 (#445, owner-narrowed under ADR-031): "diselesaikan pada" too, seen in arc prose ("... segera
# diselesaikan pada akhir September", arcs-v2 2026-10-11).
_END_CLOSE = r"(?P<close>(?:rampung|tuntas|habis|ditutup|diselesaikan)\s+pada)"
_END_POINT = re.compile(rf"(?<![\w.])(?:(?:(?P<deadline>{_DEADLINE})|{_END_OPEN}){_END_GAP}|{_END_CLOSE})\s+{_END_TIME}",
                        re.IGNORECASE)
_STATED_END = re.compile(rf"(?:(?<![\w.])(?:(?:(?P<deadline>{_DEADLINE})|(?P<open>{_END_OPEN}|per)){_END_GAP}"
                         rf"|{_END_CLOSE})\s+|(?<=\w)\s*[-–]\s*){_END_TIME}",
                         re.IGNORECASE)
# SYS-186 send-back (#406): "asap meluas hingga Riau pada akhir Oktober" says how far, not until when. A gap that opens
# on a name after a verb of spread is a place; any other gap, a name included ("hingga review indeks MSCI November
# 2026"), still attaches the time to an end.
_SPREAD = re.compile(r"\b(?:meluas|menyebar|tersebar|merambat|menjalar|merembet|bergerak|mengalir|menjangkau|"
                     r"menembus|terasa|dirasakan|terdengar|"
                     # QA 2026-10-20 (#418): verbs of extent ("antrean mengular hingga Cikampek", 155 in the corpus)
                     r"mengular|memanjang|membentang|merendam|terendam|menggenangi|tergenang)\b[^,;:]*$", re.IGNORECASE)
# ... and a range of places: "dari Sabang hingga Merauke" (#418). A month after "dari" is no name.
_FROM_PLACE = re.compile(r"\bdari\s+([^\W\d_][\w-]*(?:\s+[^\W\d_][\w-]*){0,2})\s*$", re.IGNORECASE)
_THEN_PADA = re.compile(r"\s+pada\b", re.IGNORECASE)
# QA 2026-11-08 (#454): a source states a completion's time in other words too -- "diselesaikan secara damai pada
# Oktober 2026", "diselesaikan Senin (12/10)", "mudah-mudahan akhir September selesai". Up to two words may stand
# between the verb and its time, on either side; never a negation, nor a word that puts the time before or after
# the act ("diselesaikan setelah Oktober", "belum selesai"). Such a completion backs only a prose completion
# (`_END_CLOSE`): it says when an act was done, not until when something lasts.
_COMPLETED = r"(?:di)?selesai(?:kan)?|rampung|tuntas|dituntaskan"
_SHIFT = r"sejak|setelah|sesudah|sebelum|usai|pasca|paling|melewati|hingga|sampai"
_COMPLETION_GAP = (rf"(?:\s+(?!(?:pada|{_SHIFT}|yang|dan|atau|tidak|tak|"
                   r"belum|bukan|batal|gagal)\b)[^\W\d_]+){0,2}?")
_COMPLETED_OPEN = re.compile(r"selesai", re.IGNORECASE)
_COMPLETED_THEN_TIME = re.compile(rf"(?<!\w)(?:{_COMPLETED})\b{_COMPLETION_GAP}(?:\s+pada)?\s+\(?{_END_TIME}",
                                  re.IGNORECASE)
_TIME_THEN_COMPLETED = re.compile(rf"(?<![\w/]){_END_TIME}{_COMPLETION_GAP}\s+(?:{_COMPLETED})\b", re.IGNORECASE)
_NOT_DONE = re.compile(r"\b(?:tidak|tak|belum|bukan|batal|gagal)\s*$", re.IGNORECASE)
# QA 2026-11-11 (#459): a shift word before a time-first completion puts the act before or after that time, as in the
# gap: "dimulai setelah (musim hujan) Desember 2026 selesai" completes nothing in December.
_SHIFTED = re.compile(rf"\b(?:{_SHIFT})(?:\s+[^\W\d_]+){{0,2}}\s*$", re.IGNORECASE)
# SYS-206 (#464): a source that only expects a completion ("diperkirakan selesai pada Desember 2026", a hedge up to two
# words before it) backs a prose completion that keeps the hedge, never one that states it as done.
_HEDGED = re.compile(rf"(?:{causal_check._HEDGE.pattern})(?:\s+[^\W\d_]+){{0,2}}\s*$",
                     re.IGNORECASE)
# SYS-186 send-back: "berlaku per November 2026" is a START ("from November"); "Defisit APBN per 30 September" ends.
_STARTS_PER = re.compile(r"\b(?:berlaku|mulai|efektif)\s*$", re.IGNORECASE)


def _hedged(before: str) -> bool:
    return bool(_HEDGED.search(before))


def _end_key(m) -> frozenset:
    """The parts of an end time: "akhir Juni 2027" is {part akhir of a month, month 6, year 2027}. A part is keyed
    with its unit (SYS-186 send-back): "akhir 2027" is December 2027, never the end of June 2027."""
    g = {k: (v or "").lower() for k, v in m.groupdict().items()}
    unit = "month" if g["month"] else "period" if g["period"] else "year"
    key = {("part", g["part"], unit)} if g["part"] else set()
    if g["month"]:
        key |= {("month", _MONTH_OF[g["month"]])} | ({("day", int(g["day"]))} if g["day"] else set())
    if g["period"]:
        key.add((g["period"].replace("triwulan", "kuartal"), _ORDINAL_OF[g["ordinal"]]))
    if g["short_month"]:
        key |= {("day", int(g["short_day"])), ("month", int(g["short_month"]))}
    year = g["month_year"] or g["period_year"] or g["year"] or (g["short_year"] if len(g["short_year"]) == 4 else "")
    return frozenset(key | ({("year", int(year))} if year else set()))


def _from_place(before: str, *, range_only: bool = False) -> bool:
    """Whether `before` ends on "dari <name>". With `range_only`, every word after "dari" must be a name: "dari
    Sabang" opens a range of places, "dari MSCI berlaku" names who, not where from (#458)."""
    m = _FROM_PLACE.search(before)
    if not (m and story_words.names(f"x {m.group(1)}")):
        return False
    return not range_only or all(story_words.names(f"x {w}") for w in m.group(1).split())


def _ends(pattern, text: str) -> list:
    """`pattern`'s matches in `text`, less a place after a verb of spread (`_SPREAD`, #406) or after "dari <place>"
    (#418). A name a bare year follows at once is a named time, an end point (#446: "dari Garuda Indonesia berlaku
    hingga Lebaran 2027"). Before "pada" it is a place; before a month it is one only after a verb of spread or in a
    bare range of places (#453: "dari Sabang hingga Merauke akhir Oktober"), not after "dari <name> <verb>" (#458:
    "dari MSCI berlaku hingga Review November 2026" is a named event)."""
    out = []
    for m in pattern.finditer(text):
        gap = (m.group("gap") or "").split()
        before = text[:m.start()]
        place = False
        if gap and story_words.names(f"x {gap[0]}"):
            if _THEN_PADA.match(text, m.end("gap")):
                place = _SPREAD.search(before) or _from_place(before)
            elif not m.group("year"):
                place = _SPREAD.search(before) or _from_place(before, range_only=True)
        if not place:
            out.append(m)
    return out


def end_points(text: str) -> List[Tuple[str, frozenset]]:
    """(phrase as written, key) of every end point in `text`: "hingga / sampai / s.d. <time>", "berakhir / selesai /
    dicabut / dihentikan (pada) <time>", "paling lambat <time>"."""
    return [(m.group(0), _end_key(m)) for m in _ends(_END_POINT, text or "")]


def _subject_roots(text: str) -> Set[str]:
    return {story_words.root(w) for w in story_words.content_words(text)}


def _stated_ends(source: str) -> List[Tuple[frozenset, Set[str], bool, bool]]:
    """(key, the roots of its sentence, whether it is a deadline, whether it is a hedged completion) of every end
    time `source` states, never a "berlaku per" start."""
    out = []
    for sentence in _sentences(source or ""):
        roots = _subject_roots(sentence)
        out += [(_end_key(m), roots, bool(m.group("deadline")),
                 bool(m.group("close") or _COMPLETED_OPEN.match(m.group("open") or "")) and _hedged(sentence[:m.start()]))
                for m in _ends(_STATED_END, sentence)
                if not _NOT_DONE.search(sentence[:m.start()])  # SYS-201: a denied end states none
                if not ((m.group("open") or "").lower() == "per" and _STARTS_PER.search(sentence[:m.start()]))]
    return out


def _shares(subject: Set[str], roots: Set[str]) -> bool:
    return not subject or any(story_words.meets(r, roots) for r in subject)


def _stated_completions(source: str) -> List[Tuple[frozenset, Set[str], bool]]:
    """(key, the roots of its sentence, whether it is hedged) of every completion time `source` states (#454), never
    a negated one, nor a time-first one a shift word puts before or after the act (#459)."""
    out = []
    for sentence in _sentences(source or ""):
        roots = _subject_roots(sentence)
        out += [(_end_key(m), roots, _hedged(sentence[:m.start()])) for m in _COMPLETED_THEN_TIME.finditer(sentence)
                if not _NOT_DONE.search(sentence[:m.start()])]
        out += [(_end_key(m), roots, _hedged(sentence[:m.start()])) for m in _TIME_THEN_COMPLETED.finditer(sentence)
                if not (_NOT_DONE.search(sentence[:m.start()]) or _SHIFTED.search(sentence[:m.start()]))]
    return out


def unbacked_end_times(text: str, source: str) -> List[str]:
    """SYS-186: the end points of `text` that no source states as an end: every part of the prose time (day, month,
    year, part with its unit, semester or quarter) must be in one end time of `source`. A less precise prose time is
    backed by a more precise one ("hingga 2027" by "hingga semester II-2027"), never the reverse. A source's deadline
    backs only a prose deadline.

    SYS-193 (#394): and by one whose sentence shares a content word with the prose clause: "Pembekuan saham berlanjut
    hingga 2026" is not backed by "Defisit APBN hingga September 2026". The clause is the one before the end point,
    or, for a fronted end (send-back #404: "Hingga 2026, pembekuan saham berlanjut."), the one after it; a clause with
    no content word on either side is matched by its time alone.

    #454: a prose completion ("diselesaikan pada <time>") is backed by a source completion as well
    (`_stated_completions`)."""
    stated = _stated_ends(source)
    completed = None
    out = []
    for sentence in _sentences(text or ""):
        for m in _ends(_END_POINT, sentence):
            key, deadline = _end_key(m), bool(m.group("deadline"))
            subject = _subject_roots(re.split(r"[,;:]", sentence[:m.start()])[-1])
            if not subject:
                subject = _subject_roots(re.split(r"[,;:]", sentence[m.end():].lstrip(" ,;:"))[0])
            keeps_hedge = _hedged(sentence[:m.start()])
            if any(key <= s and (deadline or not due) and _shares(subject, roots) and (keeps_hedge or not hedged)
                   for s, roots, due, hedged in stated):
                continue
            if m.group("close"):
                completed = _stated_completions(source) if completed is None else completed
                if any(key <= s and _shares(subject, roots) and (keeps_hedge or not hedged)
                       for s, roots, hedged in completed):
                    continue
            out.append(m.group(0))
    return out


# SYS-190 (#391): a whole month ("Desember", "bulan Desember", "November 2026", "November mendatang"), a semester or
# quarter ("semester II 2026"), or a part of a year ("akhir 2026", "akhir tahun 2026") is a time an arc may write for
# a schedule that no other table reads. The number guard sees only "2026", which every source states in "(12/10/2026)".
# Read with `_END_TIME`, so a period is parsed one way for end points and for schedules.
_PERIOD = re.compile(rf"(?<![\w/]){_END_TIME}(?:\s+(?:mendatang|depan)\b)?", re.IGNORECASE)
_YEAR_PART_LAST_MONTH = {"awal": 4, "pertengahan": 8, "akhir": 12}


def _period(m, today: date) -> Optional[Tuple[frozenset, Optional[date]]]:
    """(key, last day) of a period match. The last day is None for what the arcs' period check does not judge: a
    date (the date guard's), a part of a month (judged by its span, `relative_times`), a bare year. A month or
    period without a year is this year's, or next year's when that month is already past and "mendatang/depan"
    follows. A semester past II is no period."""
    key = _end_key(m)
    g = {k: (v or "").lower() for k, v in m.groupdict().items()}
    ahead = bool(re.search(r"(?:mendatang|depan)$", m.group(0), re.IGNORECASE))
    if g["month"]:
        month = _MONTH_OF[g["month"]]
        year = int(g["month_year"]) if g["month_year"] else today.year + (ahead and month < today.month)
        key = (key - {k for k in key if k[0] == "year"}) | {("year", year)}
        whole = not g["day"] and not g["part"]
        return frozenset(key), _whole_month(month, year)[1] if whole else None
    if g["period"]:
        kind, n = g["period"].replace("triwulan", "kuartal"), _ORDINAL_OF[g["ordinal"]]
        if kind == "semester" and n > 2:
            return None
        year = int(g["period_year"] or today.year)
        return frozenset(key | {("year", year)}), _whole_month((6 if kind == "semester" else 3) * n, year)[1]
    if g["short_month"]:
        if not 1 <= int(g["short_month"]) <= 12:
            return None
        year = int(g["short_year"]) if len(g["short_year"]) == 4 else today.year
        return frozenset(key | {("year", year)}), None
    year = int(g["year"])
    return key, _whole_month(_YEAR_PART_LAST_MONTH[g["part"]], year)[1] if g["part"] else None


def future_periods(text: str, today: date) -> List[Tuple[int, int, str, frozenset, date]]:
    """(start, end, phrase as written, key, last day) of every whole month, semester/quarter or year part in `text`
    (SYS-190), whether or not it is over: which ones a field must back is the caller's (`story_arc`)."""
    out = []
    for m in _PERIOD.finditer(text or ""):
        found = _period(m, today)
        if found and found[1]:
            out.append((m.start(), m.end(), m.group(0), found[0], found[1]))
    return out


def stated_periods(text: str, today: date) -> Set[frozenset]:
    """The period keys `text` states, dates and month parts included: "akhir Desember" and "15 Desember" each state
    "Desember" (a key holding the prose key backs it, as `unstated_future_times` lets a part state its whole)."""
    return {found[0] for found in (_period(m, today) for m in _PERIOD.finditer(text or "")) if found}


def off_subject(judul: str, inti: str, related: Dict[int, str]) -> Tuple[List[str], List[int]]:
    """(anchors, strays) for SYS-80 (#236). The anchors are the summary's names
    (`story_words.names` of judul + inti) that a related article mentions. A
    stray is a related article that mentions none of them and fewer than
    ANCHOR_MIN_JUDUL_WORDS of the judul's content words: it is not about the
    story's subject (2026-10-04: "10 Saham Paling Babak Belur, FORU Paling
    Parah" marked `terkait` under "Saham Haji Isam beragam", supplying a FORU
    bullet; it names neither Haji Isam nor PACK, and shares only "saham" with
    the judul). The judul's words let an article that names the subject in
    other words pass ("short selling" without "BEI"; "Perancis" for
    "Prancis"; replay 2026-10-05: names alone flagged ~15 related articles in
    22 refusals). No anchor, no check: a summary without a name an article
    states ("Harga emas naik") cannot be held to one."""
    vocabulary = {i: story_words.vocabulary(text) for i, text in related.items()}
    anchors = sorted(w for w in story_words.names(f"{judul}. {inti}") if any(w in v for v in vocabulary.values()))
    if not anchors:
        return [], []
    judul_words = set(story_words.content_words(judul))
    return anchors, [i for i, v in vocabulary.items()
                     if not v.intersection(anchors) and len(judul_words & v) < ANCHOR_MIN_JUDUL_WORDS]


_SHORT_DATE_WITH_YEAR = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/((?:19|20)\d{2}))?(?![\d/])")
_CLAUSE_SPLIT = re.compile(r"[,;:]|[.!?](?:\s|$)")
_FUTURE_DATE_CUE = re.compile(
    r"\b(?:akan|bakal|segera|hendak|siap|siapkan|menyiapkan|di(?:per)?siapkan|menyusul"
    r"|mulai|berlaku|berlangsung|digelar|digulirkan"
    r"|(?:di|ter|men)?jadwal(?:kan)?"
    r"|(?:di)?target(?:kan)?|menargetkan"
    r"|(?:di|me)?rencana(?:kan|nya)?|berencana"
    r"|dijanji(?:kan)?|berjanji|menjanjikan"
    r"|dipastikan|diharapkan|berharap|mengharapkan"
    r"|(?:di|mem)?perkirakan|(?:di|mem)?prediksi|(?:di|mem)?proyeksi(?:kan)?|(?:di|mem)?prakirakan"
    r"|dicanangkan|berpotensi|diestimasi(?:kan)?|diagendakan|diupayakan"
    r"|(?:di|meng)?imbau|himbau|tenggat|batas\s+waktu|paling\s+lambat|hingga|sampai|s\.d\.?|s/d|menuju|jelang|menjelang"
    # SYS-407 (#817): schedule words the 16-31 Dec 2026 editions were refused over.
    r"|dibacakan|disalurkan|dibuka|ditutup|menggelar|menyelenggarakan|memberlakukan|diberlakukan|memperingatkan"
    r"|membatalkan|potensi|sebelum|cum\s+dividen|ex\s+date)\b",
    re.IGNORECASE,
)
_ENTITY_SLASH = re.compile(r"(?<![A-Za-z0-9/])([A-Z][A-Za-z]{1,})/([A-Z][A-Za-z]{1,})(?![A-Za-z0-9/])")
_ALLOWLISTED_SLASHES = frozenset({
    "tni/polri", "polri/tni", "dpr/mpr", "mpr/dpr", "dpr/dpd",
    "kementerian/lembaga", "bumn/bumd", "rt/rw", "sd/mi", "smp/mts",
    "sma/smk", "sma/ma", "wni/wna", "cpns/pppk", "pns/pppk", "asn/pppk",
    "bbm/lpg", "usd/idr", "idr/usd", "eur/usd", "usd/jpy", "gbp/usd",
    "aud/usd", "usd/cny", "sgd/idr",
})


def _resolve_date(day: int, month: int, year_text: Optional[str], digest_date: date) -> Optional[date]:
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return None
    if year_text:
        try:
            return date(int(year_text), month, day)
        except ValueError:
            return None
    return resolve(day, month, digest_date)


def _explicit_date_spans(text: str, digest_date: date) -> List[Tuple[int, int, str, date]]:
    found = []
    for m in _LONG_DATE.finditer(text):
        resolved = _resolve_date(int(m.group(1)), _MONTH_OF[m.group(2).lower()], m.group(3), digest_date)
        if resolved is not None:
            found.append((m.start(), m.end(), m.group(0), resolved))
    for m in _SHORT_DATE_WITH_YEAR.finditer(text):
        resolved = _resolve_date(int(m.group(1)), int(m.group(2)), m.group(3), digest_date)
        if resolved is not None:
            found.append((m.start(), m.end(), m.group(0), resolved))
    return sorted(found)


def _clause_has_future_cue(sentence: str, pos: int) -> bool:
    clauses = list(_CLAUSE_SPLIT.finditer(sentence))
    boundaries = [0] + [m.end() for m in clauses] + [len(sentence)]
    idx = 0
    for k in range(len(boundaries) - 1):
        if boundaries[k] <= pos < boundaries[k + 1]:
            idx = k
            break
    clause = sentence[boundaries[idx]:boundaries[idx + 1]]
    if _FUTURE_DATE_CUE.search(clause):
        return True
    if idx > 0 and not any(story_words.is_verb(w) for w in story_words.WORD.findall(clause)):
        return bool(_FUTURE_DATE_CUE.search(sentence[boundaries[idx - 1]:boundaries[idx]]))
    return False


def unhedged_future_dates(text: str, digest_date: date) -> List[str]:
    """Explicit calendar dates strictly after `digest_date` that lack a future/schedule cue in their clause."""
    out = []
    for sentence in _sentences(text or ""):
        for start, _, written, resolved in _explicit_date_spans(sentence, digest_date):
            if resolved > digest_date and not _clause_has_future_cue(sentence, start):
                out.append(written)
    return out


def suspicious_entity_slashes(text: str, sources: Sequence[str]) -> List[str]:
    """Slashed proper-noun tokens (`A/B`) not allowlisted and corroborated by <= 1 of >= 2 `sources`."""
    source_list = [sources] if isinstance(sources, str) else list(sources)
    min_corroboration = 2 if len(source_list) >= 2 else 1
    out, seen = [], set()
    for m in _ENTITY_SLASH.finditer(text or ""):
        token = m.group(0)
        key = token.lower()
        if key in seen or key in _ALLOWLISTED_SLASHES:
            continue
        pattern = re.compile(rf"(?<![A-Za-z0-9/]){re.escape(token)}(?![A-Za-z0-9/])", re.IGNORECASE)
        if sum(bool(pattern.search(src)) for src in source_list) < min_corroboration:
            seen.add(key)
            out.append(token)
    return out
