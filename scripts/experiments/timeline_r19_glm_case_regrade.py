"""Are GLM's extra merges (SYS-271) the same case? (owner, 2026-12-03)

SYS-271 (`reports/timeline_eval/r16_glm_pair_judge_dev_b.json`, AC3) paired 200 GLM-formed dev B moments with the
DeepSeek moment from the same atoms and graded both with the frozen occurrence-level `moment` panel: GLM 144/200,
DeepSeek 157/200. This re-grades the same 200 pairs with the draft CASE guide
(`data/timeline_eval/moment_case_guide.md`, same panel, earliest 8 members as before). Under the case unit a merge
of an incident and its follow-up is right, so GLM's looser merging may be a gain, not a loss. GLM's own moments are
also reported DeepSeek-alone (GLM never grades itself alone). Cache keys `case|<sid key>`, shared with r17/r18.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r19_glm_case_regrade.py
"""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402

R16 = os.path.join(te.OUT_DIR, "r16_glm_pair_judge_dev_b.json")
REPORT = "r19_glm_case_regrade.json"
MAX_USD = 0.10
WORKERS = 8


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from newscrawler.core import judge_panel as jp
    import timeline_r11_ship_bar as r11
    import timeline_r16_glm_pair_judge as r16
    import timeline_r5_gates as r5g

    pairs = json.load(open(R16, encoding="utf-8"))["ac3"]["pairs"]
    snap = json.load(open(os.path.join(te.OUT_DIR, r16.SNAPSHOT), encoding="utf-8"))
    rows = {d["sid"]: r16._row(d) for d in snap["canon"]}
    dev = json.load(open(os.path.join(te.OUT_DIR, "dev_b_entities.json"), encoding="utf-8"))["entities"]
    names = {e["entity_id"]: e["name"] for e in dev}

    def entity(sids):
        counts = Counter(e for s in sids for e in rows[s].entities if e in names)
        return names[min(counts, key=lambda e: (-counts[e], e))] if counts else "?"

    items = {}
    for p in pairs:
        for side in ("glm", "deepseek"):
            sids = sorted(p[side])
            if len(sids) < 2:
                continue
            arts = sorted((rows[s] for s in sids), key=lambda r: (r.published_at, r.sitemap_id))
            items["case|" + r11._sid_key(sids)] = {"entity": entity(sids),
                                                   "members": [te.panel_article(r) for r in arts[:8]]}
    task = jp.Task("moment_case", ("pure", "mixed"), "mixed", "data/timeline_eval/moment_case_guide.md",
                   jp.MOMENT.prompt)
    panel, _ = te.panel(task, te.client())
    start = panel.spent
    verdicts, unjudged, stopped = te.judge_all_parallel(panel, items, panel.spent + MAX_USD, WORKERS)
    ds = next(j.name for j in panel.judges if "deepseek" in j.name)

    def grade(sids):
        sids = sorted(sids)
        if len(sids) < 2:
            return {"strict": "pure", "ds": "pure", "singleton": True}
        key = "case|" + r11._sid_key(sids)
        v = verdicts.get(key)
        if v is None:
            return None
        return {"strict": v.label, "ds": r11._judge_label(panel.cache.get((ds, key))), "singleton": False}

    out, cells = [], Counter()
    for p in pairs:
        g, d = grade(p["glm"]), grade(p["deepseek"])
        if g is None or d is None:
            continue
        cells[(d["ds"], g["ds"])] += 1
        out.append({"same_moment": p["same_moment"], "glm_n": len(p["glm"]), "ds_n": len(p["deepseek"]),
                    "glm": g, "deepseek": d, "occurrence_glm": p["glm_grade"]["strict"],
                    "occurrence_ds": p["deepseek_grade"]["strict"],
                    "glm_headlines": [m["date"] + " " + m["headline"] for m in
                                      [te.panel_article(r) for r in sorted((rows[s] for s in p["glm"]),
                                                                           key=lambda r: (r.published_at, r.sitemap_id))][:8]]})
    n = len(out)
    diff = [r for r in out if not r["same_moment"]]
    s = {
        "n": n, "differing": len(diff),
        "glm_strict_pure": sum(r["glm"]["strict"] == "pure" for r in out),
        "glm_ds_alone_pure": sum(r["glm"]["ds"] == "pure" for r in out),
        "ds_strict_pure": sum(r["deepseek"]["strict"] == "pure" for r in out),
        "ds_ds_alone_pure": sum(r["deepseek"]["ds"] == "pure" for r in out),
        "differing_glm_ds_alone_pure": sum(r["glm"]["ds"] == "pure" for r in diff),
        "differing_ds_ds_alone_pure": sum(r["deepseek"]["ds"] == "pure" for r in diff),
        "differing_glm_bigger": sum(r["glm_n"] > r["ds_n"] for r in diff),
        "cells_ds_then_glm_dsalone": {f"{a}->{b}": c for (a, b), c in cells.items()},
        "unjudged": len(unjudged), "stopped": stopped, "spend_usd": round(panel.spent - start, 6),
    }
    for k in ("glm_strict_pure", "glm_ds_alone_pure", "ds_strict_pure", "ds_ds_alone_pure"):
        s[k + "_lb"] = round(r5g.wilson_lower(s[k], n), 4) if n else 0.0
    path = te.write_report(REPORT, {"summary": s, "rows": out})
    print(json.dumps(s, indent=1))
    print("wrote", path)
    return 0 if n == len(pairs) else 1


if __name__ == "__main__":
    sys.exit(main())
