"""Check the draft CASE-level moment guide (data/timeline_eval/moment_case_guide.md) before any decision (2026-12-02).

1. Calibration: OPS-57's constructed anchors (scripts/judge_panel.py `moment_anchors`: syndicated copy groups =
   pure; two groups of one entity > 7 days apart with title Jaccard < 0.2 = splice), CAP per kind, judged by the
   same two-family panel under the frozen guide and under the case guide. Under the case unit a splice can be one
   case (an incident and its trial two weeks later), so a splice called pure is listed, not silently counted wrong.
2. Fresh rows: the complete no-cap DeepSeek formation of dev B, replayed from COPIES of the r16/r12 verdict caches
   (a cache miss raises: $0), 200 non-singleton moments drawn with a seed never used for grading, excluding SYS-260's
   200 graded article sets; each graded under both guides (frozen replies are reused by key where SYS-271 graded them).

    venv\\Scripts\\python.exe scripts/experiments/timeline_r18_case_check.py
"""
import importlib.util
import json
import os
import random
import shutil
import sys
import tempfile
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402

SEED_ANCHORS = 20261124          # OPS-57's seed
CAP = 100                        # per kind (OPS-57 used 40)
SEED_ROWS = 20261206             # fresh: never used to draw graded moments
ROWS = 200
MAX_USD = 0.30
WORKERS = 8
REPORT = "r18_case_check.json"


def _judge_panel_module():
    path = os.path.join(te.ROOT, "scripts", "judge_panel.py")
    spec = importlib.util.spec_from_file_location("judge_panel_script", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _labels(panel, key):
    import timeline_r11_ship_bar as r11
    return {j.name: r11._judge_label(panel.cache.get((j.name, key))) for j in panel.judges}


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from sqlalchemy import text
    from newscrawler.core import event_judge, judge_panel as jp, timeline_build
    import timeline_r11_ship_bar as r11
    import timeline_r16_glm_pair_judge as r16
    import timeline_r5_gates as r5g

    db = te.client()
    case_task = jp.Task("moment_case", ("pure", "mixed"), "mixed", "data/timeline_eval/moment_case_guide.md",
                        jp.MOMENT.prompt)
    frozen, _ = te.panel(jp.MOMENT, db)
    case, _ = te.panel(case_task, db)
    start = frozen.spent + case.spent

    def budget(p):
        return p.spent + max(0.0, MAX_USD - (frozen.spent + case.spent - start)) / 2

    # ---- 1. calibration on constructed anchors
    jps = _judge_panel_module()
    jps.construct_moment_anchors.__defaults__ = (CAP,)     # (groups, seed, cap=CAP): OPS-57 drew 40 per kind
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        items, anchors = jps.moment_anchors(session, SEED_ANCHORS)
    calib = {}
    for name, p in (("frozen", frozen), ("case", case)):
        # a fresh key for both guides: OPS-57's cached replies were for its 11-24 window's members
        prefix = "r18|" if name == "frozen" else "case|r18|"
        v, unjudged, stopped = te.judge_all_parallel(p, {prefix + k: x for k, x in items.items()}, budget(p), WORKERS)
        got = {k[len(prefix):]: x.label for k, x in v.items()}
        splices = [a for a in anchors if a.label == "mixed" and a.item_id in got]
        pures = [a for a in anchors if a.label == "pure" and a.item_id in got]
        calib[name] = {"splices": len(splices), "splices_flagged": sum(got[a.item_id] == "mixed" for a in splices),
                       "pure": len(pures), "pure_false_mixed": sum(got[a.item_id] == "mixed" for a in pures),
                       "unjudged": len(unjudged), "stopped": stopped,
                       "splices_called_pure": [{"id": a.item_id, "members": [m["date"] + " " + m["headline"]
                                                                             for m in items[a.item_id]["members"]]}
                                               for a in splices if got[a.item_id] == "pure"]}
        c = calib[name]
        print(f"calibration [{name}]: splices flagged mixed {c['splices_flagged']}/{c['splices']}; pure anchors "
              f"called mixed {c['pure_false_mixed']}/{c['pure']}; unjudged {c['unjudged']}", flush=True)

    # ---- 2. fresh rows from the complete dev B formation ($0 replay)
    tmp = tempfile.mkdtemp(prefix="r18_")
    for name in ("r16_ds_pair_cache.jsonl", "r12_pair_cache.jsonl"):
        shutil.copy(os.path.join(te.OUT_DIR, name), os.path.join(tmp, name))

    class NoCalls:
        name, priced = "stub", False

        def __getattr__(self, item):
            raise RuntimeError("cache miss: the replay must make no model call")

    snap = json.load(open(os.path.join(te.OUT_DIR, r16.SNAPSHOT), encoding="utf-8"))
    canon = [r16._row(d) for d in snap["canon"]]
    rows_by_id = {r.sitemap_id: r for r in canon}
    _, vecs = r16._encoder_and_vecs()
    atoms = r16.atoms_of(canon, vecs)
    r16.apply_fast_medoid()
    store = r16.FileStore(os.path.join(tmp, "r16_ds_pair_cache.jsonl"), seeds=(os.path.join(tmp, "r12_pair_cache.jsonl"),))
    judge = event_judge.PairJudge(NoCalls(), store, lambda *a: None, cap=0.0, spent=0.0, usage_prefix="eval:")
    run = timeline_build._judged_moments(atoms, judge)
    used = {g["key"] for g in json.load(open(os.path.join(te.OUT_DIR, "r11_ship_bar_dev_b.json"),
                                             encoding="utf-8"))["moments_graded"]}
    pool = []
    for m in run.moments:
        sids = sorted({a.sitemap_id for at in m for a in at.articles})
        if len(sids) >= 2 and r11._sid_key(sids) not in used:
            pool.append((r11._sid_key(sids), sids))
    pool.sort()
    sample = random.Random(SEED_ROWS).sample(pool, ROWS)
    dev = json.load(open(os.path.join(te.OUT_DIR, "dev_b_entities.json"), encoding="utf-8"))["entities"]
    names = {e["entity_id"]: e["name"] for e in dev}

    def entity(sids):
        counts = Counter(e for s in sids for e in rows_by_id[s].entities if e in names)
        return names[min(counts, key=lambda e: (-counts[e], e))] if counts else "?"

    row_items = {}
    for key, sids in sample:
        arts = sorted((rows_by_id[s] for s in sids), key=lambda r: (r.published_at, r.sitemap_id))
        row_items[key] = {"entity": entity(sids), "members": [te.panel_article(r) for r in arts[:8]]}
    print(f"fresh rows: {len(pool)} non-singleton moments outside SYS-260's 200; grading {len(sample)} "
          f"(seed {SEED_ROWS}) under both guides", flush=True)
    vf, uf, sf = te.judge_all_parallel(frozen, row_items, budget(frozen), WORKERS)
    vc, uc, sc = te.judge_all_parallel(case, {"case|" + k: v for k, v in row_items.items()}, budget(case), WORKERS)
    out, cells = [], Counter()
    for key, sids in sample:
        f, c = vf.get(key), vc.get("case|" + key)
        if f is None or c is None:
            continue
        cells[(f.label, c.label)] += 1
        out.append({"key": key, "n": len(sids), "frozen": f.label, "case": c.label,
                    "case_judges": _labels(case, "case|" + key), "entity": row_items[key]["entity"],
                    "headlines": [m["date"] + " " + m["headline"] for m in row_items[key]["members"]]})
    n = len(out)
    fp, cp = sum(r["frozen"] == "pure" for r in out), sum(r["case"] == "pure" for r in out)
    by_size = {}
    for lo, hi, nm in ((2, 2, "2"), (3, 4, "3-4"), (5, 9, "5-9"), (10, 10 ** 6, "10+")):
        sub = [r for r in out if lo <= r["n"] <= hi]
        by_size[nm] = [sum(r["frozen"] == "pure" for r in sub), sum(r["case"] == "pure" for r in sub), len(sub)]
    fresh = {"pool": len(pool), "rows": n, "frozen_pure": fp, "case_pure": cp,
             "frozen_lb": round(r5g.wilson_lower(fp, n), 4) if n else 0.0,
             "case_lb": round(r5g.wilson_lower(cp, n), 4) if n else 0.0,
             "transitions": {f"{a}->{b}": k for (a, b), k in cells.items()}, "by_size": by_size,
             "unjudged": len(uf) + len(uc), "stopped": [sf, sc]}
    spend = frozen.spent + case.spent - start
    print(f"fresh rows: frozen {fp}/{n} (LB {fresh['frozen_lb']}), case {cp}/{n} (LB {fresh['case_lb']}); "
          f"transitions {fresh['transitions']}; by size [frozen, case, n] {by_size}", flush=True)
    print(f"spend ${spend:.4f} (eval:)", flush=True)
    path = te.write_report(REPORT, {"calibration": calib, "fresh": fresh, "spend_usd": round(spend, 6),
                                    "moments": out})
    print(f"wrote {path}")
    complete = n == ROWS and not fresh["unjudged"] and all(not c["unjudged"] for c in calib.values())
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())
