"""ticker-news feasibility (latency floor): how long after publication does a portal list an article in its
sitemap, and how long does one listing pass take?

Read-only on the DB and FAISS: it only calls each crawler's `get_news_in_bulk()` (HTTP, through the normal
page loader and its per-host gates) every --interval seconds for --duration seconds, and records the first
time each link is seen. Run it across the fast-lane window (06:30-20:00 WIB on a trading day, ADR-037); at night the lag is dominated
by how little is published.

Reported per source, for links first seen after the first pass (new during the probe):
  - listing lag = first_seen - published_at (minutes): p50 / p90, and the share with no published time
  - pass duration (s) and listed links per pass
Usage: venv\\Scripts\\python.exe scripts/experiments/probe_sitemap_freshness.py --websites CNBC,KONTAN,IDXCHANNEL
       --interval 300 --duration 10800 --out reports/sitemap_freshness_<date>.json
"""
import argparse
import collections
import json
import statistics
import time
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv

WIB_OFFSET = timedelta(hours=7)


def pct(values, q):
    if not values:
        return None
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * len(values)))], 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--websites", default="CNBC,KONTAN,IDXCHANNEL,EMITENNEWS,INVESTORID,BERITASATU,"
                                          "WARTAEKONOMI,KOMPAS")
    ap.add_argument("--interval", type=int, default=300)
    ap.add_argument("--duration", type=int, default=10800)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    load_dotenv()
    from newscrawler.core.crawler_dict_list import CRAWLER_DICT
    from newscrawler.domain.entities.extraction.website_name import WebsiteName

    crawlers = {w: CRAWLER_DICT[WebsiteName[w].value] for w in a.websites.split(",")}
    first_seen = {w: {} for w in crawlers}
    published = {w: {} for w in crawlers}
    passes = {w: [] for w in crawlers}
    t_end = time.time() + a.duration
    n_pass = 0
    while True:
        n_pass += 1
        for w, c in crawlers.items():
            t0 = time.time()
            branch_failures = []
            try:
                listing = c.get_news_in_bulk()
                entries = list(listing)                 # SitemapListing is a list of entry dicts
                branch_failures = [f"{b}: {r}"[:160] for b, r in getattr(listing, "branch_failures", [])]
                err = None
            except Exception as e:                      # a failed pass is data, not a crash
                entries, err = [], f"{type(e).__name__}: {e}"[:200]
            now = datetime.now(timezone.utc)
            passes[w].append({"pass": n_pass, "at": now.isoformat(), "seconds": round(time.time() - t0, 1),
                              "links": len(entries), "error": err, "branch_failures": branch_failures})
            for e in entries:
                link = e.get("link")
                if not link or link in first_seen[w]:
                    continue
                first_seen[w][link] = (now, n_pass)
                published[w][link] = e.get("published_at") or e.get("posted_at")
            print(f"pass {n_pass} {w}: {len(entries)} links in {passes[w][-1]['seconds']} s"
                  + (f" ERROR {err}" if err else "") + (f" ({len(branch_failures)} branch failures)"
                                                         if branch_failures else ""), flush=True)
        report = build_report(crawlers, first_seen, published, passes, n_pass, a.interval)
        if a.out:                                       # written every pass: a sleep or kill keeps the data
            with open(a.out, "w", encoding="utf-8") as f:
                json.dump({"report": report, "passes": passes, "items": items(first_seen, published)}, f,
                          indent=1, default=str)
        if time.time() + a.interval > t_end:
            break
        time.sleep(a.interval)
    print(json.dumps(report, indent=2))


def _as_dt(pub):
    if isinstance(pub, str):
        try:
            pub = datetime.fromisoformat(pub.replace("Z", "+00:00"))
        except ValueError:
            return None
    return pub if isinstance(pub, datetime) and pub.tzinfo is not None else None


def _window(seen):
    """WIB part of day of the first sighting (ADR-037 fast-lane windows)."""
    h = (seen + WIB_OFFSET).hour + (seen + WIB_OFFSET).minute / 60
    return "pre_market" if h < 9 else ("market" if h < 16 else "post_close")


def items(first_seen, published):
    return {w: [[link, seen.isoformat(), p, str(published[w][link])] for link, (seen, p) in d.items() if p > 1]
            for w, d in first_seen.items()}


def build_report(crawlers, first_seen, published, passes, n_pass, interval):
    report = {"passes": n_pass, "interval_s": interval, "sources": {}}
    for w in crawlers:
        lags, undated, stale = collections.defaultdict(list), 0, 0
        for link, (seen, p) in first_seen[w].items():
            if p == 1:
                continue
            pub = _as_dt(published[w][link])
            if pub is None:
                undated += 1
                continue
            lag = (seen - pub).total_seconds() / 60
            if lag > 24 * 60:                           # an old article re-listed, not a new one
                stale += 1
                continue
            lags["all"].append(lag)
            lags[_window(seen)].append(lag)
        secs = [x["seconds"] for x in passes[w]]
        report["sources"][w] = {
            "new_links": sum(len(v) for k, v in lags.items() if k == "all") + undated + stale,
            "undated": undated, "relisted_over_24h": stale,
            **{f"lag_min_{k}_p50": pct(v, 0.5) for k, v in lags.items()},
            **{f"lag_min_{k}_p90": pct(v, 0.9) for k, v in lags.items()},
            **{f"n_{k}": len(v) for k, v in lags.items()},
            "pass_s_median": round(statistics.median(secs), 1) if secs else None,
            "failed_passes": sum(1 for x in passes[w] if x["error"]),
            "passes_with_branch_failures": sum(1 for x in passes[w] if x["branch_failures"]),
        }
    return report


if __name__ == "__main__":
    main()
