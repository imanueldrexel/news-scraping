"""QA SYS-291 (2026-12-07): production ticker_tagger.route vs the frozen experiment router
(ticker_e1_arms.arm_b_route, b_prime=True, DB universe as SYS-287 measured it) on every
headline+lead candidate pair of the Nov+Dec fast-lane corpus. Read-only.

    venv\\Scripts\\python.exe scripts/experiments/qa_2026-12-07/sys291_parity.py
"""
import collections
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
EXP = ROOT / "scripts" / "experiments"
for p in (str(EXP), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import ticker_e1 as e1  # noqa: E402  (loads .env)
import ticker_e1_arms as arms  # noqa: E402
import ticker_tagger_e1 as tt  # noqa: E402
import ticker_t2_heldout as ho  # noqa: E402
from newscrawler.core import ticker_tagger as tg  # noqa: E402
from newscrawler.core.ticker_reference import load_reference_universe  # noqa: E402

MAP = {"clear_A": "clear_A", "clear_L": "clear_L", "ambiguous": "ambiguous",
       "clear_F": "F", "clear_M": "M", "clear_none": None, None: None}


def main() -> int:
    con = e1._connect_readonly()
    try:
        cur = con.cursor()
        eu = tt.load_universe(cur)
        sm = arms.load_short_aliases_db(cur, eu.valid_tickers)
        cur.execute(
            """SELECT s.sitemap_id, s.headline, a.extracted_text FROM sitemaps s JOIN articles a USING (sitemap_id)
               WHERE s.posted_at >= 20261101 AND s.sources = ANY(%s)""",
            (list(ho.search.tt.FASTLANE_SOURCES),),
        )
        rows = cur.fetchall()
    finally:
        con.close()
    sr = arms.compile_short_regex(sm)
    pu = load_reference_universe()
    print(f"universe: prod valid={len(pu.valid_tickers)} db valid={len(eu.valid_tickers)} "
          f"valid_diff={sorted(pu.valid_tickers ^ eu.valid_tickers)[:20]}")
    print(f"collisions equal: {pu.collisions == eu.collisions}; shorts prod={len(pu.short_aliases)} db={len(sm)} "
          f"short_diff={sorted(set(pu.short_aliases.items()) ^ set(sm.items()))[:20]}")
    alias_diff = {t for t in set(pu.aliases) | set(eu.aliases) if pu.aliases.get(t) != eu.aliases.get(t)}
    print(f"multi-word alias tickers differing: {len(alias_diff)} {sorted(alias_diff)[:20]}")

    n, diffs = 0, collections.Counter()
    examples = []
    for sid, head, body in rows:
        head, body = head or "", body or ""
        cands = ho._candidates(head, body, pu) | tt.headline_lead_candidates(head, body, eu)
        for t in sorted(cands):
            n += 1
            p = tg.route(head, body, t, pu)
            x = MAP[arms.arm_b_route(head, body, t, eu, sm, sr, b_prime=True)]
            if p != x:
                diffs[(x, p)] += 1
                if len(examples) < 15:
                    examples.append((sid, t, x, p, head[:90]))
    print(f"articles={len(rows)} pairs={n} disagreements={sum(diffs.values())}")
    for k, v in diffs.most_common():
        print(f"  frozen={k[0]} prod={k[1]}: {v}")
    for ex in examples:
        print("  ", ex)
    return 0


if __name__ == "__main__":
    sys.exit(main())
