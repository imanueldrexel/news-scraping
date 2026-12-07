"""SYS-296 (#609, ADR-037 §1 M8 / §3.7 / E5): how many IDX trading days carry an outlet top-gainer/loser recap
headline by 17:30 WIB? $0: read-only SQL, no LLM.

    venv\\Scripts\\python.exe scripts/experiments/ticker_e5_recap.py

Trading days are weekdays minus IDX_HOLIDAYS, from 2026-11-01 through the last one before today (WIB): today's
articles are not all crawled yet. A recap is a fast-lane headline naming the day's top gainers/losers
(`is_recap_headline`); it belongs to the trading day it was published on (`sitemaps.published_at` in WIB, else
its `posted_at` with no time). Per day:
- covered: a dated recap at or before the cutoff;
- late: only dated recaps after it (each such recap is counted in `late_recaps`);
- undated: a recap with no publication time and no covering one, so the day cannot be judged; it is left out of
  the denominator and counted apart;
- none: no recap.
Coverage = covered / measurable days, per source and for the union. Publish-time p50/p90 (nearest rank) are of
each day's earliest dated recap. E5 RECOMMENDATION: FIXED iff union coverage >= 0.80, else OPTIONAL (no bar: it
decides whether the 17:30 post's recap line is a fixed element).
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
import math
from pathlib import Path
import re
import sys
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
_THIS_DIR = Path(__file__).resolve().parent
for _p in (str(_THIS_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

WIB = timezone(timedelta(hours=7))
START = date(2026, 11, 1)
CUTOFF = "17:30"
FIXED_AT = 0.80
FASTLANE_SOURCES = ("KONTAN", "IDXCHANNEL", "KOMPAS", "CNBC", "WARTAEKONOMI", "EMITENNEWS", "INVESTORID",
                    "BERITASATU")
# IDX exchange holidays on weekdays from START on (2026 SKB calendar: Christmas, its cuti bersama, and the
# year-end closure). Extend it before the window reaches 2027.
IDX_HOLIDAYS = frozenset({date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 31)})

MOVERS = re.compile(r"\btop[\s-]*(gainers?|losers?)\b", re.I)
_MONTHS = frozenset(("januari februari maret april mei juni juli agustus september oktober november "
                     "desember").split())
# not the day's closing recap: weekly or monthly lists, and morning or midday sessions
NOT_DAILY = re.compile(r"\b(sepekan|pekan ini|pekan depan|seminggu|sebulan|bulan ini|sesi i|sesi 1|sesi pertama|"
                       r"pagi|awal perdagangan|pembukaan|" + "|".join(sorted(_MONTHS)) + r")\b", re.I)
_DAY_DATE = re.compile(r"\b(senin|selasa|rabu|kamis|jumat)\b|\(\d{1,2}/\d{1,2}", re.I)


class Article(NamedTuple):
    source: str
    headline: str
    published_at: Optional[datetime]
    posted_at: int


def is_recap_headline(headline: str, source: str) -> bool:
    """Whether a fast-lane headline is an outlet's daily top-gainer/top-loser recap."""
    head = headline or ""
    if source not in FASTLANE_SOURCES or not MOVERS.search(head):
        return False
    for m in NOT_DAILY.finditer(head):
        word = m.group(1).lower()
        # a month name is fine inside a dated day ("Senin 2 November 2026"); alone it is a monthly list
        if word in _MONTHS and _DAY_DATE.search(head):
            continue
        return False
    return True


def trading_days(start: date, end: date) -> List[date]:
    days, d = [], start
    while d <= end:
        if d.weekday() < 5 and d not in IDX_HOLIDAYS:
            days.append(d)
        d += timedelta(days=1)
    return days


def _day(a: Article) -> date:
    if a.published_at is not None:
        return a.published_at.astimezone(WIB).date()
    p = int(a.posted_at)
    return date(p // 10000, (p // 100) % 100, p % 100)


def _nearest_rank(sorted_values: Sequence[time], q: float) -> Optional[str]:
    if not sorted_values:
        return None
    return sorted_values[max(1, math.ceil(q * len(sorted_values))) - 1].strftime("%H:%M")


def compute_coverage(rows: Iterable[Article], days: Sequence[date], cutoff_wib: str = CUTOFF,
                     out: Callable[[str], None] = print) -> dict:
    """Per-source and union recap coverage by `cutoff_wib` over `days`; prints the report and returns it."""
    h, m = map(int, cutoff_wib.split(":"))
    cutoff = time(h, m)
    wanted = set(days)
    dated: Dict[date, Dict[str, List[time]]] = defaultdict(lambda: defaultdict(list))
    undated: Dict[date, set] = defaultdict(set)
    for a in rows:
        if not is_recap_headline(a.headline, a.source):
            continue
        d = _day(a)
        if d not in wanted:
            continue
        if a.published_at is None:
            undated[d].add(a.source)
        else:
            dated[d][a.source].append(a.published_at.astimezone(WIB).time().replace(second=0, microsecond=0))

    sources = sorted({s for per in dated.values() for s in per} | {s for ss in undated.values() for s in ss})
    covered_by: Dict[str, int] = {s: 0 for s in sources}
    covered = late = 0
    unmeasurable = []
    earliest: List[time] = []
    for d in days:
        times = {s: sorted(ts) for s, ts in dated.get(d, {}).items()}
        late += sum(t > cutoff for ts in times.values() for t in ts)
        on_time = {s for s, ts in times.items() if ts[0] <= cutoff}
        if times:
            earliest.append(min(ts[0] for ts in times.values()))
        if not on_time and undated.get(d):
            unmeasurable.append(d)
            continue
        covered += bool(on_time)
        for s in on_time:
            covered_by[s] += 1
    measurable = len(days) - len(unmeasurable)
    earliest.sort()
    res = {
        "trading_days": len(days), "measurable_days": measurable, "undated_days": len(unmeasurable),
        "covered_days": covered, "union_coverage": covered / measurable if measurable else 0.0,
        "per_source": {s: covered_by[s] / measurable if measurable else 0.0 for s in sources},
        "per_source_days": covered_by, "late_recaps": late,
        "p50": _nearest_rank(earliest, 0.50), "p90": _nearest_rank(earliest, 0.90),
        "unmeasurable": [d.isoformat() for d in unmeasurable],
    }
    res["recommendation"] = "FIXED" if res["union_coverage"] >= FIXED_AT else "OPTIONAL"
    span = f"{days[0].isoformat()}..{days[-1].isoformat()}" if days else "(none)"
    out(f"trading days {span}: {len(days)} ({measurable} measurable; {len(unmeasurable)} with only undated "
        f"recaps left out: {', '.join(res['unmeasurable']) or '-'})")
    for s in sources:
        out(f"  {s:<12} <= {cutoff_wib} WIB on {covered_by[s]}/{measurable} days = {res['per_source'][s]:.3f}")
    out(f"union <= {cutoff_wib} WIB coverage: {covered}/{measurable} = {res['union_coverage']:.3f} "
        f"(FIXED needs >= {FIXED_AT:.2f})")
    out(f"late recaps (after {cutoff_wib} WIB): {late}")
    out(f"earliest recap of the day, publish time WIB: p50 {res['p50']}, p90 {res['p90']} (n={len(earliest)})")
    out(f"E5 RECOMMENDATION: {res['recommendation']}")
    return res


def load_articles(start: date, end: date) -> List[Article]:
    """Fast-lane headlines whose posted day or WIB publication day falls in start..end (read-only)."""
    import ticker_e1 as e1  # loads .env
    con = e1._connect_readonly()
    try:
        cur = con.cursor()
        cur.execute(
            "SELECT sources, headline, published_at, posted_at FROM sitemaps "
            "WHERE posted_at BETWEEN %s AND %s AND sources = ANY(%s) AND headline ~* 'top[[:space:]-]*(gainer|loser)'",
            (int((start - timedelta(days=1)).strftime("%Y%m%d")), int((end + timedelta(days=1)).strftime("%Y%m%d")),
             list(FASTLANE_SOURCES)))
        return [Article(src, head or "", pub, int(posted)) for src, head, pub, posted in cur.fetchall()]
    finally:
        con.close()


def main() -> int:
    today = datetime.now(WIB).date()
    days = trading_days(START, today - timedelta(days=1))
    if not days:
        raise SystemExit("SYS-296: no completed trading day since 2026-11-01")
    rows = load_articles(days[0], days[-1])
    recaps = [a for a in rows if is_recap_headline(a.headline, a.source)]
    print(f"recap headlines in the window: {len(recaps)} of {len(rows)} fast-lane 'top gainer/loser' headlines "
          f"({sum(a.published_at is None for a in recaps)} without published_at)")
    compute_coverage(rows, days)
    return 0


if __name__ == "__main__":
    sys.exit(main())
