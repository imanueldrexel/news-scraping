"""ticker-news feasibility: can a free, deterministic tagger find an article's IDX tickers, and how does it
compare with the LLM extraction's ticker links (entity_mentions -> entities.ticker)?

Read-only. Prints, for articles published in [--start, --end):
  - share of articles with a code-in-parentheses ticker "(BBCA)" / "kode saham BBCA" / "$BBCA" / "emiten BBCA"
  - agreement between that regex set and the LLM's ticker set, per article
  - tickers whose code is also an ordinary lowercase word (BUMI = "earth"): LLM links with and without a code anchor
Usage: venv\\Scripts\\python.exe scripts/experiments/probe_ticker_tagging.py --start 2026-11-20 --end 2026-11-28
"""
import argparse
import collections
import os
import re

import psycopg2
from dotenv import load_dotenv

CODE = r"([A-Z]{4})"
PATTERNS = [
    re.compile(r"\(\s*(?:IDX|BEI|BEI\s*:|IDX\s*:)?\s*:?\s*" + CODE + r"\s*\)"),
    re.compile(r"\bkode\s+(?:saham|emiten)\s*:?\s*" + CODE + r"\b", re.I),
    re.compile(r"\$" + CODE + r"\b"),
    re.compile(r"\b(?:emiten|saham)\s+" + CODE + r"\b"),
]


def regex_tickers(text, valid):
    found = set()
    for p in PATTERNS:
        for m in p.finditer(text):
            code = m.group(1).upper()
            if code in valid:
                found.add(code)
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-11-20")
    ap.add_argument("--end", default="2026-11-28")
    ap.add_argument("--examples", type=int, default=3)
    a = ap.parse_args()
    load_dotenv()
    con = psycopg2.connect(host=os.getenv("POSTGRES_DB_HOST"), port=os.getenv("POSTGRES_DB_PORT"),
                           user=os.getenv("POSTGRES_DB_USER"), password=os.getenv("POSTGRES_DB_PASS"),
                           dbname=os.getenv("POSTGRES_DB_NAME"))
    cur = con.cursor()
    cur.execute("select ticker from listed_companies")
    valid = {r[0] for r in cur.fetchall()}
    cur.execute("""select a.sitemap_id, s.headline, a.extracted_text, a.topic from articles a
                   join sitemaps s using(sitemap_id)
                   where s.published_at >= %s and s.published_at < %s""", (a.start, a.end))
    arts = {r[0]: (r[1] or "", r[2] or "", r[3]) for r in cur.fetchall()}
    cur.execute("""select distinct em.sitemap_id, e.ticker from entity_mentions em
                   join entities e on e.entity_id = em.entity_id
                   where e.ticker is not null and em.sitemap_id = any(%s)""", (list(arts),))
    llm = collections.defaultdict(set)
    for sid, t in cur.fetchall():
        llm[sid].add(t)

    n = len(arts)
    rx = {sid: regex_tickers(h + "\n" + b, valid) for sid, (h, b, _) in arts.items()}
    with_rx = sum(1 for s in rx.values() if s)
    with_llm = sum(1 for s in llm.values() if s)
    both = sum(1 for sid in arts if rx[sid] and llm.get(sid))
    pairs_llm = sum(len(s) for s in llm.values())
    pairs_rx = sum(len(s) for s in rx.values())
    pairs_both = sum(len(rx[sid] & llm.get(sid, set())) for sid in arts)
    print(f"articles {n}; with regex ticker {with_rx} ({with_rx / n:.1%}); with LLM ticker {with_llm} "
          f"({with_llm / n:.1%}); both {both}")
    print(f"(article,ticker) pairs: LLM {pairs_llm}, regex {pairs_rx}, both {pairs_both}; "
          f"LLM pairs a code anchor confirms {pairs_both / max(pairs_llm, 1):.1%}; "
          f"regex pairs the LLM also has {pairs_both / max(pairs_rx, 1):.1%}")
    by_topic = collections.Counter(arts[s][2] for s in llm if llm[s])
    print("LLM-ticker articles by topic:", dict(by_topic.most_common()))

    # tickers that are ordinary words in running text
    words = collections.Counter()
    for h, b, _ in arts.values():
        for w in set(re.findall(r"\b[a-z]{4}\b", (h + " " + b))):
            words[w] += 1
    wordlike = sorted((t for t in valid if words[t.lower()] >= 20), key=lambda t: -words[t.lower()])
    print("\ntickers that are common lowercase words (articles containing the word):")
    for t in wordlike[:25]:
        llm_arts = [sid for sid in arts if t in llm.get(sid, set())]
        anchored = [sid for sid in llm_arts if t in rx[sid]]
        print(f"  {t}: word in {words[t.lower()]} articles; LLM links {len(llm_arts)}, "
              f"of which code-anchored {len(anchored)}")
        for sid in [s for s in llm_arts if s not in anchored][:a.examples]:
            print(f"      unanchored e.g. {sid}: {arts[sid][0][:110]}")

    # LLM pairs with no anchor: sample headlines for eyeballing
    un = [(sid, t) for sid in arts for t in llm.get(sid, set()) - rx[sid]]
    print(f"\nLLM pairs without a code anchor: {len(un)}; sample:")
    for sid, t in un[:: max(1, len(un) // 15)][:15]:
        print(f"  {t}  {arts[sid][0][:120]}")
    rx_only = [(sid, t) for sid in arts for t in rx[sid] - llm.get(sid, set())]
    print(f"\nregex pairs the LLM missed: {len(rx_only)}; sample:")
    for sid, t in rx_only[:: max(1, len(rx_only) // 10)][:10]:
        print(f"  {t}  {arts[sid][0][:120]}")


if __name__ == "__main__":
    main()
