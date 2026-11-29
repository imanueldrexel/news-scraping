"""ticker-news feasibility: for each trading day's top movers, was there an article about the company
before the post would go out?

Read-only. Prices from PRICE_LAKE_DIR (daily bars), articles from the live DB.
A mover = a ticker whose close-to-close return is in the day's top N up or top N down, among tickers whose
traded value (close x volume) that day is >= --min-value rupiah.
Window for day t: published_at in (t-1 16:00 WIB, t 17:30 WIB]. DETIK's published_at is shifted by +7 h
(measured 2026-11-29: 49.7 % of DETIK rows are "fetched before published"), so 7 h are subtracted for DETIK.

Evidence tiers per (mover, article):
  H  headline names the company: its code in capitals (with saham/emiten/Tbk in the body) or a legal/short alias
  (L/B focused = an L/B article that names at most 3 tickers; "list only" = only market-list articles)
  L  the LLM extraction linked the ticker (entity_mentions -> entities.ticker)
  B  the body has a code anchor "(BBCA)" / "kode saham BBCA" / "emiten BBCA" / "saham BBCA" / "$BBCA"
Usage: venv\\Scripts\\python.exe scripts/experiments/probe_mover_coverage.py --start 2026-11-03 --end 2026-11-27
"""
import argparse
import collections
import os
import re
from datetime import date, datetime, timedelta, timezone

import psycopg2
import pyarrow.parquet as pq
from dotenv import load_dotenv

WIB = timezone(timedelta(hours=7))
CTX = re.compile(r"\b(saham|emiten|tbk|perseroan)\b", re.I)
CODE = r"([A-Z]{4})"
BODY_PATTERNS = [
    re.compile(r"\(\s*" + CODE + r"\s*\)"),
    re.compile(r"\bkode\s+(?:saham|emiten)\s*:?\s*" + CODE + r"\b", re.I),
    re.compile(r"\$" + CODE + r"\b"),
    re.compile(r"\b(?:emiten|saham)\s+" + CODE + r"\b"),
]
STRIP = re.compile(r"\b(pt|tbk|persero)\b|[().,]")


def norm(s):
    return " ".join(STRIP.sub(" ", s.lower()).split())


def load_bars(lake, tickers, start, end):
    out = {}
    for t in tickers:
        rows = {}
        for y in range(start.year, end.year + 1):
            p = os.path.join(lake, f"{t}.JK", f"{y}.parquet")
            if os.path.exists(p):
                for r in pq.read_table(p, columns=["date", "c", "adj_c", "v"]).to_pylist():
                    if start <= r["date"] <= end and r["adj_c"]:
                        rows[r["date"]] = r
        out[t] = rows
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-11-03")
    ap.add_argument("--end", default="2026-11-27")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--min-value", type=float, default=1e9)
    ap.add_argument("--examples", type=int, default=12)
    ap.add_argument("--window-end-hours", type=float, default=17.5,
                    help="window end, hours after midnight WIB of the move day (17.5 = 17:30; 36 = next day 12:00)")
    a = ap.parse_args()
    load_dotenv()
    lake = os.environ["PRICE_LAKE_DIR"]
    start, end = date.fromisoformat(a.start), date.fromisoformat(a.end)
    con = psycopg2.connect(host=os.getenv("POSTGRES_DB_HOST"), port=os.getenv("POSTGRES_DB_PORT"),
                           user=os.getenv("POSTGRES_DB_USER"), password=os.getenv("POSTGRES_DB_PASS"),
                           dbname=os.getenv("POSTGRES_DB_NAME"))
    cur = con.cursor()
    cur.execute("select ticker from listed_companies where delisting_date is null")
    tickers = sorted(r[0] for r in cur.fetchall())
    cur.execute("select ticker, alias, kind from listed_company_aliases where kind in ('legal','short')")
    aliases = collections.defaultdict(set)
    for t, al, _ in cur.fetchall():
        n = norm(al)
        if len(n) >= 6 and " " in n:          # multi-word names only: "bumi resources", not "bri"
            aliases[t].add(n)

    bars = load_bars(lake, tickers, start - timedelta(days=10), end)
    idx = {r["date"] for r in pq.read_table(os.path.join(lake, "_idx_JKSE", f"{end.year}.parquet"),
                                             columns=["date", "c"]).to_pylist()}
    days = sorted(d for d in idx if start <= d <= end)
    all_days = sorted(d for d in idx if start - timedelta(days=10) <= d <= end)

    movers = []                                    # (day, ticker, ret, value)
    for d in days:
        prev = all_days[all_days.index(d) - 1]
        rets = []
        for t in tickers:
            b, p = bars[t].get(d), bars[t].get(prev)
            if not b or not p or not b["v"] or not p["adj_c"]:
                continue
            value = b["c"] * b["v"]
            if value < a.min_value:
                continue
            rets.append((b["adj_c"] / p["adj_c"] - 1, t, value))
        rets.sort()
        for r, t, v in rets[-a.top:] + rets[:a.top]:
            movers.append((d, prev, t, r, v))

    lo = datetime.combine(start - timedelta(days=7), datetime.min.time(), WIB)
    hi = datetime.combine(end + timedelta(days=1), datetime.min.time(), WIB)
    cur.execute("""select s.sitemap_id, s.sources, s.published_at, s.headline, a.extracted_text from sitemaps s
                   join articles a using(sitemap_id) where s.published_at >= %s and s.published_at < %s""",
                (lo - timedelta(days=1), hi + timedelta(days=1)))
    arts = []
    for sid, src, pub, head, body in cur.fetchall():
        if pub is None:
            continue
        if src == "DETIK":
            pub = pub - timedelta(hours=7)
        arts.append((sid, pub.astimezone(WIB), head or "", body or ""))
    cur.execute("""select distinct em.sitemap_id, e.ticker from entity_mentions em join entities e
                   on e.entity_id = em.entity_id where e.ticker is not null and em.posted_at >= %s""",
                (start - timedelta(days=8),))
    llm = collections.defaultdict(set)
    for sid, t in cur.fetchall():
        llm[sid].add(t)

    valid = set(tickers)
    evidence = {}                                  # sid -> {ticker: set(tiers)}
    for sid, pub, head, body in arts:
        ev = collections.defaultdict(set)
        nh = " " + norm(head) + " "
        ctx = bool(CTX.search(body)) or bool(CTX.search(head))
        for tok in set(re.findall(r"\b[A-Z]{4}\b", head)):
            if tok in valid and ctx:
                ev[tok].add("H")
        for t, names in aliases.items():
            if any(" " + n + " " in nh for n in names):
                ev[t].add("H")
        for t in llm.get(sid, ()):
            ev[t].add("L")
        for p in BODY_PATTERNS:
            for m in p.finditer(head + "\n" + body):
                if m.group(1) in valid:
                    ev[m.group(1)].add("B")
        if ev:
            evidence[sid] = (pub, head, ev)

    res = collections.Counter()
    nonews = []
    by_dir = collections.Counter()
    for d, prev, t, r, v in movers:
        w0 = datetime.combine(prev, datetime.min.time(), WIB) + timedelta(hours=16)
        w1 = datetime.combine(d, datetime.min.time(), WIB) + timedelta(hours=a.window_end_hours)
        tiers = set()
        heads = []
        for sid, (pub, head, ev) in evidence.items():
            if w0 < pub <= w1 and t in ev:
                tiers |= ev[t]
                if "H" in ev[t]:
                    heads.append(head)
        focused = any(w0 < pub <= w1 and t in ev and len(ev) <= 3 for pub, head, ev in evidence.values())
        key = "H" if "H" in tiers else ("L/B focused" if tiers and focused else ("L/B list only" if tiers else "none"))
        res[key] += 1
        by_dir[("up" if r > 0 else "down", key)] += 1
        if key == "none":
            nonews.append((d, t, r, v))
    n = len(movers)
    print(f"trading days {len(days)}; movers {n} (top {a.top} up + top {a.top} down, value >= {a.min_value:,.0f})")
    for k in ("H", "L/B focused", "L/B list only", "none"):
        print(f"  {k:9s} {res[k]:4d}  {res[k] / n:.1%}")
    print("  by direction:", dict(by_dir))
    big = [(d, t, r, v) for d, prev, t, r, v in movers if abs(r) >= 0.10]
    print(f"movers with |ret| >= 10%: {len(big)}; of them without any article: "
          f"{sum(1 for x in nonews if abs(x[2]) >= 0.10)}")
    print("examples without any article:")
    for d, t, r, v in nonews[:: max(1, len(nonews) // a.examples)][:a.examples]:
        print(f"  {d} {t} {r:+.1%} value Rp {v / 1e9:.1f} bn")


if __name__ == "__main__":
    main()
