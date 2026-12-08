"""QA 2026-11-25, OPS-57 round 1: one mutant per fixed behaviour of the timeline tasks (AC1), constructed anchors
(AC2) and moment's 20 + 20 minimum (AC3), applied in a scratch copy of HEAD (never the live tree); runs only
tests/unit/test_ops57_acceptance.py.

    git archive HEAD | tar -x -C <scratch tree>
    venv\Scripts\python.exe scripts/experiments/qa_20261125/qa_ops57_r1_mutants.py <scratch tree>

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after)."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("qa_mutants_base", os.path.join(HERE, "..", "qa_20261121", "qa_mutants.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

JP = "newscrawler/core/judge_panel.py"
MA = "newscrawler/core/moment_anchors.py"
T = ["tests/unit/test_ops57_acceptance.py"]

base.MUTANTS = {"OPS-57": [
    # AC1
    ("event_pair safe label is 'different'", JP, '("same", "different"), "undecided"', '("same", "different"), "different"', T),
    ("moment safe label is 'pure'", JP, '("pure", "mixed"), "mixed"', '("pure", "mixed"), "pure"', T),
    ("moment_label safe label is 'supported'", JP, '("supported", "unsupported"), "unsupported"',
     '("supported", "unsupported"), "supported"', T),
    ("event_pair not registered", JP, "(RAIL, MERGE, EVENT_PAIR, MOMENT, MOMENT_LABEL)", "(RAIL, MERGE, MOMENT, MOMENT_LABEL)", T),
    ("moment prompt drops the articles", JP, r"## Judge this moment\nEntity: {item['entity']}\nArticles:\n{_members(item)}",
     r"## Judge this moment", T),
    # AC2
    ("constructed never recognised", JP, 'constructed = not owner and bool(anchors) and all(a.labeller == "constructed" for a in anchors)',
     "constructed = False", T),
    ("constructed tagged as delegate", JP, 'return f" {CONSTRUCTED_TAG}"', 'return f" {DELEGATE_TAG}"', T),
    ("recall lines carry no tag", JP, "recall {sum(found) / len(found):.3f}{tag}\")", "recall {sum(found) / len(found):.3f}\")", T),
    ("pure anchors labelled by delegate", MA, '"pure", "constructed",', '"pure", "delegate",', T),
    ("splice gap check gone", MA, "<= timedelta(days=SPLICE_GAP_DAYS)", "< timedelta(days=0)", T),
    ("splice title check gone", MA, "< SPLICE_TITLE_JACCARD if wa | wb else False", "< 2 if wa | wb else False", T),
    ("one-outlet groups are pure", MA, "CAP, MIN_OUTLETS, MEMBERS = 40, 2, 2", "CAP, MIN_OUTLETS, MEMBERS = 40, 1, 2", T),
    ("splice members not sorted", MA, "key=lambda m: (m.published_at, m.sitemap_id))\n        out.append",
     "key=lambda m: -m.sitemap_id)\n        out.append", T),
    # AC3
    ("moment needs no minimum", JP, "_moment_prompt, min_each=20)", "_moment_prompt, min_each=0)", T),
    ("gate ignores the minimum", JP, "\n            and not (task and missing(task, calibration)))", ")", T),
    ("scored run gates without the task", JP, "    if not calibrated(calibration, task):\n        out(f\"{task.name}: uncalibrated: panel",
     "    if not calibrated(calibration):\n        out(f\"{task.name}: uncalibrated: panel", T),
    ("missing text drops the count", JP, 'f"; {n} {lab} anchors missing ({have.get(lab, 0)} of >= {task.min_each})"',
     'f"; {lab} anchors missing"', T),
    ("20 of each is not enough", JP, "if have.get(lab, 0) < task.min_each}", "if have.get(lab, 0) <= task.min_each}", T),
]}

if __name__ == "__main__":
    results = base.run(sys.argv[1], ["OPS-57"])
    print("killed %d of %d" % (sum(r[2] == "KILLED" for r in results), len(results)))
