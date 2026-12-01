"""SYS-260 (#550) AC4, the entity timeline's ship bar: SYS-252's arm formed cold on dev B with the production code,
200 non-singleton moments graded by the frozen `moment` panel (strict AND of its two judges).

    venv\\Scripts\\python.exe scripts/experiments/timeline_r11_ship_bar.py --dev-b

Formation is the night's code, not a research copy: `syndication.collapse` (MinHash), `event_atoms.build_atoms` at
`timeline_build.MOMENT_ATOM_CUT`, `timeline_build._judged_moments` (the top-k tree over the components) and
`event_judge.PairJudge` -- cold (an in-memory verdict cache), its usage logged as `eval:<model>`. Corpus-level, as
the night: the union of dev B's central articles (SYS-257's draw, SYS-258's loader) is formed once, and a moment is
graded under the dev B entity central to most of its articles.

Exit 0 only when every sampled moment was graded, the judge was not stopped, the strict-AND pure rate's one-sided
Wilson 95% lower bound is >= SHIP_LB and spend is <= MAX_USD. Read-only on prod tables; usage `eval:` only. Writes
reports/timeline_eval/r11_ship_bar_dev_b.json.
"""
import argparse
import hashlib
import json
import os
import random
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Sequence

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402
import timeline_r4_judge as r4  # noqa: E402
import timeline_r5_gates as r5g  # noqa: E402
import timeline_r5_search as r5s  # noqa: E402
import timeline_r10_frames_v2 as r10  # noqa: E402

SEED = 20261202
SAMPLE = 200
SHIP_LB = 0.80
MAX_USD = 1.00
JUDGE_CAP_USD = 0.90            # the pair judge's share: ~6.3k cold calls at $0.0001 (dev A's 0.78 calls/atom);
                                # the panel graded 187 moments for $0.027 on the first run (2026-11-30)
PANEL_WORKERS = 8
REPORT = "r11_ship_bar_dev_b.json"


def _sid_key(sids: Sequence[int]) -> str:
    return "sys260|" + hashlib.sha1(",".join(map(str, sorted(sids))).encode()).hexdigest()[:16]


def _moment_entity(sids: Sequence[int], entity_of: Dict[int, List[int]], names: Dict[int, str]) -> str:
    """The dev B entity central to most of the moment's articles (the lowest id on a tie)."""
    counts = Counter(e for sid in sids for e in entity_of.get(sid, ()))
    best = min(counts, key=lambda e: (-counts[e], e))
    return names[best]


def _judge_label(raw) -> str:
    try:
        return (json.loads(raw).get("label") or "").strip().lower()
    except (TypeError, ValueError, AttributeError):
        return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-260 AC4: the timeline ship bar on dev B.")
    parser.add_argument("--dev-b", action="store_true", help="SYS-257's dev B draw (the only draw this bar reads)")
    args = parser.parse_args()
    if not args.dev_b:
        raise SystemExit("pass --dev-b")

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from newscrawler.core import event_atoms, event_judge, judge_panel as jp, syndication, timeline_build
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )

    if not os.path.exists(r10.DEV_B_ENTITIES):
        raise SystemExit(f"no dev B draw at {r10.DEV_B_ENTITIES} (SYS-257)")
    entities = json.load(open(r10.DEV_B_ENTITIES, encoding="utf-8"))["entities"]
    names = {e["entity_id"]: e["name"] for e in entities}

    encoder = json.load(open(r5g.R3_REPORT, encoding="utf-8"))["encoder"]
    vecs: Dict[int, Sequence[float]] = {}
    for cache in (r3.load_vec_cache(encoder), r10._load_vec_file(r10.DEV_B_VEC_CACHE)):
        vecs.update(cache)

    def encode(rows):
        model, prefix = r3._load_encoder(encoder)
        out = {}
        for start in range(0, len(rows), 512):
            part = rows[start:start + 512]
            enc = model.encode([f"{prefix}{r.title}. {r.lead}" for r in part], batch_size=32,
                               normalize_embeddings=True, show_progress_bar=False)
            out.update({r.sitemap_id: np.asarray(v, dtype=np.float32) for r, v in zip(part, enc)})
            print(f"  encoded {encoder}: {start + len(part)}/{len(rows)}", flush=True)
        saved = {**r10._load_vec_file(r10.DEV_B_VEC_CACHE), **out}
        ids = np.asarray(sorted(saved), dtype=np.int64)
        np.savez(r10.DEV_B_VEC_CACHE + ".tmp.npz", ids=ids,
                 vecs=np.asarray([saved[int(i)] for i in ids], dtype=np.float32))
        os.replace(r10.DEV_B_VEC_CACHE + ".tmp.npz", r10.DEV_B_VEC_CACHE)
        return out

    db = te.client()
    print("loading dev B (central rows with an L1 vector, as SYS-258)...", flush=True)
    rows_by_entity, rows_by_id, event_types = r10.load_dev_b_dataset(db, entities, set(te.l1_vectors()), vecs, encode)
    entity_of: Dict[int, List[int]] = {}
    for eid, (_, rows) in rows_by_entity.items():
        for r in rows:
            entity_of.setdefault(r.sitemap_id, []).append(eid)

    usage_ds = SQLAlchemyKnowledgeDataSource(db)
    usage_lock = threading.Lock()

    def eval_usage(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-260 AC4: refusing non-eval usage key {model_key!r}")
        with usage_lock:
            usage_ds.increment_api_call_count(model_key, inp, out, usd)

    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    if not api_key:
        raise SystemExit("SYS-260 AC4 needs OPENAI_API_KEY (SumoPod)")
    provider = OpenAICompatProvider(os.environ.get("OPENAI_MODEL") or OPENAI_MODEL, api_key,
                                    os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL, timeout_s=30,
                                    max_tokens=event_judge.MAX_OUTPUT_TOKENS, reasoning_effort="none")
    judge = event_judge.PairJudge(provider, event_judge.MemoryStore(), eval_usage, cap=JUDGE_CAP_USD,
                                  usage_prefix="eval:")

    # the night's formation over dev B's articles
    rows = event_atoms.filter_evorg2(sorted(rows_by_id.values(), key=lambda r: (r.published_at, r.sitemap_id)),
                                     event_types)
    groups = syndication.collapse([te.syndication_article(r) for r in rows], rule=timeline_build.SYNDICATION_RULE)
    canon = [rows_by_id[g.canonical.sitemap_id] for g in groups]
    atoms = event_atoms.build_atoms([te.card_article(r) for r in canon], [vecs[r.sitemap_id] for r in canon],
                                    timeline_build.MOMENT_ATOM_CUT, timeline_build.CORPUS_TARGET)
    print(f"dev B: {len(rows_by_id)} central rows, {len(rows)} after evorg2, {len(groups)} copy groups, "
          f"{len(atoms)} atoms; forming moments (judge cap ${JUDGE_CAP_USD:.2f})...", flush=True)
    run = timeline_build._judged_moments(atoms, judge)
    print(f"  {len(run.moments)} moments, {judge.calls} judge calls, ${judge.spent:.4f}"
          + (f"; STOPPED: {run.stopped}" if run.stopped else ""), flush=True)

    non_singleton = []
    for m in run.moments:
        sids = sorted({a.sitemap_id for atom in m for a in atom.articles})
        if len(sids) >= 2:
            non_singleton.append((_sid_key(sids), sids, m))
    non_singleton.sort(key=lambda x: x[0])
    sample = random.Random(SEED).sample(non_singleton, min(SAMPLE, len(non_singleton)))

    tracker = r5s.SpendTracker(MAX_USD - judge.spent)
    m_raw, _ = te.panel(jp.MOMENT, db)
    panel = r5s._BudgetPanel(m_raw, tracker)
    unjudged: List[str] = []

    def grade(item):
        key, sids, moment = item
        try:
            verdict = panel.judge(r4._moment_item(_moment_entity(sids, entity_of, names), moment, rows_by_id), key=key)
        except Exception as e:  # noqa: BLE001 -- an ungraded moment makes the run incomplete, never a pass
            unjudged.append(f"{key}: {type(e).__name__}: {e}"[:200])
            return None
        per_judge = {j.name: _judge_label(panel.cache.get((j.name, key))) for j in panel.judges}
        return {"key": key, "sids": sids, "verdict": verdict.label, "reason": verdict.reason, "judges": per_judge}

    print(f"grading {len(sample)} of {len(non_singleton)} non-singleton moments (seed {SEED})...", flush=True)
    with ThreadPoolExecutor(max_workers=PANEL_WORKERS) as pool:
        graded = [g for g in pool.map(grade, sample) if g is not None]

    pure = sum(g["verdict"] == "pure" for g in graded)
    n = len(graded)
    lb = r5g.wilson_lower(pure, n)
    judge_rates = {j.name: (sum(g["judges"].get(j.name) == "pure" for g in graded) / n if n else 0.0)
                   for j in panel.judges}
    spend = judge.spent + tracker.spent
    incomplete = [f"judge stopped: {run.stopped}"] if run.stopped else []
    if len(sample) < SAMPLE:
        incomplete.append(f"only {len(sample)} non-singleton moments (need {SAMPLE})")
    incomplete += unjudged
    passed = not incomplete and lb >= SHIP_LB and spend <= MAX_USD

    report = {"draw": "dev_b", "seed": SEED, "arm": "central_anchor_c000 (production code)",
              "atoms": len(atoms), "moments": len(run.moments), "non_singleton": len(non_singleton),
              "judge_calls": judge.calls, "judge_usd": round(judge.spent, 6), "panel_usd": round(tracker.spent, 6),
              "spend_usd": round(spend, 6), "graded": n, "pure": pure, "wilson_lb": round(lb, 4),
              "judge_pure_rates": judge_rates, "bar": SHIP_LB, "incomplete": incomplete, "passed": passed,
              "moments_graded": graded}
    path = te.write_report(REPORT, report)
    print(f"strict-AND pure {pure}/{n}, one-sided Wilson 95% LB {lb:.4f} (bar {SHIP_LB:.2f})", flush=True)
    for name, rate in judge_rates.items():
        print(f"  {name}: pure rate {rate:.3f}", flush=True)
    print(f"spend ${spend:.4f} of <= ${MAX_USD:.2f} (judge ${judge.spent:.4f}, panel ${tracker.spent:.4f}); "
          f"usage eval: only; wrote {path}", flush=True)
    for line in incomplete:
        print(f"INCOMPLETE {line}", flush=True)
    print("PASS" if passed else "FAIL", flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
