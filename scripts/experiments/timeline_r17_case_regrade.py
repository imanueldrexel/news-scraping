"""Re-grade SYS-260's 200 graded dev B moments with a CASE-level guide (owner question 2026-12-02).

The rows are `reports/timeline_eval/r11_ship_bar_dev_b.json` `moments_graded` (strict-AND 161/200 under the frozen
occurrence-level `moment_guide.md`). Each row is rebuilt from the SYS-271 dev B snapshot (canonical rows: title,
lead, source, date) and judged by the same two-family panel with `data/timeline_eval/moment_case_guide.md`; its
replies are cached apart in reports/judge_panel/moment_case_cache.jsonl, usage logged as eval:<model>.
Research only: the case guide is a draft, never calibrated on spliced anchors.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r17_case_regrade.py
"""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402

R11 = os.path.join(te.OUT_DIR, "r11_ship_bar_dev_b.json")
SNAPSHOT = os.path.join(te.OUT_DIR, "r16_dev_b_snapshot.json")
ENTITIES = os.path.join(te.OUT_DIR, "dev_b_entities.json")
REPORT = "r17_case_regrade_dev_b.json"
MAX_USD = 0.15
WORKERS = 8


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from newscrawler.core import judge_panel as jp
    import timeline_r16_glm_pair_judge as r16
    import timeline_r5_gates as r5g

    graded = json.load(open(R11, encoding="utf-8"))["moments_graded"]
    rows = {d["sid"]: r16._row(d) for d in json.load(open(SNAPSHOT, encoding="utf-8"))["canon"]}
    dev = json.load(open(ENTITIES, encoding="utf-8"))["entities"]
    names = {e["entity_id"]: e["name"] for e in dev}
    missing = sorted({s for g in graded for s in g["sids"] if s not in rows})
    if missing:
        raise SystemExit(f"{len(missing)} graded sids are not in the snapshot: {missing[:5]}")

    def entity(sids):
        counts = Counter(e for s in sids for e in rows[s].entities if e in names)
        return names[min(counts, key=lambda e: (-counts[e], e))]

    items = {}
    for g in graded:
        arts = sorted((rows[s] for s in g["sids"]), key=lambda r: (r.published_at, r.sitemap_id))
        items["case|" + g["key"]] = {"entity": entity(g["sids"]), "members": [te.panel_article(r) for r in arts[:8]]}

    task = jp.Task("moment_case", ("pure", "mixed"), "mixed", "data/timeline_eval/moment_case_guide.md",
                   jp.MOMENT.prompt)
    panel, _ = te.panel(task, te.client())
    verdicts, unjudged, stopped = te.judge_all_parallel(panel, items, panel.spent + MAX_USD, WORKERS)
    out, cells = [], Counter()
    for g in graded:
        key = "case|" + g["key"]
        v = verdicts.get(key)
        if v is None:
            continue
        per = {j.name: r16.r11._judge_label(panel.cache.get((j.name, key))) for j in panel.judges}
        cells[(g["verdict"], v.label)] += 1
        out.append({"sids": g["sids"], "n": len(g["sids"]), "strict": g["verdict"], "case": v.label,
                    "case_judges": per, "entity": items[key]["entity"],
                    "headlines": [m["date"] + " " + m["headline"] for m in items[key]["members"]]})
    n = len(out)
    pure = sum(r["case"] == "pure" for r in out)
    strict_pure = sum(r["strict"] == "pure" for r in out)
    by_size = {}
    for lo, hi, name in ((2, 2, "2"), (3, 4, "3-4"), (5, 9, "5-9"), (10, 10 ** 6, "10+")):
        sub = [r for r in out if lo <= r["n"] <= hi]
        by_size[name] = [sum(r["strict"] == "pure" for r in sub), sum(r["case"] == "pure" for r in sub), len(sub)]
    judge_rates = {j.name: sum(r["case_judges"].get(j.name) == "pure" for r in out) / n if n else 0.0
                   for j in panel.judges}
    report = {"rows": n, "strict_pure": strict_pure, "case_pure": pure,
              "strict_lb": round(r5g.wilson_lower(strict_pure, n), 4), "case_lb": round(r5g.wilson_lower(pure, n), 4),
              "transitions": {f"{a}->{b}": c for (a, b), c in cells.items()}, "by_size": by_size,
              "case_judge_pure_rates": judge_rates, "unjudged": unjudged, "stopped": stopped,
              "panel_spent_session": round(panel.spent, 6), "moments": out}
    path = te.write_report(REPORT, report)
    print(f"{n} rows: strict {strict_pure}/{n} (LB {report['strict_lb']}), case {pure}/{n} (LB {report['case_lb']})")
    print("transitions:", report["transitions"])
    print("by size [strict, case, n]:", by_size)
    print("case judge pure rates:", judge_rates, "| unjudged", len(unjudged), "| stopped", stopped, "|", path)
    return 0 if n == len(graded) else 1


if __name__ == "__main__":
    sys.exit(main())
