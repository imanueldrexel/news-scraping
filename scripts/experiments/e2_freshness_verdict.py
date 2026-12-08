"""ADR-037 pre-build gate E2 verdict from existing sitemap freshness reports and prod (read-only).

Computes per-source, per-day listing lag (p50, p90) from `reports/sitemap_freshness_<date>.json`,
joins undated sightings against `sitemaps.published_at` (counting unjoined links rather than
assigning lag 0), measures each source's headline-anchored Tier-A share over all registered
sources (`WebsiteName`) for `posted_at` 2026-11-01..2026-11-30 using `probe_tier_rules.py`'s
matchers, and prints `E2 PASS` or `E2 FAIL` (80% passing-volume bar at p90 <= 30.0 min on both days).

Usage: venv\\Scripts\\python.exe scripts/experiments/e2_freshness_verdict.py
"""
import argparse
import collections
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Dict, Iterable, Mapping, Optional, Sequence, Tuple

import psycopg2
from dotenv import load_dotenv

_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parents[1]
for _p in (str(_THIS_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import probe_sitemap_freshness as psf  # noqa: E402
import probe_tier_rules as tr  # noqa: E402
from newscrawler.domain.entities.extraction.website_name import WebsiteName  # noqa: E402

DEFAULT_REPORTS = (
    "reports/sitemap_freshness_2026-11-30.json",
    "reports/sitemap_freshness_2026-12-01.json",
)
DEFAULT_START = 20261101
DEFAULT_END = 20261130
MAX_P90_MIN = 30.0
MIN_PASSING_SHARE = 0.80

_CODE_RE = re.compile(r"\b[A-Z]{4}\b")
_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


@dataclass(frozen=True)
class SourceDayLag:
    n: int
    p50: Optional[float]
    p90: Optional[float]
    undated: int
    joined: int
    unjoined: int
    relisted_over_24h: int
    lags: Tuple[float, ...]


@dataclass(frozen=True)
class Verdict:
    status: str
    passing_share: float
    per_source: Dict[str, str]


def compute_source_lags(
    source_items: Sequence[Sequence],
    db_published_at: Optional[Mapping[str, object]] = None,
) -> SourceDayLag:
    """Compute listing lags (minutes) for one source's items on one day.

    Undated items look up `db_published_at[link]`; those with no usable `published_at`
    are counted in `unjoined` and never assigned a lag of 0.
    """
    lags = []
    undated = joined = unjoined = relisted = 0
    for link, seen_raw, p, pub_raw in source_items:
        if p <= 1:
            continue
        seen = psf._as_dt(seen_raw)
        if seen is None:
            raise ValueError(f"invalid first_seen for {link}: {seen_raw!r}")
        pub = psf._as_dt(pub_raw)
        if pub is None:
            undated += 1
            db_pub = psf._as_dt(db_published_at.get(link)) if db_published_at else None
            if db_pub is None:
                unjoined += 1
                continue
            joined += 1
            pub = db_pub
        lag = (seen - pub).total_seconds() / 60.0
        if lag > 24 * 60:
            relisted += 1
            continue
        lags.append(lag)
    return SourceDayLag(
        n=len(lags),
        p50=psf.pct(lags, 0.5),
        p90=psf.pct(lags, 0.9),
        undated=undated,
        joined=joined,
        unjoined=unjoined,
        relisted_over_24h=relisted,
        lags=tuple(lags),
    )


def verdict(
    p90_by_source: Mapping[str, Sequence[Optional[float]]],
    shares: Mapping[str, float],
    max_p90: float = MAX_P90_MIN,
    min_share: float = MIN_PASSING_SHARE,
) -> Verdict:
    """Evaluate E2 pass/fail from per-source two-day p90s and Tier-A volume shares."""
    per_source: Dict[str, str] = {}
    for src, day_p90s in p90_by_source.items():
        vals = tuple(day_p90s)
        if len(vals) < 2 or any(v is None or math.isnan(v) for v in vals):
            per_source[src] = "UNMEASURED"
        elif all(v <= max_p90 for v in vals):
            per_source[src] = "PASS"
        else:
            per_source[src] = "FAIL"
    passing_share = sum(shares.get(src, 0.0) for src, st in per_source.items() if st == "PASS")
    status = "PASS" if passing_share + 1e-12 >= min_share else "FAIL"
    return Verdict(status=status, passing_share=passing_share, per_source=per_source)


def _connect():
    load_dotenv(_REPO_ROOT / ".env")
    con = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST"),
        port=os.getenv("POSTGRES_DB_PORT"),
        user=os.getenv("POSTGRES_DB_USER"),
        password=os.getenv("POSTGRES_DB_PASS"),
        dbname=os.getenv("POSTGRES_DB_NAME"),
    )
    con.set_session(readonly=True)
    return con


def fetch_published_at(cur, links: Iterable[str]) -> Dict[str, object]:
    link_list = sorted(set(links))
    if not link_list:
        return {}
    cur.execute("SELECT link, published_at FROM sitemaps WHERE link = ANY(%s)", (link_list,))
    return dict(cur.fetchall())


def compute_tier_a_shares(
    cur,
    start: int = DEFAULT_START,
    end: int = DEFAULT_END,
) -> Tuple[Dict[str, int], Dict[str, float], int]:
    """Count headline-anchored Tier-A articles across all registered sources in [start, end]."""
    registered = [w.value for w in WebsiteName]
    cur.execute("SELECT ticker FROM listed_companies WHERE delisting_date IS NULL")
    valid = {r[0] for r in cur.fetchall()}

    cur.execute("SELECT ticker, alias FROM listed_company_aliases WHERE kind IN ('legal', 'short')")
    alias_to_tickers: Dict[str, set] = collections.defaultdict(set)
    for ticker, alias in cur.fetchall():
        normed = tr.m.norm(alias)
        if len(normed) >= 6 and " " in normed:
            alias_to_tickers[normed].add(ticker)

    alias_rx = None
    if alias_to_tickers:
        alts = "|".join(re.escape(a) for a in sorted(alias_to_tickers, key=len, reverse=True))
        alias_rx = re.compile(r"(?<= )(?:" + alts + r")(?= )")

    cur.execute(
        """
        SELECT s.sources, s.headline, a.extracted_text
        FROM sitemaps s
        JOIN articles a USING (sitemap_id)
        WHERE s.posted_at >= %s AND s.posted_at <= %s AND s.sources = ANY(%s)
        """,
        (start, end, registered),
    )

    counts: Dict[str, int] = {src: 0 for src in registered}
    for src, head, body in cur.fetchall():
        head, body = head or "", body or ""
        anchored = False
        if alias_rx is not None and alias_rx.search(" " + tr.m.norm(head) + " "):
            anchored = True
        else:
            codes = [tok for tok in _CODE_RE.findall(head) if tok in valid]
            if codes and (bool(tr.m.CTX.search(head)) or bool(tr.m.CTX.search(body))):
                anchored = True
        if anchored:
            counts[src] += 1

    total = sum(counts.values())
    shares = {src: (cnt / total if total else 0.0) for src, cnt in counts.items()}
    return counts, shares, total


def _day_label(path_str: str) -> str:
    m = _DATE_RE.search(Path(path_str).name)
    return m.group(1) if m else Path(path_str).stem


def _fmt_min(val: Optional[float]) -> str:
    return "-" if val is None else f"{val:.1f}"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reports", nargs=2, default=list(DEFAULT_REPORTS))
    ap.add_argument("--start", type=int, default=DEFAULT_START)
    ap.add_argument("--end", type=int, default=DEFAULT_END)
    args = ap.parse_args(argv)

    reports = []
    for rel in args.reports:
        p = Path(rel)
        if not p.is_absolute():
            p = _REPO_ROOT / p
        with open(p, encoding="utf-8") as f:
            reports.append((_day_label(rel), json.load(f)))

    sources = sorted({src for _, doc in reports for src in doc.get("items", {})})
    if not sources:
        print("ERROR: no sources found in reports", file=sys.stderr)
        return 1
    for day, doc in reports:
        missing = [src for src in sources if src not in doc.get("items", {})]
        if missing:
            print(f"ERROR: report {day} missing sources: {missing}", file=sys.stderr)
            return 1

    undated_links = [
        item[0]
        for _, doc in reports
        for src in sources
        for item in doc["items"][src]
        if item[2] > 1 and psf._as_dt(item[3]) is None
    ]

    con = _connect()
    try:
        cur = con.cursor()
        db_published_at = fetch_published_at(cur, undated_links)
        counts, shares, total_tier_a = compute_tier_a_shares(cur, start=args.start, end=args.end)
    finally:
        con.close()

    if total_tier_a == 0:
        print(f"ERROR: 0 headline-anchored Tier-A articles in {args.start}..{args.end}", file=sys.stderr)
        return 1

    day_lags: Dict[Tuple[str, str], SourceDayLag] = {}
    p90_by_source: Dict[str, list] = {src: [] for src in sources}
    for day, doc in reports:
        for src in sources:
            res = compute_source_lags(doc["items"][src], db_published_at=db_published_at)
            day_lags[(day, src)] = res
            p90_by_source[src].append(res.p90)

    e2 = verdict(p90_by_source, shares)

    print("Per-source, per-day sitemap listing lag (minutes):")
    print(
        f"{'DAY':10s}  {'SOURCE':14s}  {'N':>5s}  {'P50':>6s}  {'P90':>7s}  "
        f"{'UNDATED':>7s}  {'JOINED':>6s}  {'UNJOINED':>8s}  {'RELIST>24H':>10s}"
    )
    for src in sorted(sources, key=lambda s: (-shares.get(s, 0.0), s)):
        for day, _ in reports:
            r = day_lags[(day, src)]
            print(
                f"{day:10s}  {src:14s}  {r.n:5d}  {_fmt_min(r.p50):>6s}  {_fmt_min(r.p90):>7s}  "
                f"{r.undated:7d}  {r.joined:6d}  {r.unjoined:8d}  {r.relisted_over_24h:10d}"
            )

    print(f"\nE2 source verdict & Tier-A share (all {len(counts)} registered sources, "
          f"posted_at {args.start}..{args.end}, total={total_tier_a}):")
    print(f"{'SOURCE':14s}  {'STATUS':10s}  {'TIER_A':>6s}  {'SHARE':>7s}")
    for src in sorted(sources, key=lambda s: (-shares.get(s, 0.0), s)):
        print(f"{src:14s}  {e2.per_source[src]:10s}  {counts.get(src, 0):6d}  {shares.get(src, 0.0):7.2%}")

    passing_tier_a = sum(counts.get(src, 0) for src, st in e2.per_source.items() if st == "PASS")
    print(
        f"\nPassing Tier-A share: {passing_tier_a}/{total_tier_a} = {e2.passing_share:.2%} "
        f"(bar >= {MIN_PASSING_SHARE:.0%})"
    )
    print(f"E2 {e2.status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
