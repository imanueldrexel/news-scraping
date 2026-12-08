"""E2 follow-up (SYS-276 AC5 input): measure listing lag for sitemap-undated sources from
the article page's own publication time.

INVESTORID and EMITENNEWS list links with no date, and `sitemaps.published_at` is NULL
for all of them, so e2_freshness_verdict.py reports them UNMEASURED. Their article pages
do carry the time:
  - INVESTORID: JSON-LD "datePublished" (ISO, +07:00);
  - EMITENNEWS: <span class="time-posted">dd/mm/yyyy, HH:MM WIB</span> (minute precision).
This fetches each undated link in the two freshness reports once (no polling), builds a
link -> published_at map, and feeds it to e2_freshness_verdict.compute_source_lags,
which is the same lag path AC2 pins (unfound pages are counted as unjoined, never lag 0).

It also prints WARTAEKONOMI's freshness gap now: the newest `readNNNNNN` id on the
homepage vs in its news sitemaps, to tell whether a faster index exists.

Usage: venv\\Scripts\\python.exe scripts/experiments/probe_e2_page_published.py [--pause 0.3]
$0, read-only (no DB writes; no DB reads at all).
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

_THIS = Path(__file__).resolve().parent
sys.path.insert(0, str(_THIS))
import e2_freshness_verdict as e2  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
WIB = timezone(timedelta(hours=7))
_ISO = re.compile(r'"datePublished"\s*:\s*"([^"]+)"')
_EMN = re.compile(r'class="time-posted">\s*(\d{2})/(\d{2})/(\d{4}),\s*(\d{2}):(\d{2})\s*WIB')
_READ = re.compile(r"wartaekonomi\.co\.id/read(\d+)/")


def page_published(src, html):
    if src == "INVESTORID":
        m = _ISO.search(html)
        return datetime.fromisoformat(m.group(1)) if m else None
    if src == "EMITENNEWS":
        m = _EMN.search(html)
        if not m:
            return None
        dd, mm, yy, hh, mi = (int(x) for x in m.groups())
        return datetime(yy, mm, dd, hh, mi, tzinfo=WIB)
    return None


def fetch(url, pause):
    time.sleep(pause)
    try:
        r = requests.get(url, headers=UA, timeout=25)
        return r.text if r.status_code == 200 else None
    except requests.RequestException:
        return None


def wartaekonomi_gap(pause):
    home = fetch("https://wartaekonomi.co.id/", pause) or ""
    home_ids = [int(x) for x in _READ.findall(home)]
    idx = fetch("https://wartaekonomi.co.id/sitemap.xml", pause) or ""
    branch_urls = re.findall(r"<loc>\s*(https://wartaekonomi\.co\.id/news/news-[^<\s]+)\s*</loc>", idx)
    sm_ids = []
    for u in branch_urls:
        sm_ids += [int(x) for x in _READ.findall(fetch(u, pause) or "")]
    return (max(home_ids) if home_ids else None, len(home_ids),
            max(sm_ids) if sm_ids else None, len(sm_ids), len(branch_urls))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pause", type=float, default=0.3)
    a = ap.parse_args()
    reports = [(e2._day_label(r), json.load(open(e2._REPO_ROOT / r, encoding="utf-8")))
               for r in e2.DEFAULT_REPORTS]
    for src in ("INVESTORID", "EMITENNEWS"):
        links = sorted({it[0] for _, doc in reports for it in doc["items"][src]
                        if it[2] > 1 and e2.psf._as_dt(it[3]) is None})
        pub = {}
        for link in links:
            html = fetch(link, a.pause)
            t = page_published(src, html) if html else None
            if t is not None:
                pub[link] = t
        print(f"{src}: {len(links)} undated links, page time found for {len(pub)}")
        for day, doc in reports:
            r = e2.compute_source_lags(doc["items"][src], db_published_at=pub)
            neg = sum(1 for x in r.lags if x < 0)
            print(f"  {day}  n={r.n:4d}  p50={e2._fmt_min(r.p50):>6s}  p90={e2._fmt_min(r.p90):>6s}  "
                  f"unjoined={r.unjoined}  relist>24h={r.relisted_over_24h}  negative_lags={neg}")
    h, hn, s, sn, nb = wartaekonomi_gap(a.pause)
    print(f"WARTAEKONOMI now: homepage newest read id {h} ({hn} ids); news sitemaps newest {s} "
          f"({sn} ids over {nb} branches); gap {None if h is None or s is None else h - s} ids")


if __name__ == "__main__":
    main()
