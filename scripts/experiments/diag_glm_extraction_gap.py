"""SYS-246 (#531) diagnostic: what is in the GLM-vs-DeepSeek entity gap, and who are the outlet leaks?

    venv\\Scripts\\python.exe scripts/experiments/diag_glm_extraction_gap.py --date 2026-11-23

Read-only (`SET TRANSACTION READ ONLY` via `load_day_data`); makes no API call: it re-scores the cached GLM replies.
The loose key below is a DIAGNOSTIC only. It never changes a Go/No-Go bar: it says how much of the gap is
naming style (parentheses, legal forms, English vs Indonesian) and how much is a real missing or invented entity.
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_glm_extraction_day as ev  # noqa: E402

_PAREN = re.compile(r"\([^)]*\)")
_ADMIN = re.compile(r"\b(?:kabupaten|kab|kota|kecamatan|kec|kelurahan|desa|provinsi|kampung)\b")
# English <-> Indonesian names DeepSeek and GLM split on (measured on the 50-row smoke test's top diffs)
_EN_ID = {
    "united states": "amerika serikat", "us": "amerika serikat", "usa": "amerika serikat", "as": "amerika serikat",
    "singapore": "singapura", "southeast asia": "asia tenggara", "norway": "norwegia", "china": "tiongkok",
    "pacific ocean": "samudra pasifik", "turkey": "turki", "japan": "jepang", "france": "prancis",
    "sweden": "swedia", "denmark": "denmark", "mexico": "meksiko", "germany": "jerman", "russia": "rusia",
    "india": "india", "united kingdom": "inggris", "uk": "inggris", "south korea": "korea selatan",
}


def loose(label: str) -> str:
    """Casefold, drop parentheses / legal forms / admin words, map English country names to Indonesian."""
    s = ev.normalise_org(_PAREN.sub(" ", label))
    s = " ".join(_ADMIN.sub(" ", s).split())
    return _EN_ID.get(s, s)


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ev.ROOT, ".env"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2026-11-23")
    args = ap.parse_args()

    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    articles, resolver = ev.load_day_data(SQLAlchemyClient(), args.date)
    cache = ev.load_cache(os.path.join(ev.OUT_DIR, f"{args.date}_cache.jsonl"))
    norm = ev.EntityNormalizer().normalize

    strict = {t: [0, 0, 0] for t in ev.ENTITY_TYPES}
    soft = {t: [0, 0, 0] for t in ev.ENTITY_TYPES}
    explained = Counter()        # FN that has a same-loose-key FP in the same article (a naming variant)
    real_fn, real_fp = Counter(), Counter()
    glm_leaks, ds_leaks = Counter(), Counter()
    ds_leak_articles = glm_leak_articles = 0

    for art in articles:
        rec = cache.get(int(art["article_id"]))
        if not rec or not rec.get("parsed"):
            continue
        parsed = rec["parsed"]
        # outlet leakage: GLM from its reply, DeepSeek from its stored mentions (same outlet list)
        hit = [norm(str(x.get("name") or "")) for f in ("organizations", "persons")
               for x in (parsed.get(f) or []) if isinstance(x, dict)]
        hit = [" ".join(n.replace(".", " ").split()) for n in hit]
        hit = [n for n in hit if n in ev._OUTLET_NAMES]
        glm_leaks.update(hit)
        glm_leak_articles += bool(hit)
        ds_hit = [" ".join(norm(m["name"]).replace(".", " ").split()) for m in art["db_mentions"]
                  if m["entity_type"] in ("ORGANIZATION", "PERSON")]
        ds_hit = [n for n in ds_hit if n in ev._OUTLET_NAMES]
        ds_leaks.update(ds_hit)
        ds_leak_articles += bool(ds_hit)

        db = {t: set() for t in ev.ENTITY_TYPES}
        for m in art["db_mentions"]:
            if m["entity_type"] in db:
                db[m["entity_type"]].add(f"id:{m['entity_id']}")
        glm, _, _ = resolver.resolve_extraction(parsed)
        for t in ev.ENTITY_TYPES:
            tp, fp, fn = len(db[t] & glm[t]), len(glm[t] - db[t]), len(db[t] - glm[t])
            for i, v in enumerate((tp, fp, fn)):
                strict[t][i] += v
            ref_loose = {loose(resolver.label_for(k)) for k in db[t]}
            cand_loose = {loose(resolver.label_for(k)) for k in glm[t]}
            stp, sfp, sfn = len(ref_loose & cand_loose), len(cand_loose - ref_loose), len(ref_loose - cand_loose)
            for i, v in enumerate((stp, sfp, sfn)):
                soft[t][i] += v
            cand_by_loose = {loose(resolver.label_for(k)) for k in glm[t] - db[t]}
            for k in db[t] - glm[t]:
                lbl = resolver.label_for(k)
                if loose(lbl) in cand_by_loose:
                    explained[t] += 1
                else:
                    real_fn[f"{t}:{lbl}"] += 1
            ref_by_loose = {loose(resolver.label_for(k)) for k in db[t] - glm[t]}
            for k in glm[t] - db[t]:
                if loose(resolver.label_for(k)) not in ref_by_loose:
                    real_fp[f"{t}:{resolver.label_for(k)}"] += 1

    def pooled(c):
        return ev._prf(*(sum(c[t][i] for t in ev.ENTITY_TYPES) for i in range(3)))

    print(f"=== {args.date}: strict (production-key) vs loose (naming-variant tolerant) F1 ===")
    for t in ev.ENTITY_TYPES:
        s, l = ev._prf(*strict[t]), ev._prf(*soft[t])
        print(f"  {t:<13} strict F1 {s['f1']:.3f}   loose F1 {l['f1']:.3f}   FN explained by a naming variant: {explained[t]}"
              f" of {strict[t][2]}")
    ps, pl = pooled(strict), pooled(soft)
    print(f"  {'pooled':<13} strict F1 {ps['f1']:.3f}   loose F1 {pl['f1']:.3f}")
    print("\n=== outlet leakage (articles with >= 1 outlet as ORGANIZATION/PERSON) ===")
    print(f"  GLM      {glm_leak_articles}/{len(articles)}  {dict(glm_leaks.most_common(8))}")
    print(f"  DeepSeek {ds_leak_articles}/{len(articles)}  {dict(ds_leaks.most_common(8))}  (stored mentions, same list)")
    print("\n=== top real misses (GLM dropped a DeepSeek entity with no naming-variant twin) ===")
    for k, n in real_fn.most_common(15):
        print(f"  {n:>3}  {k}")
    print("\n=== top real extras (GLM added an entity with no naming-variant twin) ===")
    for k, n in real_fp.most_common(15):
        print(f"  {n:>3}  {k}")
    out = os.path.join(ev.OUT_DIR, f"{args.date}_gap_diagnostic.json")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"strict_pooled": ps, "loose_pooled": pl,
                   "strict": {t: ev._prf(*strict[t]) for t in ev.ENTITY_TYPES},
                   "loose": {t: ev._prf(*soft[t]) for t in ev.ENTITY_TYPES},
                   "fn_explained_by_naming": dict(explained),
                   "glm_outlet_leaks": dict(glm_leaks), "deepseek_outlet_leaks": dict(ds_leaks),
                   "glm_leak_articles": glm_leak_articles, "deepseek_leak_articles": ds_leak_articles,
                   "top_real_misses": real_fn.most_common(30), "top_real_extras": real_fp.most_common(30)},
                  f, ensure_ascii=False, indent=2)
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
