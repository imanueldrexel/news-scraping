"""ticker-news feasibility (latency floor): how long after publication does a portal list an article in its
sitemap, and how long does one listing pass take?

Read-only on the DB and FAISS: it only calls each crawler's `get_news_in_bulk()` (HTTP, through the normal
page loader and its per-host gates) every --interval seconds for --duration seconds, and records the first
time each link is seen. Run it in market hours (09:00-16:00 WIB on a weekday); at night the lag is dominated
by how little is published.

Reported per source, for links first seen after the first pass (new during the probe):
  - listing lag = first_seen - published_at (minutes): p50 / p90, and the share with no published time
  - pass duration (s) and listed links per pass
Usage: venv\\Scripts\\python.exe scripts/experiments/probe_sitemap_freshness.py --websites CNBC,KONTAN,IDXCHANNEL
       --interval 300 --duration 10800 --out reports/sitemap_freshness_<date>.json
"""
import argparse
import json
import statistics
import time
from datetime import datetime, timezone

from dotenv import load_dotenv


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
            try:
                listing = c.get_news_in_bulk()
                entries = list(listing)                 # SitemapListing is a list of entry dicts
                err = None
            except Exception as e:                      # a failed pass is data, not a crash
                entries, err = [], f"{type(e).__name__}: {e}"[:200]
            now = datetime.now(timezone.utc)
            passes[w].append({"pass": n_pass, "seconds": round(time.time() - t0, 1), "links": len(entries),
                              "error": err})
            for e in entries:
                link = e.get("link")
                if not link or link in first_seen[w]:
                    continue
                first_seen[w][link] = (now, n_pass)
                published[w][link] = e.get("published_at") or e.get("posted_at")
            print(f"pass {n_pass} {w}: {len(entries)} links in {passes[w][-1]['seconds']} s"
                  + (f" ERROR {err}" if err else ""), flush=True)
        if time.time() + a.interval > t_end:
            break
        time.sleep(a.interval)

    report = {"started_passes": n_pass, "interval_s": a.interval, "sources": {}}
    for w in crawlers:
        lags, undated = [], 0
        for link, (seen, p) in first_seen[w].items():
            if p == 1:
                continue
            pub = published[w][link]
            if isinstance(pub, str):
                try:
                    pub = datetime.fromisoformat(pub.replace("Z", "+00:00"))
                except ValueError:
                    pub = None
            if not isinstance(pub, datetime) or pub.tzinfo is None:
                undated += 1
                continue
            lags.append((seen - pub).total_seconds() / 60)
        secs = [p["seconds"] for p in passes[w]]
        report["sources"][w] = {
            "new_links": len(lags) + undated, "undated": undated,
            "lag_min_p50": pct(lags, 0.5), "lag_min_p90": pct(lags, 0.9),
            "pass_s_median": round(statistics.median(secs), 1) if secs else None,
            "failed_passes": sum(1 for p in passes[w] if p["error"]),
        }
    print(json.dumps(report, indent=2))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"report": report, "passes": passes}, f, indent=2)


if __name__ == "__main__":
    main()
