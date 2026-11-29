"""ticker-news (ADR-037 "fastest pollable index"): does each fast-lane source publish an RSS/Atom feed, and is it
fresher than its news sitemap? Read-only: fetches each homepage, follows its <link rel="alternate"> feeds (plus
any --extra URLs), and reports item count, newest item age and pubDate coverage. Through the crawler's page loader,
so host gates and UA rules apply.
Usage: PYTHONPATH=. venv\\Scripts\\python.exe scripts/experiments/probe_rss_feeds.py
"""
import argparse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from dotenv import load_dotenv

HOMES = {
    "KONTAN": "https://www.kontan.co.id/", "IDXCHANNEL": "https://www.idxchannel.com/",
    "KOMPAS": "https://www.kompas.com/", "CNBC": "https://www.cnbcindonesia.com/",
    "WARTAEKONOMI": "https://wartaekonomi.co.id/", "EMITENNEWS": "https://www.emitennews.com/",
    "INVESTORID": "https://investor.id/", "BERITASATU": "https://www.beritasatu.com/",
}


def item_times(soup):
    out = []
    for tag in soup.find_all(["item", "entry"]):
        t = tag.find(["pubDate", "pubdate", "published", "updated", "dc:date"])
        if not t:
            continue
        txt = t.get_text(strip=True)
        try:
            dt = parsedate_to_datetime(txt)
        except (TypeError, ValueError):
            try:
                dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
            except ValueError:
                continue
        if dt.tzinfo:
            out.append(dt)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--websites", default=",".join(HOMES))
    a = ap.parse_args()
    load_dotenv()
    from newscrawler.core.crawler_dict_list import CRAWLER_DICT
    now = datetime.now(timezone.utc)
    for w in a.websites.split(","):
        c = CRAWLER_DICT[w]
        soup, why = c._load_page(HOMES[w])
        if soup is None:
            print(f"{w}: homepage did not load: {why}")
            continue
        feeds = sorted({l.get("href") for l in soup.find_all("link", rel="alternate")
                        if l.get("type") in ("application/rss+xml", "application/atom+xml") and l.get("href")})
        if not feeds:
            print(f"{w}: no RSS/Atom <link rel=alternate> on the homepage")
        for f in feeds[:3]:
            url = f if f.startswith("http") else HOMES[w].rstrip("/") + "/" + f.lstrip("/")
            fs, why = c._load_page(url)
            if fs is None:
                print(f"{w}: feed {url} did not load: {why}")
                continue
            times = item_times(fs)
            n = len(fs.find_all(["item", "entry"]))
            age = round((now - max(times)).total_seconds() / 60) if times else None
            print(f"{w}: feed {url}: {n} items, {len(times)} dated, newest {age} min old")


if __name__ == "__main__":
    main()
