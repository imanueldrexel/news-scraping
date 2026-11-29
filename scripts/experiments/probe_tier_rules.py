"""ticker-news (ADR-037 revision check): how do the proposed Tier F / Tier L / event-badge rules behave on the
corpus? Read-only.

For headline-anchored (tier-A candidate) articles from the fast-lane sources in [--start, --end):
  - Tier F: headlines matching the opinion/SEO patterns; how many also match a badge (the precedence rule)
  - Tier L: articles demoted by rule v1 (>= 3 tickers in lead + 2 paragraphs) vs rule v2 (ticker absent from the
    headline and >= 3 in the opening, or >= 5 in the opening regardless)
  - badges: headline matches per badge (is a >= 75 positive draw per badge even available?)
Prints counts and sample headlines for each bucket. Window on sitemaps.posted_at (int yyyymmdd): published_at
only exists since SYS-114 (mid-November 2026).
Usage: venv\\Scripts\\python.exe scripts/experiments/probe_tier_rules.py --start 2026-09-01 --end 2026-11-29
"""
import argparse
import collections
import os
import re
import sys

import psycopg2
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(__file__))
import probe_mover_coverage as m  # noqa: E402  (matchers: norm, CTX, BODY_PATTERNS)

FASTLANE = ("KONTAN", "IDXCHANNEL", "KOMPAS", "CNBC", "WARTAEKONOMI", "EMITENNEWS", "INVESTORID", "BERITASATU")
TIER_F = re.compile(r"\b(rekomendasi|saham pilihan|target harga|layak dikoleksi|prospek saham)\b", re.I)
BADGES = {
    "DIVIDEN": re.compile(r"\bdividen\b", re.I),
    "LABA/LK": re.compile(r"\b(laba|rugi bersih|laporan keuangan|kinerja keuangan|pendapatan)\b", re.I),
    "RIGHTS ISSUE/PP": re.compile(r"\b(rights issue|hmetd|private placement|pmthmetd|penambahan modal)\b", re.I),
    "SUSPENSI/UMA": re.compile(r"\b(suspensi|suspend|disuspensi|uma|unusual market activity|digembok)\b", re.I),
    "M&A": re.compile(r"\b(akuisisi|mengakuisisi|merger|caplok|mencaplok|ambil alih|pengambilalihan)\b", re.I),
    "INSIDER": re.compile(r"\b(borong|jual|lepas|tambah|kurangi|serok)\b.{0,40}\b(direktur|dirut|komisaris|"
                          r"pengendali|insider)\b", re.I),
}


def opening(body):
    paras = [p for p in re.split(r"\n\s*\n|\n", body) if p.strip()]
    return "\n".join(paras[:3])        # lead + first 2 paragraphs


def body_tickers(text, valid):
    found = set()
    for p in m.BODY_PATTERNS:
        for x in p.finditer(text):
            if x.group(1) in valid:
                found.add(x.group(1))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-09-01")
    ap.add_argument("--end", default="2026-11-29")
    ap.add_argument("--examples", type=int, default=6)
    a = ap.parse_args()
    load_dotenv()
    con = psycopg2.connect(host=os.getenv("POSTGRES_DB_HOST"), port=os.getenv("POSTGRES_DB_PORT"),
                           user=os.getenv("POSTGRES_DB_USER"), password=os.getenv("POSTGRES_DB_PASS"),
                           dbname=os.getenv("POSTGRES_DB_NAME"))
    cur = con.cursor()
    cur.execute("select ticker from listed_companies where delisting_date is null")
    valid = {r[0] for r in cur.fetchall()}
    cur.execute("select ticker, alias from listed_company_aliases where kind in ('legal','short')")
    aliases = collections.defaultdict(set)
    for t, al in cur.fetchall():
        n = m.norm(al)
        if len(n) >= 6 and " " in n:
            aliases[t].add(n)
    cur.execute("""select s.sources, s.headline, a.extracted_text from sitemaps s join articles a using(sitemap_id)
                   where s.posted_at >= %s and s.posted_at < %s and s.sources = any(%s)""",
                (int(a.start.replace("-", "")), int(a.end.replace("-", "")), list(FASTLANE)))
    rows = cur.fetchall()

    cands = []                          # (headline, body, head_tickers, opening_tickers)
    for src, head, body in rows:
        head, body = head or "", body or ""
        ctx = bool(m.CTX.search(body)) or bool(m.CTX.search(head))
        ht = {tok for tok in set(re.findall(r"\b[A-Z]{4}\b", head)) if tok in valid and ctx}
        nh = " " + m.norm(head) + " "
        ht |= {t for t, names in aliases.items() if any(" " + n + " " in nh for n in names)}
        if ht:
            cands.append((head, body, ht, body_tickers(opening(body), valid)))
    print(f"articles {len(rows)} from {len(FASTLANE)} fast-lane sources; headline-anchored {len(cands)}")

    # Tier F and precedence
    f = [c for c in cands if TIER_F.search(c[0])]
    f_badged = [c for c in f if any(b.search(c[0]) for b in BADGES.values())]
    word = collections.Counter(TIER_F.search(c[0]).group(1).lower() for c in f)
    print(f"\nTier F headlines {len(f)} ({len(f) / max(len(cands), 1):.1%}); by word {dict(word)}; "
          f"also badge-matching (precedence -> promoted back to alert): {len(f_badged)}")
    for c in f_badged[:a.examples]:
        print("   promoted:", c[0][:120])
    for c in [c for c in f if c not in f_badged][:a.examples]:
        print("   stays F :", c[0][:120])
    rek = [c for c in cands if re.search(r"\brekomendasi\b", c[0], re.I) and re.search(r"\b(rups|dividen)\b", c[0], re.I)]
    print(f"   headlines with 'rekomendasi' + RUPS/dividen: {len(rek)}")
    for c in rek[:a.examples]:
        print("      ", c[0][:120])

    # Tier L v1 vs v2, per (article, headline ticker)
    v1 = v2 = 0
    only_v1, only_v2 = [], []
    for head, body, ht, ot in cands:
        n_open = len(ot | ht)
        for t in ht:
            r1 = n_open >= 3
            r2 = (t not in ht and len(ot) >= 3) or len(ot) >= 5
            v1 += r1
            v2 += r2
            if r1 and not r2:
                only_v1.append((t, head, n_open))
            if r2 and not r1:
                only_v2.append((t, head, n_open))
    pairs = sum(len(c[2]) for c in cands)
    print(f"\nTier L over {pairs} (article, headline ticker) pairs: v1 demotes {v1} ({v1 / max(pairs, 1):.1%}), "
          f"v2 demotes {v2} ({v2 / max(pairs, 1):.1%}); demoted by v1 only {len(only_v1)}, by v2 only {len(only_v2)}")
    for t, h, n in only_v1[:: max(1, len(only_v1) // a.examples)][:a.examples]:
        print(f"   v1-only {t} ({n} tickers in opening): {h[:110]}")
    for t, h, n in only_v2[:a.examples]:
        print(f"   v2-only {t} ({n}): {h[:110]}")
    # v3 (CTO): v2, plus market-recap/list headlines (top gainers/losers, "N saham/emiten"), unless the headline
    # carries a corporate-action badge (suspensi/UMA, rights issue): a multi-ticker suspension list is material.
    recap = re.compile(r"\b(top gainers?|top losers?|\d+\s+(saham|emiten))\b", re.I)
    exempt = [BADGES["SUSPENSI/UMA"], BADGES["RIGHTS ISSUE/PP"]]
    v3, v3_samples = 0, []
    for head, body, ht, ot in cands:
        r3 = len(ot) >= 5 or (recap.search(head) and not any(b.search(head) for b in exempt))
        v3 += len(ht) if r3 else 0
        if r3 and len(ot) < 5:
            v3_samples.append(head)
    print(f"   v3 (v2 + recap headline, badge-exempt) demotes {v3} ({v3 / max(pairs, 1):.1%}); recap-only samples:")
    for h in v3_samples[:: max(1, len(v3_samples) // a.examples)][:a.examples]:
        print("      ", h[:110])

    # badges
    print("\nbadge matches in headline-anchored headlines:")
    for name, rx in BADGES.items():
        hits = [c for c in cands if rx.search(c[0])]
        print(f"   [{name}] {len(hits)}")
        for c in hits[:: max(1, len(hits) // 3)][:3]:
            print("        ", c[0][:110])


if __name__ == "__main__":
    main()
