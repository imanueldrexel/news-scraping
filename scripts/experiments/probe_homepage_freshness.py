"""SRC-79 (E2b, ADR-037): is WARTAEKONOMI's homepage a fast enough index for the fast lane?

Its news sitemap lags 7-20 h (SYS-276), but its homepage listed the newest article 0.1 min after
publication (EXPERIMENTS 2026-12-04 "E2 follow-up"). This polls the homepage across the fast-lane
window and measures, per trading day:
  - lag = first homepage sighting - the article page's JSON-LD `datePublished` (minutes), for links
    first seen after the first pass; a page with no `datePublished` is unjoined, never lag 0;
  - coverage = share of WARTAEKONOMI `articles` rows whose `sitemaps.published_at` is 06:30-19:30 WIB
    that the homepage listed at any pass that day (joined on the `readNNNNNN` id).
E2b PASS needs both days' p90 <= 30.0 min and both days' coverage >= 0.95.

Usage:
  venv\\Scripts\\python.exe scripts/experiments/probe_homepage_freshness.py --poll
      polls every 300 s until 20:00 WIB, writing reports/homepage_freshness_wartaekonomi_<WIB date>.json
      after every pass (the Task Scheduler entry starts it at 06:30 WIB)
  venv\\Scripts\\python.exe scripts/experiments/probe_homepage_freshness.py --verdict
      reads the two reports and prod (read-only) and prints E2b PASS / E2b FAIL
$0: HTTP only, no LLM, no DB writes.
"""
import argparse
from dataclasses import dataclass
from datetime import datetime, time as dtime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

import requests

_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parents[1]
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import probe_sitemap_freshness as psf  # noqa: E402

HOME = "https://wartaekonomi.co.id/"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
WIB = timezone(timedelta(hours=7))
POLL_END = dtime(20, 0)
COVERAGE_FROM, COVERAGE_TO = dtime(6, 30), dtime(19, 30)
MAX_P90_MIN = 30.0
MIN_COVERAGE = 0.95
REPORT_GLOB = "homepage_freshness_wartaekonomi_*.json"

_HREF = re.compile(r"""href=["']([^"']+)["']""")
_ARTICLE = re.compile(r"^(?:https?://(?:www\.)?wartaekonomi\.co\.id)?/read(\d+)/([^/?#\s]+)/?(?:[?#].*)?$")
_READ_ID = re.compile(r"/read(\d+)/")
_DATE_PUBLISHED = re.compile(r'"datePublished"\s*:\s*"([^"]+)"')


def parse_homepage(html: str) -> List[str]:
    """Article links on the homepage, once each, in the crawler's `_get_link` form (`...?page=all`)."""
    out, seen = [], set()
    for href in _HREF.findall(html):
        m = _ARTICLE.match(href.strip())
        if not m:
            continue
        link = f"https://wartaekonomi.co.id/read{m.group(1)}/{m.group(2)}?page=all"
        if link not in seen:
            seen.add(link)
            out.append(link)
    return out


def page_published(html: str) -> Optional[datetime]:
    m = _DATE_PUBLISHED.search(html)
    if not m:
        return None
    try:
        t = datetime.fromisoformat(m.group(1))
    except ValueError:
        return None
    return t if t.tzinfo is not None else None


@dataclass(frozen=True)
class DayResult:
    status: str                 # PASS / FAIL / UNMEASURED
    n: int
    p50: Optional[float]
    p90: Optional[float]
    unjoined: int
    relisted_over_24h: int
    negative: int
    coverage: Optional[float]


@dataclass(frozen=True)
class Verdict:
    status: str                 # PASS / FAIL
    per_day: Dict[str, DayResult]


def day_result(items: Sequence[Sequence], coverage: Optional[float]) -> DayResult:
    """Lags of the links first seen after pass 1; no `datePublished` is unjoined, never lag 0."""
    lags, unjoined, relisted = [], 0, 0
    for link, seen_raw, p, pub_raw in items:
        if p <= 1:
            continue
        seen = psf._as_dt(seen_raw)
        if seen is None:
            raise ValueError(f"invalid first_seen for {link}: {seen_raw!r}")
        pub = psf._as_dt(pub_raw)
        if pub is None:
            unjoined += 1
            continue
        lag = (seen - pub).total_seconds() / 60.0
        if lag > 24 * 60:       # an old article re-surfaced on the homepage, not a new one (as in E2)
            relisted += 1
            continue
        lags.append(lag)
    p90 = psf.pct(lags, 0.9)
    if not lags or coverage is None:
        status = "UNMEASURED"
    elif p90 <= MAX_P90_MIN and coverage >= MIN_COVERAGE:
        status = "PASS"
    else:
        status = "FAIL"
    return DayResult(status=status, n=len(lags), p50=psf.pct(lags, 0.5), p90=p90, unjoined=unjoined,
                     relisted_over_24h=relisted, negative=sum(1 for x in lags if x < 0), coverage=coverage)


def verdict(days: Mapping[str, Tuple[Sequence[Sequence], Optional[float]]]) -> Verdict:
    """E2b: PASS only if there are two days and both have p90 <= 30.0 min and coverage >= 0.95."""
    per_day = {day: day_result(items, cov) for day, (items, cov) in days.items()}
    ok = len(per_day) == 2 and all(d.status == "PASS" for d in per_day.values())
    return Verdict(status="PASS" if ok else "FAIL", per_day=per_day)


def _get(url: str) -> Tuple[Optional[str], Optional[str]]:
    try:
        r = requests.get(url, headers=UA, timeout=25)
    except requests.RequestException as e:
        return None, f"{type(e).__name__}: {e}"[:200]
    return (r.text, None) if r.status_code == 200 else (None, f"HTTP {r.status_code}")


def poll(out: Path, interval: int, until: datetime) -> int:
    first_seen: Dict[str, Tuple[datetime, int]] = {}
    published: Dict[str, Optional[str]] = {}
    passes = []
    start = time.time()
    n = 0
    while True:
        n += 1
        t0 = time.time()
        html, err = _get(HOME)
        links = parse_homepage(html) if html else []
        if html is not None and not links:
            err = "no article links parsed"
        now = datetime.now(timezone.utc)
        new = [link for link in links if link not in first_seen]
        page_errors = 0
        for link in new:
            first_seen[link] = (now, n)
            published[link] = None
            if n > 1:           # pass 1 is the baseline: those were listed before the poll began
                page, perr = _get(link)
                t = page_published(page) if page else None
                published[link] = t.isoformat() if t else None
                page_errors += perr is not None
        passes.append({"pass": n, "at": now.isoformat(), "seconds": round(time.time() - t0, 1),
                       "links": len(links), "new": len(new), "page_errors": page_errors, "error": err})
        doc = {"source": "WARTAEKONOMI", "index": HOME, "interval_s": interval, "passes": passes,
               "items": [[link, seen.isoformat(), p, published[link]] for link, (seen, p) in first_seen.items()]}
        with open(out, "w", encoding="utf-8") as f:     # every pass: a sleep or kill keeps the data
            json.dump(doc, f, indent=1)
        print(f"pass {n} {now.astimezone(WIB):%H:%M}: {len(links)} links, {len(new)} new"
              + (f" ERROR {err}" if err else ""), flush=True)
        next_at = start + n * interval
        if datetime.fromtimestamp(next_at, timezone.utc) > until:
            return 0
        time.sleep(max(0.0, next_at - time.time()))


def _connect():
    import psycopg2
    from dotenv import load_dotenv
    load_dotenv(_REPO_ROOT / ".env")
    con = psycopg2.connect(host=os.getenv("POSTGRES_DB_HOST"), port=os.getenv("POSTGRES_DB_PORT"),
                           user=os.getenv("POSTGRES_DB_USER"), password=os.getenv("POSTGRES_DB_PASS"),
                           dbname=os.getenv("POSTGRES_DB_NAME"))
    con.set_session(readonly=True)
    return con


def kept_ids(cur, day: str) -> set:
    """`readNNNNNN` ids of WARTAEKONOMI articles rows published 06:30-19:30 WIB on `day`."""
    d = datetime.strptime(day, "%Y-%m-%d").date()
    lo = datetime.combine(d, COVERAGE_FROM, WIB)
    hi = datetime.combine(d, COVERAGE_TO, WIB)
    cur.execute("SELECT s.link FROM sitemaps s JOIN articles a USING (sitemap_id) "
                "WHERE s.sources = 'WARTAEKONOMI' AND s.published_at >= %s AND s.published_at <= %s",
                (lo, hi))
    ids = set()
    for (link,) in cur.fetchall():
        m = _READ_ID.search(link)
        if m:
            ids.add(m.group(1))
    return ids


def _fmt(v: Optional[float]) -> str:
    return "-" if v is None else f"{v:.1f}"


def run_verdict(paths: List[Path]) -> int:
    if len(paths) != 2:
        print(f"ERROR: E2b needs exactly 2 day reports, found {len(paths)}: {[p.name for p in paths]}",
              file=sys.stderr)
        return 1
    docs = []
    for p in paths:
        m = re.search(r"(\d{4}-\d{2}-\d{2})", p.name)
        if not m:
            print(f"ERROR: no date in report name {p.name}", file=sys.stderr)
            return 1
        with open(p, encoding="utf-8") as f:
            docs.append((m.group(1), json.load(f)))
    con = _connect()
    try:
        cur = con.cursor()
        kept = {day: kept_ids(cur, day) for day, _ in docs}
    finally:
        con.close()
    days, cov_text = {}, {}
    for day, doc in docs:
        listed = {_READ_ID.search(it[0]).group(1) for it in doc["items"]}
        hit = len(kept[day] & listed)
        cov = hit / len(kept[day]) if kept[day] else None
        days[day] = (doc["items"], cov)
        cov_text[day] = f"{hit}/{len(kept[day])}" + ("" if cov is None else f" = {cov:.3f}")
    v = verdict(days)
    print("WARTAEKONOMI homepage listing lag (min) and coverage, per day:")
    print(f"{'DAY':10s}  {'PASSES':>6s}  {'N':>4s}  {'P50':>6s}  {'P90':>6s}  {'UNJOINED':>8s}  "
          f"{'RELIST>24H':>10s}  {'NEG':>4s}  {'COVERAGE':>16s}  STATUS")
    for day, doc in docs:
        d = v.per_day[day]
        print(f"{day:10s}  {len(doc['passes']):6d}  {d.n:4d}  {_fmt(d.p50):>6s}  {_fmt(d.p90):>6s}  "
              f"{d.unjoined:8d}  {d.relisted_over_24h:10d}  {d.negative:4d}  {cov_text[day]:>16s}  {d.status}")
    print(f"\nBar: p90 <= {MAX_P90_MIN} min and coverage >= {MIN_COVERAGE} on both days.")
    print(f"E2b {v.status}")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--poll", action="store_true")
    mode.add_argument("--verdict", action="store_true")
    ap.add_argument("--interval", type=int, default=300)
    ap.add_argument("--reports", nargs="*", help="--verdict: the two day reports (default: every "
                                                 f"reports/{REPORT_GLOB})")
    a = ap.parse_args(argv)
    if a.verdict:
        paths = [Path(p) for p in a.reports] if a.reports else sorted((_REPO_ROOT / "reports").glob(REPORT_GLOB))
        return run_verdict(paths)
    now = datetime.now(WIB)
    until = datetime.combine(now.date(), POLL_END, WIB)
    if now >= until:
        print(f"ERROR: started at {now:%H:%M} WIB, after the {POLL_END:%H:%M} end of the window", file=sys.stderr)
        return 1
    out = _REPO_ROOT / "reports" / f"homepage_freshness_wartaekonomi_{now:%Y-%m-%d}.json"
    return poll(out, a.interval, until)


if __name__ == "__main__":
    sys.exit(main())
