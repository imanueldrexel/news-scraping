"""SYS-260 (#550) AC4, the entity timeline's ship bar: SYS-252's arm formed cold with the production code,
200 non-singleton moments graded by the frozen `moment_case_guide.md` panel (strict AND of its two judges, every
member shown).

    venv\\Scripts\\python.exe scripts/experiments/timeline_r11_ship_bar.py --gate

Formation is the night's code, not a research copy: `syndication.collapse` (MinHash), `event_atoms.build_atoms` at
`timeline_build.MOMENT_ATOM_CUT`, `timeline_build._judged_moments` (the top-k tree over the components) and
`event_judge.PairJudge` (occurrence pair judge `card_pair_prompt` / `card_v1`) -- cold (an isolated pair cache for
the held-out gate draw), its usage logged as `eval:<model>`.

Exit 0 only when complete (no early judge stop, all 200 sampled moments graded), the strict-AND pure rate's one-sided
Wilson 95% lower bound is >= SHIP_LB (0.80), and cumulative spend is <= MAX_USD ($1.50). Read-only on prod tables;
usage `eval:` only. Writes reports/timeline_eval/r11_ship_bar_gate.json.

Legacy `--dev-b` mode (pre-amendment dev B run, r11_ship_bar_dev_b.json) is retained for reference.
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
from datetime import datetime, timezone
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
GATE_SEED = 20261209
SAMPLE = 200
SHIP_LB = 0.80
DEV_B_MAX_USD = 1.00
DEV_B_JUDGE_CAP_USD = 0.90      # the pair judge's share on dev B
MAX_USD = 1.50
JUDGE_CAP_USD = 1.35            # cold DeepSeek formation share; reserves >= $0.15 for the 200-moment case panel
PANEL_WORKERS = 8
REPORT = "r11_ship_bar_dev_b.json"
REPORT_GATE = "r11_ship_bar_gate.json"
CASE_GUIDE_PATH = "data/timeline_eval/moment_case_guide.md"
CASE_GUIDE_SHA256 = "d18d8db81b11836484db2779c28b3b9b94ae71ad49d03e18db4ca0a9ad546624"
GATE_ENTITIES = os.path.join(te.OUT_DIR, "gate_entities.json")
GATE_VEC_CACHE = os.path.join(te.OUT_DIR, "vec_e5_large_gate.npz")
GATE_SNAPSHOT = os.path.join(te.OUT_DIR, "r11_gate_snapshot.json")
GATE_PAIR_CACHE = os.path.join(te.OUT_DIR, "r11_gate_pair_cache.jsonl")
GATE_PANEL_CACHE = os.path.join(te.OUT_DIR, "r11_gate_panel_cache.jsonl")
GATE_SPEND = os.path.join(te.OUT_DIR, "r11_gate_spend.jsonl")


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


def _run_gate(prepare_only: bool = False) -> int:
    import timeline_r16_glm_pair_judge as r16
    import timeline_r20_case_unit as r20

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from sqlalchemy import text
    from newscrawler.core import event_atoms, event_judge, event_moments, judge_panel as jp, syndication, timeline_build
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )

    guide_abs = os.path.join(te.ROOT, CASE_GUIDE_PATH)
    if not os.path.exists(guide_abs):
        raise SystemExit(f"SYS-260 AC4: missing frozen case guide at {guide_abs}")
    guide_bytes = open(guide_abs, "rb").read()
    guide_sha256 = hashlib.sha256(guide_bytes).hexdigest()
    if guide_sha256 != CASE_GUIDE_SHA256:
        raise SystemExit(f"SYS-260 AC4: {CASE_GUIDE_PATH} sha256 {guide_sha256} != expected {CASE_GUIDE_SHA256}")
    guide_text = guide_bytes.decode("utf-8")

    if not os.path.exists(GATE_ENTITIES):
        raise SystemExit(f"SYS-260 AC4: missing held-out draw at {GATE_ENTITIES}")
    gate_bytes = open(GATE_ENTITIES, "rb").read()
    gate_sha256 = hashlib.sha256(gate_bytes).hexdigest()
    entities = json.loads(gate_bytes.decode("utf-8"))["entities"]
    gate_ids = {e["entity_id"] for e in entities}

    dev_a_ids = {e["entity_id"] for e in te.dev_entities()}
    if not os.path.exists(r10.DEV_B_ENTITIES):
        raise SystemExit(f"SYS-260 AC4: missing dev B draw at {r10.DEV_B_ENTITIES}")
    dev_b_ids = {e["entity_id"] for e in json.load(open(r10.DEV_B_ENTITIES, encoding="utf-8"))["entities"]}
    overlap_a = sorted(gate_ids & dev_a_ids)
    overlap_b = sorted(gate_ids & dev_b_ids)
    if overlap_a or overlap_b:
        print(f"SYS-260 AC4: gate draw overlaps dev A {overlap_a} or dev B {overlap_b}; refusing to run",
              file=sys.stderr, flush=True)
        return 2

    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    if not prepare_only and not api_key:
        raise SystemExit("SYS-260 AC4 needs OPENAI_API_KEY (SumoPod)")
    base_url = os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL
    ds_model = os.environ.get("OPENAI_MODEL") or OPENAI_MODEL
    glm_model = te.panel_script().GLM_JUDGE

    os.makedirs(te.OUT_DIR, exist_ok=True)
    with te.exclusive_run("timeline_r11_gate", te.OUT_DIR):
        encoder = json.load(open(r5g.R3_REPORT, encoding="utf-8"))["encoder"]
        vecs: Dict[int, Sequence[float]] = {}
        for cache in (r3.load_vec_cache(encoder), r10._load_vec_file(r10.DEV_B_VEC_CACHE),
                      r10._load_vec_file(GATE_VEC_CACHE)):
            vecs.update(cache)

        def encode(rows):
            model, prefix = r3._load_encoder(encoder)
            saved = r10._load_vec_file(GATE_VEC_CACHE)
            out = {}
            for start in range(0, len(rows), 512):
                part = rows[start:start + 512]
                enc = model.encode([f"{prefix}{r.title}. {r.lead}" for r in part], batch_size=32,
                                   normalize_embeddings=True, show_progress_bar=False)
                batch = {r.sitemap_id: np.asarray(v, dtype=np.float32) for r, v in zip(part, enc)}
                out.update(batch)
                saved.update(batch)
                ids = np.asarray(sorted(saved), dtype=np.int64)
                np.savez(GATE_VEC_CACHE + ".tmp.npz", ids=ids,
                         vecs=np.asarray([saved[int(i)] for i in ids], dtype=np.float32))
                os.replace(GATE_VEC_CACHE + ".tmp.npz", GATE_VEC_CACHE)
                print(f"  encoded {encoder}: {start + len(part)}/{len(rows)}", flush=True)
            return out

        db = te.client()
        if not os.path.exists(GATE_SNAPSHOT):
            print(f"loading held-out gate draw {GATE_ENTITIES} (sha256 {gate_sha256[:12]}...)...", flush=True)
            l1_ids = set(te.l1_vectors())
            rows_by_entity, rows_by_id_full = {}, {}
            with db.get_session() as session:
                session.execute(text("SET TRANSACTION READ ONLY"))
                for e in entities:
                    erows = [r for r in te.load_rows(session, e["entity_id"]) if r.sitemap_id in l1_ids]
                    rows_by_entity[e["entity_id"]] = (e, erows)
                    for r in erows:
                        rows_by_id_full[r.sitemap_id] = r
            event_types: Dict[int, str] = {}
            sids_all = sorted(rows_by_id_full)
            if sids_all:
                with db.get_session() as session:
                    session.execute(text("SET TRANSACTION READ ONLY"))
                    for sid, et in session.execute(
                            text("SELECT sitemap_id, min(event_type) FROM entity_mentions "
                                 "WHERE sitemap_id = ANY(:ids) GROUP BY sitemap_id"), {"ids": sids_all}):
                        if et is not None:
                            event_types[int(sid)] = et
            rows = event_atoms.filter_evorg2(
                sorted(rows_by_id_full.values(), key=lambda r: (r.published_at, r.sitemap_id)), event_types
            )
            groups = syndication.collapse([te.syndication_article(r) for r in rows],
                                          rule=timeline_build.SYNDICATION_RULE)
            canon = [rows_by_id_full[g.canonical.sitemap_id] for g in groups]
            need = [r for r in canon if r.sitemap_id not in vecs]
            if need:
                vecs.update(encode(need))
            keep = {r.sitemap_id for r in canon}
            entity_of: Dict[int, List[int]] = {}
            for eid, (_, erows) in rows_by_entity.items():
                for r in erows:
                    if r.sitemap_id in keep:
                        entity_of.setdefault(r.sitemap_id, []).append(eid)
            names = {e["entity_id"]: e["name"] for e in entities}
            snap = {
                "taken": datetime.now(timezone.utc).isoformat(),
                "gate_entities_sha256": gate_sha256,
                "central_rows": len(rows_by_id_full),
                "after_evorg2": len(rows),
                "groups": len(groups),
                "names": {str(k): v for k, v in names.items()},
                "entity_of": {str(k): v for k, v in entity_of.items()},
                "canon": [r16._row_json(r) for r in canon],
            }
            with open(GATE_SNAPSHOT + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                json.dump(snap, f, ensure_ascii=False)
            os.replace(GATE_SNAPSHOT + ".tmp", GATE_SNAPSHOT)
        else:
            snap = json.load(open(GATE_SNAPSHOT, encoding="utf-8"))
            canon = [r16._row(d) for d in snap["canon"]]
            entity_of = {int(k): v for k, v in snap["entity_of"].items()}
            names = {int(k): v for k, v in snap["names"].items()}
            missing = [r for r in canon if r.sitemap_id not in vecs]
            if missing:
                vecs.update(encode(missing))

        rows_by_id = {r.sitemap_id: r for r in canon}
        atoms = event_atoms.build_atoms(
            [te.card_article(r) for r in canon], [vecs[r.sitemap_id] for r in canon],
            timeline_build.MOMENT_ATOM_CUT, timeline_build.CORPUS_TARGET,
        )

        if prepare_only:
            comps = event_moments.components(atoms)
            multi = [c for c in comps if len(c) > 1]
            raw_edges = sum(len(event_moments.proposal_edges(event_moments._order(c))) for c in multi)
            max_comp = max((len(c) for c in comps), default=0)
            est_edge_usd = raw_edges * 0.42 * 0.00013
            est_atom_usd = len(atoms) * 0.85 * 0.00013
            print(f"PREPARE-ONLY ($0 spent): central_rows={snap['central_rows']}, after_evorg2={snap['after_evorg2']}, "
                  f"groups={snap['groups']}, atoms={len(atoms)}, multi_components={len(multi)}, "
                  f"max_component={max_comp}, raw_proposal_edges={raw_edges}", flush=True)
            print(f"  off-peak estimate: ~${est_edge_usd:.2f} (42% of edges) .. ~${est_atom_usd:.2f} (0.85 calls/atom)",
                  flush=True)
            return 0

        ledger = r16.Ledger(GATE_SPEND)
        start_spend = ledger.total()
        usage_ds = SQLAlchemyKnowledgeDataSource(db)
        usage_lock = threading.Lock()

        def eval_usage_judge(model_key: str, inp: int, out: int, usd: float) -> None:
            if not model_key.startswith("eval:"):
                raise ValueError(f"SYS-260 AC4: refusing non-eval usage key {model_key!r}")
            with usage_lock:
                usage_ds.increment_api_call_count(model_key, inp, out, usd)
                ledger.add("judge", model_key, usd)

        raw_judge_provider = OpenAICompatProvider(
            ds_model, api_key, base_url, timeout_s=120,
            max_tokens=event_judge.MAX_OUTPUT_TOKENS, reasoning_effort="none",
        )
        judge_store = r16.FileStore(GATE_PAIR_CACHE)
        judge = event_judge.PairJudge(
            r20.Patient(raw_judge_provider), judge_store, eval_usage_judge,
            cap=JUDGE_CAP_USD, spent=ledger.total("judge"), usage_prefix="eval:",
        )

        print(f"gate: {snap['central_rows']} central rows, {snap['after_evorg2']} after evorg2, "
              f"{snap['groups']} copy groups, {len(atoms)} atoms; forming moments "
              f"(judge cap ${JUDGE_CAP_USD:.2f}, spent so far ${ledger.total('judge'):.4f})...", flush=True)
        run = timeline_build._judged_moments(atoms, judge)
        total_judge_calls = len(judge_store.rows)
        print(f"  {len(run.moments)} moments, {total_judge_calls} cached pairs ({judge.calls} new calls), "
              f"judge ${ledger.total('judge'):.4f}" + (f"; STOPPED: {run.stopped}" if run.stopped else ""), flush=True)

        non_singleton = []
        for m in run.moments:
            sids = sorted({a.sitemap_id for atom in m for a in atom.articles})
            if len(sids) >= 2:
                non_singleton.append((_sid_key(sids), sids, m))
        non_singleton.sort(key=lambda x: x[0])
        sample = random.Random(GATE_SEED).sample(non_singleton, min(SAMPLE, len(non_singleton)))

        guide_prefix = f"case:{guide_sha256[:12]}|"
        items = {}
        for key, sids, _ in sample:
            arts = sorted((rows_by_id[s] for s in sids), key=lambda r: (r.published_at, r.sitemap_id))
            items[f"{guide_prefix}full|{key}"] = {
                "entity": _moment_entity(sids, entity_of, names),
                "members": [te.panel_article(r) for r in arts],
            }

        panel_cache: dict = {}
        if os.path.exists(GATE_PANEL_CACHE):
            c_rows, torn = te.read_jsonl(GATE_PANEL_CACHE)
            te.warn_torn(GATE_PANEL_CACHE, torn)
            for row in c_rows:
                panel_cache[(row["judge"], row["key"])] = row["reply"]
        cache_write_lock = threading.Lock()

        def remember(jname: str, key: str, reply: str) -> None:
            with cache_write_lock:
                with open(GATE_PANEL_CACHE, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps({"judge": jname, "key": key, "reply": reply}, ensure_ascii=False) + "\n")

        guard = r20.BudgetGuard(ledger, MAX_USD)
        case_task = jp.Task("moment_case", ("pure", "mixed"), "mixed", CASE_GUIDE_PATH, r20._case_moment_prompt)
        panel_judges = [
            r20.Patient(OpenAICompatProvider(ds_model, api_key, base_url, timeout_s=120, max_tokens=1000,
                                             reasoning_effort="none")),
            r20.Patient(OpenAICompatProvider(glm_model, api_key, base_url, timeout_s=120, max_tokens=1000,
                                             reasoning_effort="low")),
        ]
        panel = r20.GuardedPanel(case_task, panel_judges, usage_ds, guard, "panel", guide_text, panel_cache, remember)

        print(f"grading {len(sample)} of {len(non_singleton)} non-singleton moments with {CASE_GUIDE_PATH} "
              f"(every member shown, seed {GATE_SEED})...", flush=True)
        verdicts, unjudged, panel_stopped = r20._judge_all_parallel(panel, items, workers=PANEL_WORKERS)

        graded = []
        for key, sids, _ in sample:
            pkey = f"{guide_prefix}full|{key}"
            v = verdicts.get(pkey)
            if v is None:
                continue
            per_judge = {
                j.name: (jp.parse_answer(case_task, panel.cache.get((j.name, pkey))) or "unparseable")
                for j in panel.judges
            }
            graded.append({
                "key": key,
                "n": len(sids),
                "sids": list(sids),
                "entity": items[pkey]["entity"],
                "verdict": v.label,
                "reason": v.reason,
                "judges": per_judge,
            })

        pure = sum(g["verdict"] == "pure" for g in graded)
        n = len(graded)
        lb = r5g.wilson_lower(pure, n) if n else 0.0
        judge_rates = {j.name: (sum(g["judges"].get(j.name) == "pure" for g in graded) / n if n else 0.0)
                       for j in panel.judges}
        by_size = {}
        for lo, hi, lbl in ((2, 2, "2"), (3, 4, "3-4"), (5, 9, "5-9"), (10, 10 ** 6, "10+")):
            sub = [g for g in graded if lo <= g["n"] <= hi]
            by_size[lbl] = [sum(g["verdict"] == "pure" for g in sub), len(sub)]

        total_spend = ledger.total()
        session_spend = total_spend - start_spend
        judge_usd = ledger.total("judge")
        panel_usd = ledger.total("panel")

        incomplete = [f"judge stopped: {run.stopped}"] if run.stopped else []
        if len(sample) < SAMPLE:
            incomplete.append(f"only {len(sample)} non-singleton moments (need {SAMPLE})")
        if n < len(sample):
            incomplete.append(f"only {n} of {len(sample)} sampled moments graded")
        if panel_stopped:
            incomplete.append(f"panel stopped: {panel_stopped}")
        incomplete += [f"unjudged: {u}" for u in unjudged]
        passed = not incomplete and lb >= SHIP_LB and total_spend <= MAX_USD

        report = {
            "draw": "gate_entities",
            "gate_entities_sha256": gate_sha256,
            "seed": GATE_SEED,
            "guide": CASE_GUIDE_PATH,
            "guide_sha256": guide_sha256,
            "arm": "central_anchor_c000 (production code, occurrence pair judge)",
            "atoms": len(atoms),
            "moments": len(run.moments),
            "non_singleton": len(non_singleton),
            "judge_calls": total_judge_calls,
            "session_judge_calls": judge.calls,
            "judge_usd": round(judge_usd, 6),
            "panel_usd": round(panel_usd, 6),
            "spend_usd": round(total_spend, 6),
            "session_spend_usd": round(session_spend, 6),
            "graded": n,
            "pure": pure,
            "wilson_lb": round(lb, 4),
            "judge_pure_rates": judge_rates,
            "by_size": by_size,
            "bar": SHIP_LB,
            "max_usd": MAX_USD,
            "incomplete": incomplete,
            "passed": passed,
            "moments_graded": graded,
        }
        path = te.write_report(REPORT_GATE, report)
        print(f"draw gate_entities sha256 {gate_sha256}; guide {CASE_GUIDE_PATH} sha256 {guide_sha256}", flush=True)
        print(f"strict-AND pure {pure}/{n}, one-sided Wilson 95% LB {lb:.4f} (bar {SHIP_LB:.2f})", flush=True)
        for name, rate in judge_rates.items():
            print(f"  {name}: pure rate {rate:.3f}", flush=True)
        print(f"  by size [pure, n]: {by_size}", flush=True)
        print(f"spend ${total_spend:.4f} of <= ${MAX_USD:.2f} (judge ${judge_usd:.4f}, panel ${panel_usd:.4f}, "
              f"session ${session_spend:.4f}); usage eval: only; wrote {path}", flush=True)
        for line in incomplete:
            print(f"INCOMPLETE {line}", flush=True)
        print("PASS" if passed else "FAIL", flush=True)
        return 0 if passed else 1


def _run_dev_b() -> int:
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
    judge = event_judge.PairJudge(provider, event_judge.MemoryStore(), eval_usage, cap=DEV_B_JUDGE_CAP_USD,
                                  usage_prefix="eval:")

    # the night's formation over dev B's articles
    rows = event_atoms.filter_evorg2(sorted(rows_by_id.values(), key=lambda r: (r.published_at, r.sitemap_id)),
                                     event_types)
    groups = syndication.collapse([te.syndication_article(r) for r in rows], rule=timeline_build.SYNDICATION_RULE)
    canon = [rows_by_id[g.canonical.sitemap_id] for g in groups]
    atoms = event_atoms.build_atoms([te.card_article(r) for r in canon], [vecs[r.sitemap_id] for r in canon],
                                    timeline_build.MOMENT_ATOM_CUT, timeline_build.CORPUS_TARGET)
    print(f"dev B: {len(rows_by_id)} central rows, {len(rows)} after evorg2, {len(groups)} copy groups, "
          f"{len(atoms)} atoms; forming moments (judge cap ${DEV_B_JUDGE_CAP_USD:.2f})...", flush=True)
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

    tracker = r5s.SpendTracker(DEV_B_MAX_USD - judge.spent)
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
    passed = not incomplete and lb >= SHIP_LB and spend <= DEV_B_MAX_USD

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
    print(f"spend ${spend:.4f} of <= ${DEV_B_MAX_USD:.2f} (judge ${judge.spent:.4f}, panel ${tracker.spent:.4f}); "
          f"usage eval: only; wrote {path}", flush=True)
    for line in incomplete:
        print(f"INCOMPLETE {line}", flush=True)
    print("PASS" if passed else "FAIL", flush=True)
    return 0 if passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-260 AC4: the timeline ship bar.")
    parser.add_argument("--gate", action="store_true", help="Fresh held-out gate draw with frozen moment_case_guide.md")
    parser.add_argument("--prepare-only", action="store_true",
                        help="Build snapshot, encode vectors, and report atom/proposal counts at $0 without calling any LLM")
    parser.add_argument("--dev-b", action="store_true", help="Legacy dev B draw (pre-amendment)")
    args = parser.parse_args()
    if args.gate:
        return _run_gate(prepare_only=args.prepare_only)
    if args.dev_b:
        return _run_dev_b()
    raise SystemExit("pass --gate (or --dev-b for legacy)")


if __name__ == "__main__":
    sys.exit(main())
