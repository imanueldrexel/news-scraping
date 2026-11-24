"""QA of OPS-56 AC2: re-ask the three items whose GLM reply was cut on 2026-11-23, as a rerun with those three
cache rows removed would, without writing the real cache (the rows are dropped from an in-memory copy only).
Spend is logged to api_usage_log like any panel call. Usage: python ops56_fresh_rerun.py [--trials N]"""
import argparse
import importlib.util
import json
import os
import sys

from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core import judge_panel as jp  # noqa: E402

CUT_KEYS = ["ho3|Bank Negara Indonesia|Grha BNI", "ho4|Agus Gumiwang Kartasasmita|PT Ferron Par Pharmaceuticals",
            "ho3|Soekarno|Abadi Soesman"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--control", action="store_true", help="re-ask three items whose GLM reply was never cut")
    args = parser.parse_args()
    global CUT_KEYS
    if args.control:
        CUT_KEYS = ["ho5|Gaikindo|Jongkie Sugiarto", "ho4|PT Solusi Sinergi Digital Tbk|Surge"]
    spec = importlib.util.spec_from_file_location("judge_panel_script", os.path.join(ROOT, "scripts", "judge_panel.py"))
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    usage = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())

    base = {}
    with open(os.path.join(ROOT, "reports", "judge_panel", "rail_cache.jsonl"), encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            base[(row["judge"], row["key"])] = row["reply"]
    empty = [k for k, v in base.items() if not (v or "").strip()]
    print(f"cache rows {len(base)}, empty replies {len(empty)}")
    items, _ = script.rail_anchors(script.ANCHORS["rail"])
    guide = open(os.path.join(ROOT, jp.RAIL.guide), encoding="utf-8").read()
    cut = total = 0
    spent = 0.0
    for trial in range(1, args.trials + 1):
        cache = {k: v for k, v in base.items() if not (k[0] == script.GLM_JUDGE and k[1] in CUT_KEYS)}
        panel = jp.Panel(jp.RAIL, script.judges(), usage.increment_api_call_count, guide, cache, None)
        for key in CUT_KEYS:
            total += 1
            try:
                v = panel.judge(items[key], key=key)
                print(f"trial {trial} {key}: judged {v.label}")
            except jp.NoAnswer as e:
                cut += "cut at max_tokens" in str(e)
                print(f"trial {trial} {key}: NoAnswer: {e}")
        spent += panel.spent
    print(f"cut {cut} of {total} GLM calls; spend ${spent:.4f}")
    return 1 if cut else 0


if __name__ == "__main__":
    sys.exit(main())
