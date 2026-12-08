"""SYS-266 (#558): SYS-252's arm with a hard cap on the articles of a moment, formed cold on dev B with the production
code, graded by the frozen `moment` panel (strict AND of its two judges).

    venv\\Scripts\\python.exe scripts/experiments/timeline_r12_size_cap.py --dev-b

SYS-260's AC4 failed at 161/200 pure (LB 0.755) and purity fell with moment size (EXPERIMENTS 2026-12-01). Here the
same formation as `timeline_r11_ship_bar.py` (syndication.collapse, event_atoms.build_atoms at MOMENT_ATOM_CUT,
`timeline_build._judged_moments`, `event_judge.PairJudge`) runs once per cap with `max_articles=cap`: a merge that
would leave a moment of more than `cap` canonical articles is not proposed or asked. Caps 4 (primary, 200 graded
moments, gates the exit), 3 and 6 (sensitivity, 100 graded each, never gate it), seed 20261203.

The three arms share one verdict cache (a pair's key is its two branch cards, so the pairs below the cap are asked
once), kept in reports/timeline_eval/r12_pair_cache.jsonl with every call's dollars in r12_spend.jsonl: a rerun after
a dropped connection resumes without paying twice, and the $1.00 is counted over every run of this script.

Exit 0 only when no judge was stopped (`incomplete` empty), the cap-4 strict-AND pure rate's one-sided Wilson 95%
lower bound is >= SHIP_LB, no graded cap-4 moment has more than 4 articles and total spend is <= MAX_USD. Read-only
on prod tables; usage `eval:` only. Writes reports/timeline_eval/r12_size_cap_dev_b.json.
"""
import argparse
import json
import os
import random
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Sequence

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402
import timeline_r4_judge as r4  # noqa: E402
import timeline_r5_gates as r5g  # noqa: E402
import timeline_r5_search as r5s  # noqa: E402
import timeline_r10_frames_v2 as r10  # noqa: E402
import timeline_r11_ship_bar as r11  # noqa: E402

SEED = 20261203
PRIMARY = 4
ARMS = ((4, 200), (3, 100), (6, 100))      # (cap, moments graded), in the order they are formed and graded
SHIP_LB = 0.80
MAX_USD = 1.00
JUDGE_CAP_USD = 0.85            # the pair judge's share of MAX_USD over every run; the panel needs ~$0.10 for 400 grades
PANEL_WORKERS = 8
REPORT = "r12_size_cap_dev_b.json"
PAIR_CACHE = "r12_pair_cache.jsonl"
SPEND_LEDGER = "r12_spend.jsonl"


class Ledger:
    """Every call's dollars, one jsonl line each, so the cap holds across reruns."""

    def __init__(self, path: str):
        self.path, self.lock = path, threading.Lock()
        self.rows: List[dict] = []
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.rows = [json.loads(line) for line in f if line.strip()]

    def add(self, kind: str, model: str, usd: float) -> None:
        row = {"kind": kind, "model": model, "usd": float(usd)}
        with self.lock:
            self.rows.append(row)
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(row) + "\n")

    def total(self, kind: Optional[str] = None) -> float:
        with self.lock:
            return sum(r["usd"] for r in self.rows if kind is None or r["kind"] == kind)


class FileStore:
    """`event_judge.MemoryStore` that survives the process: verdicts keyed by the pair's key, one jsonl line each."""

    def __init__(self, path: str):
        self.path, self.lock = path, threading.Lock()
        self.rows: Dict[tuple, str] = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        row = json.loads(line)
                        self.rows[tuple(row["key"])] = row["verdict"]

    def get(self, key) -> Optional[str]:
        with self.lock:
            return self.rows.get(tuple(key))

    def put(self, key, verdict: str, model: str) -> None:
        with self.lock:
            self.rows[tuple(key)] = verdict
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"key": list(key), "verdict": verdict, "model": model}) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-266: a hard cap on a moment's articles, dev B.")
    parser.add_argument("--dev-b", action="store_true", help="SYS-257's dev B draw (the only draw this reads)")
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

    os.makedirs(te.OUT_DIR, exist_ok=True)
    ledger = Ledger(os.path.join(te.OUT_DIR, SPEND_LEDGER))
    store = FileStore(os.path.join(te.OUT_DIR, PAIR_CACHE))
    print(f"resuming with {len(store.rows)} cached pair verdicts, ${ledger.total():.4f} already spent", flush=True)

    usage_ds = SQLAlchemyKnowledgeDataSource(db)
    usage_lock = threading.Lock()

    def eval_usage(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-266: refusing non-eval usage key {model_key!r}")
        ledger.add("judge", model_key, usd)
        with usage_lock:
            usage_ds.increment_api_call_count(model_key, inp, out, usd)

    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    if not api_key:
        raise SystemExit("SYS-266 needs OPENAI_API_KEY (SumoPod)")
    provider = OpenAICompatProvider(os.environ.get("OPENAI_MODEL") or OPENAI_MODEL, api_key,
                                    os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL, timeout_s=30,
                                    max_tokens=event_judge.MAX_OUTPUT_TOKENS, reasoning_effort="none")
    judge = event_judge.PairJudge(provider, store, eval_usage, cap=JUDGE_CAP_USD, spent=ledger.total("judge"),
                                  usage_prefix="eval:")

    # the night's formation over dev B's articles, as SYS-260's AC4
    rows = event_atoms.filter_evorg2(sorted(rows_by_id.values(), key=lambda r: (r.published_at, r.sitemap_id)),
                                     event_types)
    groups = syndication.collapse([te.syndication_article(r) for r in rows], rule=timeline_build.SYNDICATION_RULE)
    canon = [rows_by_id[g.canonical.sitemap_id] for g in groups]
    members_of = {g.canonical.sitemap_id: [a.sitemap_id for a in g.members] for g in groups}
    atoms = event_atoms.build_atoms([te.card_article(r) for r in canon], [vecs[r.sitemap_id] for r in canon],
                                    timeline_build.MOMENT_ATOM_CUT, timeline_build.CORPUS_TARGET)
    print(f"dev B: {len(rows_by_id)} central rows, {len(rows)} after evorg2, {len(groups)} copy groups, "
          f"{len(atoms)} atoms (largest atom {max(len(a.articles) for a in atoms)} articles)", flush=True)

    incomplete: List[str] = []
    arms: Dict[int, dict] = {}
    for cap, _ in ARMS:
        calls0, spent0 = judge.calls, judge.spent
        print(f"cap {cap}: forming moments (judge ${judge.spent:.4f} of ${JUDGE_CAP_USD:.2f})...", flush=True)
        run = timeline_build._judged_moments(atoms, judge, max_articles=cap)
        non_singleton = []
        for m in run.moments:
            sids = sorted({a.sitemap_id for atom in m for a in atom.articles})
            if len(sids) >= 2:
                non_singleton.append((r11._sid_key(sids), sids, m))
        non_singleton.sort(key=lambda x: x[0])
        in_multi = {s for _, sids, _ in non_singleton for sid in sids for s in members_of[sid]}
        arms[cap] = {
            "cap": cap, "atoms": len(atoms), "moments": len(run.moments), "non_singleton": len(non_singleton),
            "judgments_asked": sum(not j.verdict.startswith("veto:") for j in run.judgments),
            "judge_calls": judge.calls - calls0, "judge_usd": round(judge.spent - spent0, 6),
            "share_central": round(len(in_multi) / len(rows_by_id), 4),
            "largest_moment": max(len({a.sitemap_id for atom in m for a in atom.articles}) for m in run.moments),
            "stopped": run.stopped, "_non_singleton": non_singleton,
        }
        a = arms[cap]
        print(f"  {a['moments']} moments, {a['non_singleton']} non-singleton, largest {a['largest_moment']}, "
              f"{a['judgments_asked']} judgments, {a['judge_calls']} new calls, ${a['judge_usd']:.4f}, "
              f"{a['share_central']:.1%} of central articles in a non-singleton moment"
              + (f"; STOPPED: {run.stopped}" if run.stopped else ""), flush=True)
        if run.stopped:
            incomplete.append(f"cap {cap}: judge stopped: {run.stopped}")

    m_raw, _ = te.panel(jp.MOMENT, db)
    orig_log = m_raw.log_usage

    def panel_log(model_key: str, inp: int, out: int, usd: float) -> None:
        ledger.add("panel", model_key, usd)
        orig_log(model_key, inp, out, usd)

    m_raw.log_usage = panel_log
    tracker = r5s.SpendTracker(max(0.0, MAX_USD - ledger.total()))
    panel = r5s._BudgetPanel(m_raw, tracker)
    unjudged: Dict[int, List[str]] = {cap: [] for cap, _ in ARMS}

    def grade_arm(cap: int, want: int) -> None:
        a = arms[cap]
        if a["stopped"]:
            return                                  # a stopped formation leaves the big components split: no grade
        non_singleton = a.pop("_non_singleton")
        sample = random.Random(SEED).sample(non_singleton, min(want, len(non_singleton)))

        def grade(item):
            key, sids, moment = item
            try:
                verdict = panel.judge(r4._moment_item(r11._moment_entity(sids, entity_of, names), moment, rows_by_id),
                                      key=key)
            except Exception as e:  # noqa: BLE001 -- an ungraded moment makes the run incomplete, never a pass
                unjudged[cap].append(f"{key}: {type(e).__name__}: {e}"[:200])
                return None
            per_judge = {j.name: r11._judge_label(panel.cache.get((j.name, key))) for j in panel.judges}
            return {"key": key, "sids": sids, "verdict": verdict.label, "reason": verdict.reason, "judges": per_judge}

        print(f"cap {cap}: grading {len(sample)} of {len(non_singleton)} non-singleton moments (seed {SEED})...",
              flush=True)
        with ThreadPoolExecutor(max_workers=PANEL_WORKERS) as pool:
            graded = [g for g in pool.map(grade, sample) if g is not None]
        n = len(graded)
        pure = sum(g["verdict"] == "pure" for g in graded)
        a.update({
            "sampled": len(sample), "graded": n, "pure": pure, "wilson_lb": round(r5g.wilson_lower(pure, n), 4),
            "judge_pure_rates": {j.name: (sum(g["judges"].get(j.name) == "pure" for g in graded) / n if n else 0.0)
                                 for j in panel.judges},
            "largest_graded": max((len(g["sids"]) for g in graded), default=0), "moments_graded": graded,
        })
        if len(sample) < want:
            (incomplete if cap == PRIMARY else []).append(f"cap {cap}: only {len(sample)} non-singleton moments "
                                                          f"(need {want})")
        print(f"  cap {cap}: strict-AND pure {pure}/{n}, one-sided Wilson 95% LB {a['wilson_lb']:.4f}"
              f"{'' if cap == PRIMARY else ' (sensitivity, not gating)'}", flush=True)
        for name, rate in a["judge_pure_rates"].items():
            print(f"    {name}: pure rate {rate:.3f}", flush=True)

    for cap, want in ARMS:
        grade_arm(cap, want)
    incomplete += unjudged[PRIMARY]

    spend = ledger.total()
    primary = arms[PRIMARY]
    ok_cap = primary.get("largest_graded", 0) <= PRIMARY
    if not ok_cap:
        incomplete.append(f"a graded cap-{PRIMARY} moment has {primary['largest_graded']} articles")
    passed = (not incomplete and "wilson_lb" in primary and primary["wilson_lb"] >= SHIP_LB and spend <= MAX_USD)
    report = {"draw": "dev_b", "seed": SEED, "primary_cap": PRIMARY, "bar": SHIP_LB,
              "arms": {str(cap): a for cap, a in arms.items()},
              "spend_usd": round(spend, 6), "judge_usd": round(ledger.total("judge"), 6),
              "panel_usd": round(ledger.total("panel"), 6), "unjudged_sensitivity":
              {str(c): u for c, u in unjudged.items() if c != PRIMARY and u},
              "incomplete": incomplete, "passed": passed}
    for a in report["arms"].values():
        a.pop("_non_singleton", None)
    path = te.write_report(REPORT, report)
    print(f"spend ${spend:.4f} of <= ${MAX_USD:.2f} over every run (judge ${ledger.total('judge'):.4f}, "
          f"panel ${ledger.total('panel'):.4f}); usage eval: only; wrote {path}", flush=True)
    for line in incomplete:
        print(f"INCOMPLETE {line}", flush=True)
    print("PASS" if passed else "FAIL", flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
