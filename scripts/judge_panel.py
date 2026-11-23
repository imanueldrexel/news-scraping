#!/usr/bin/env python3
"""OPS-53 (#509, ADR-035): run the frozen two-family judge panel on a task.

    venv\\Scripts\\python.exe scripts/judge_panel.py --task rail --calibrate

--calibrate judges the task's anchor rows and prints the panel's agreement with them, Cohen's kappa and the spend
(logged as `eval:<model>` in api_usage_log), whatever the agreement. The judges are DeepSeek (OPENAI_MODEL, priced)
and Gemini (GEMINI_MODEL, unpriced: its calls are counted). Each judge's reply is cached per item in
reports/judge_panel/<task>_cache.jsonl (local: it holds headlines), so an item is judged once and a run stopped by
a quota resumes. The database is written only by the usage log.
"""
import argparse
import csv
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.constants import (  # noqa: E402
    GEMINI_API_KEY, GEMINI_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL,
)
from newscrawler.core.extraction_provider import (  # noqa: E402
    GeminiProvider, OpenAICompatProvider, ProviderQuotaExhausted,
)

ANCHORS = {"rail": os.path.join(ROOT, "reports", "rail_eval", "heldout", "owner_spot_check.csv")}
CALIBRATE_MAX_USD = 0.10
GEMINI_FREE_TIER_INTERVAL_S = 12.5
RAIL_OWNER_LABELS = {"ok": "ok", "meaningful": "ok", "noise": "noise"}


def rail_anchors(path):
    """(items by id, anchors) from the owner's rail spot check: `ok`/`meaningful` is ok, `noise` is noise."""
    items, anchors = {}, []
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            item_id = f"{row['set']}|{row['anchor']}|{row['other']}"
            evidence = "\n".join(f"{k}. {e.strip()}" for k, e in enumerate(row["evidence"].split(" || "), 1))
            items[item_id] = {"anchor": row["anchor"], "other": row["other"], "evidence": evidence}
            anchors.append(jp.Anchor(item_id, RAIL_OWNER_LABELS[row["owner_label"]], "owner"))
    return items, anchors


class Paced:
    """A judge called at most once per interval_s: Gemini's free tier allows 5 requests a minute per model."""

    def __init__(self, judge, interval_s):
        self.judge, self.interval_s, self.last = judge, interval_s, 0.0
        self.name, self.priced = judge.name, judge.priced

    def complete(self, prompt):
        time.sleep(max(0.0, self.last + self.interval_s - time.monotonic()))
        self.last = time.monotonic()
        return self.judge.complete(prompt)


def judges():
    if not OPENAI_API_KEY or not GEMINI_API_KEY:
        raise SystemExit("the panel needs both judges: OPENAI_API_KEY and GEMINI_API_KEY")
    return [OpenAICompatProvider(OPENAI_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL),
            Paced(GeminiProvider(GEMINI_MODEL, GEMINI_API_KEY), GEMINI_FREE_TIER_INTERVAL_S)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--task", required=True, choices=sorted(jp.TASKS))
    parser.add_argument("--calibrate", action="store_true", help="judge the anchor rows and print the agreement")
    args = parser.parse_args()
    if not args.calibrate:
        raise SystemExit("only --calibrate exists for this task: a scored run needs the task's items")
    task = jp.TASKS[args.task]

    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    usage = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())

    cache_path = os.path.join(ROOT, "reports", "judge_panel", f"{task.name}_cache.jsonl")
    cache = {}
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                cache[(row["judge"], row["key"])] = row["reply"]
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)

    def remember(judge, key, reply):
        with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"judge": judge, "key": key, "reply": reply}, ensure_ascii=False) + "\n")

    guide = open(os.path.join(ROOT, task.guide), encoding="utf-8").read()
    panel = jp.Panel(task, judges(), usage.increment_api_call_count, guide, cache, remember)
    items, anchors = rail_anchors(ANCHORS[task.name])
    verdicts, unjudged, stopped = {}, [], None
    for item_id, item in items.items():
        if panel.spent >= CALIBRATE_MAX_USD:
            stopped = f"spend cap ${CALIBRATE_MAX_USD:.2f}"
            break
        try:
            verdicts[item_id] = panel.judge(item, key=item_id)
        except jp.NoAnswer as e:
            print(e, file=sys.stderr)
            unjudged.append(item_id)
        except ProviderQuotaExhausted as e:
            stopped = f"quota ({e.quota})"
            break

    owner = {a.item_id: a.label for a in anchors}
    for item_id, verdict in verdicts.items():
        mark = "  " if verdict.label == owner[item_id] else "!="
        print(f"{mark} {item_id:<45} owner {owner[item_id]:<6} panel {verdict.label:<6} {verdict.reason}")
    cal = jp.calibrate(task, verdicts, anchors)
    tag = f" {jp.DELEGATE_TAG}" if cal.delegate_only else ""
    names = ", ".join(j.name for j in panel.judges)
    print(f"{task.name}: panel ({names}) agreement {cal.agreement:.3f} on {cal.n} of {len(anchors)} owner rows, "
          f"Cohen's kappa {jp.kappa_text(cal.kappa)}; spend ${panel.spent:.4f} (eval:<model>) + "
          f"{panel.unpriced_calls} unpriced calls{tag}")
    if stopped or unjudged:
        print(f"incomplete: {len(verdicts)} of {len(items)} rows judged ({len(unjudged)} without an answer"
              f"{', stopped: ' + stopped if stopped else ''}); a rerun resumes from {cache_path}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
