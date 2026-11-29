"""SYS-258 (#546): ADR-036 E1b -- the frame rule v2 on a fresh dev draw (dev B, SYS-257).

SYS-255 (E1) killed the v1 rule: exact slot equality and "any pair splits" frame-split 74 of 87 pure moments. v2 makes
the slots comparable -- the actor is an entity id picked from the article's own candidates (plus the branch as
stated), a date conflict has a tolerance and a validity window, an action conflict is between classes
{statement, act, figures} -- and tries two moment rules side by side: `any` (one conflicting pair splits) and
`consensus` (one member in conflict with more than half of the others splits).

SYS-254's winner arm is formed cold on dev B (its entities are disjoint from dev A's), 200 non-singleton moments are
sampled (seed 20261201) and labelled by the frozen `moment` panel, and every sampled article gets a v2 frame. Per
arm: KEEP when the one-sided Wilson 95% lower bound of the mixed moments frame-split is >= 0.50 and the upper bound
of the pure ones is <= 0.20, else KILL. The same rules on dev A's 100 moments (SYS-255's) are printed, not gated.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r10_frames_v2.py --dev-b

Read-only on prod tables (`SET TRANSACTION READ ONLY`); spend logged only as `eval:<model>` and capped at MAX_USD
($1.50). Writes only reports/timeline_eval/r10_frames_v2_dev_b.json and r10_*_cache files / the dev B vector cache;
reads, never writes, SYS-241/249/252/254/255/256's reports and caches. Exits 1 when the arm, the sample or any
article's frame is missing, and 2 when dev B shares an entity with dev A.
"""
import argparse
import json
import os
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402
import timeline_r5_gates as r5g  # noqa: E402
import timeline_r5_search as r5s  # noqa: E402
import timeline_r6_search as r6  # noqa: E402
import timeline_r7_search as r7  # noqa: E402
import timeline_r8_frames as r8  # noqa: E402

SEED = 20261201
MAX_USD = 1.50
PURITY_SAMPLE = 200
KEEP_MIXED_LOWER = 0.50     # per arm: mixed moments frame-split, one-sided Wilson 95% lower bound
KEEP_PURE_UPPER = 0.20      # per arm: pure moments frame-split, one-sided Wilson 95% upper bound
WINNER_ARM = r8.WINNER_ARM
ARMS = ("any", "consensus")
REPORT = "r10_frames_v2_dev_b.json"
FRAME_CACHE = "r10_frames_v2_cache.jsonl"
PAIR_CACHE = "r10_pair_cache.jsonl"
DEV_B_ENTITIES = os.path.join(te.OUT_DIR, "dev_b_entities.json")
DEV_B_VEC_CACHE = os.path.join(te.OUT_DIR, "vec_e5_large_dev_b.npz")
DEV_A_REPORT = os.path.join(te.OUT_DIR, r8.FRAME_REPORT)
FRAME_ATTEMPTS = r8.FRAME_ATTEMPTS
FRAME_EST_USD = r8.FRAME_EST_USD
FRAME_MAX_TOKENS = r8.FRAME_MAX_TOKENS
BODY_CHARS = r8.BODY_CHARS

ACTIONS = r8.ACTIONS
DATE_KINDS = r8.DATE_KINDS
FrameRefused = r8.FrameRefused
load_rows_by_ids = r7.load_rows_by_ids
ACTION_CLASS = {
    **{a: "statement" for a in ("announce", "state", "respond", "warn", "propose")},
    **{a: "act" for a in ("decide", "meet", "visit", "arrest", "charge", "rule", "appoint", "launch")},
    "report_figures": "figures",
}
OCCURRED_MIN_GAP_DAYS = 2
WINDOW_BEFORE_DAYS, WINDOW_AFTER_DAYS = 60, 120
FIELDS_V2 = ("actor_id", "actor_branch", "action", "event_date", "date_kind", "key_numbers", "is_roundup")


# ---------------------------------------------------------------------------------------------- the frame

class FrameV2(NamedTuple):
    actor_id: Optional[int]
    actor_branch: Optional[str]
    action: str
    event_date: Optional[str]
    date_kind: Optional[str]
    key_numbers: list
    is_roundup: bool


def parse_frame_v2(reply: str, published_at: datetime, candidate_ids: Sequence[int]) -> FrameV2:
    """The model's JSON reply as a FrameV2, or FrameRefused naming the first bad slot. `actor_id` must be one of the
    article's candidate entity ids or null; the other slots are SYS-255's checks, run by `r8.parse_frame`."""
    try:
        d = json.loads(reply)
    except (TypeError, ValueError):
        raise FrameRefused("not_json: the reply is not JSON")
    if not isinstance(d, dict):
        raise FrameRefused("not_json: the reply is not a JSON object")
    for field in FIELDS_V2:
        if field not in d:
            raise FrameRefused(f"missing_field:{field}")
    actor_id, branch = d["actor_id"], d["actor_branch"]
    if actor_id is not None and (isinstance(actor_id, bool) or actor_id not in candidate_ids):
        raise FrameRefused(f"actor_id: {actor_id!r} is not one of the article's candidate ids {list(candidate_ids)}")
    if branch is not None and not (isinstance(branch, str) and branch.strip()):
        raise FrameRefused(f"actor_branch: {branch!r} is neither a name nor null")
    v1 = r8.parse_frame(json.dumps({**d, "actor": None}), published_at)      # date, kind, action, numbers, roundup
    return FrameV2(actor_id, branch.strip() if branch else None, v1.action, v1.event_date, v1.date_kind,
                   v1.key_numbers, v1.is_roundup)


def frame_prompt_v2(row, candidates: Dict[int, str]) -> str:
    pub = r8._publication_date(row.published_at)
    listed = "\n".join(f"  {eid}: {name}" for eid, name in sorted(candidates.items())) or "  (none)"
    return (
        "Extract the event frame of this Indonesian news article: the ONE real-world occurrence its headline "
        "reports.\n"
        f"Published: {pub.isoformat()} ({r8.WEEKDAYS[pub.weekday()]}). Resolve every relative date ('kemarin', "
        "'Senin', 'pekan depan') against this publication date.\n\n"
        f"Headline: {row.title}\n"
        f"Text: {' '.join((row.body or '').split())[:BODY_CHARS]}\n\n"
        f"Entities the article mentions (id: name):\n{listed}\n\n"
        "Answer JSON only with exactly these keys:\n"
        '- "actor_id": the id, from the list above, of who does the act; null if none of them does.\n'
        '- "actor_branch": the office, branch or region of the actor as the article states it '
        "(e.g. 'Sulawesi Barat'); null if none.\n"
        f'- "action": what the actor does, one of {list(ACTIONS)}.\n'
        '- "event_date": the ISO date (YYYY-MM-DD) the article gives this occurrence; null if it states none.\n'
        f'- "date_kind": {list(DATE_KINDS)} -- whether that date is when it happened, will happen, a deadline or a '
        "target; null with a null date.\n"
        '- "key_numbers": [[value, unit, measure], ...] the figures that define this occurrence; value a number, '
        "unit and measure short lowercase Indonesian words (e.g. [300, \"rupiah\", \"dividen per saham\"]); [] if none.\n"
        '- "is_roundup": true if the article lists several unrelated stories.'
    )


# ---------------------------------------------------------------------------------------------- the conflict rule

def _in_window(when: str, published: date) -> bool:
    gap = (date.fromisoformat(when) - published).days
    return -WINDOW_BEFORE_DAYS <= gap <= WINDOW_AFTER_DAYS


def frame_conflict_v2(a: FrameV2, b: FrameV2, published_a: date, published_b: date) -> Optional[str]:
    """The first of conflicting_event_date, conflicting_number, different_actor, different_action that two frames
    show, else None. A slot missing on either side never conflicts (a date outside its article's window is
    missing), and a roundup states no single event."""
    if a.is_roundup or b.is_roundup:
        return None
    if (a.event_date and b.event_date and a.date_kind and a.date_kind == b.date_kind
            and _in_window(a.event_date, published_a) and _in_window(b.event_date, published_b)):
        gap = abs((date.fromisoformat(a.event_date) - date.fromisoformat(b.event_date)).days)
        if gap >= (OCCURRED_MIN_GAP_DAYS if a.date_kind == "occurred" else 1):
            return "conflicting_event_date"
    na, nb = r8._number_values(a), r8._number_values(b)       # key_numbers is shared with v1's Frame
    if any(na[k].isdisjoint(nb[k]) for k in na.keys() & nb.keys()):
        return "conflicting_number"
    if a.actor_id is not None and b.actor_id is not None:
        if a.actor_id != b.actor_id:
            return "different_actor"
        if a.actor_branch and b.actor_branch and r8._tokens(a.actor_branch).isdisjoint(r8._tokens(b.actor_branch)):
            return "different_actor"
    ca, cb = ACTION_CLASS.get(a.action), ACTION_CLASS.get(b.action)
    if ca and cb and ca != cb:
        return "different_action"
    return None


Member = Tuple[FrameV2, date]       # a moment member: its frame and its article's publication date


def moment_split_any(members: Sequence[Member]) -> Optional[str]:
    """The reason a moment is frame-split under the any-pair rule: the first conflicting pair's, else None."""
    for i, (fa, pa) in enumerate(members):
        for fb, pb in members[i + 1:]:
            reason = frame_conflict_v2(fa, fb, pa, pb)
            if reason:
                return reason
    return None


def moment_split_consensus(members: Sequence[Member]) -> Optional[str]:
    """The reason of the first member found in conflict with more than half of the others (a 2-member moment: its
    pair), else None."""
    for i, (fa, pa) in enumerate(members):
        reasons = [frame_conflict_v2(fa, fb, pa, pb) for j, (fb, pb) in enumerate(members) if j != i]
        reasons = [r for r in reasons if r]
        if 2 * len(reasons) > len(members) - 1:
            return Counter(reasons).most_common(1)[0][0]
    return None


MOMENT_RULES = {"any": moment_split_any, "consensus": moment_split_consensus}


def decide_arm(mixed_split: int, mixed_n: int, pure_split: int, pure_n: int) -> str:
    """KEEP when the mixed lower bound is >= KEEP_MIXED_LOWER and the pure upper bound <= KEEP_PURE_UPPER."""
    from newscrawler.core import judge_panel as jp
    lower = (1.0 - jp.wilson_upper(mixed_n - mixed_split, mixed_n)) if mixed_n else 0.0
    upper = jp.wilson_upper(pure_split, pure_n) if pure_n else 1.0
    return "KEEP" if lower >= KEEP_MIXED_LOWER and upper <= KEEP_PURE_UPPER else "KILL"


# ---------------------------------------------------------------------------------------------- the run

def _arm_report(moments: Sequence[dict], frames: Dict[int, FrameV2], rows_by_id: dict) -> Dict[str, dict]:
    """Per arm: the split counts by panel label, their reasons and Wilson bounds. `moments`: {"panel", "sids"}."""
    from newscrawler.core import judge_panel as jp
    out = {}
    for name, rule in MOMENT_RULES.items():
        n = {"mixed": 0, "pure": 0}
        by_reason = {"mixed": Counter(), "pure": Counter()}
        for m in moments:
            members = [(frames[s], r8._publication_date(rows_by_id[s].published_at)) for s in m["sids"] if s in frames]
            label = "pure" if m["panel"] == "pure" else "mixed"
            n[label] += 1
            reason = rule(members)
            if reason:
                by_reason[label][reason] += 1
        ms, ps = sum(by_reason["mixed"].values()), sum(by_reason["pure"].values())
        out[name] = {
            "mixed_n": n["mixed"], "mixed_split": ms, "mixed_split_by_reason": dict(by_reason["mixed"]),
            "mixed_lower": (1.0 - jp.wilson_upper(n["mixed"] - ms, n["mixed"])) if n["mixed"] else 0.0,
            "pure_n": n["pure"], "pure_split": ps, "pure_split_by_reason": dict(by_reason["pure"]),
            "pure_upper": jp.wilson_upper(ps, n["pure"]) if n["pure"] else 1.0,
            "decision": decide_arm(ms, n["mixed"], ps, n["pure"]),
        }
    return out


def run_frames_v2(rows_by_entity: dict, rows_by_id: dict, event_types: dict, vecs: dict, *, out_dir: str,
                  make_pair_judge: Callable, make_panels: Callable, frame_fn: Callable, log_usage: Callable,
                  dev_a: Optional[dict] = None, dev_a_entity_ids: Sequence[int] = (), max_usd: float = MAX_USD,
                  purity_sample: int = PURITY_SAMPLE, seed: int = SEED) -> dict:
    """Form SYS-254's winner arm on dev B, frame the articles of its purity sample (and dev A's moments, report only)
    and count the frame-split moments per rule. `dev_a`: {"moments": [{"panel", "sids", ...}], "rows_by_id": {...}}.
    `frame_fn(tracker, row, log_usage) -> (FrameV2 | None, refusal reason | None, attempts)`."""
    overlap = sorted(set(rows_by_entity) & set(dev_a_entity_ids))
    if overlap:
        print(f"SYS-258: dev B shares entities {overlap} with dev A; nothing was run", flush=True)
        return {"overlap": overlap, "decision": "OVERLAP", "incomplete": [f"dev B shares entities with dev A: {overlap}"]}

    log_usage = r6.eval_usage(log_usage)
    tracker = r5s.SpendTracker(max_usd=max_usd)
    m_panel = r6._UnjudgedOnError(make_panels(tracker, log_usage)[0])
    summary, _, extra = r7._evaluate_arm(WINNER_ARM, rows_by_entity, rows_by_id, event_types, vecs, make_pair_judge,
                                         m_panel, tracker, log_usage, seed, purity_sample, pair_cap_limit=None)
    incomplete: List[str] = []
    if summary["merge_stopped_components"]:
        incomplete.append(f"arm {WINNER_ARM['name']}: {summary['merge_stopped_components']} component(s) stopped, "
                          f"{summary['merge_proposals_unjudged']} merge proposals unjudged "
                          f"{summary['merge_stop_reasons']}")
    if summary["purity_unjudged"] or summary["purity_stopped"]:
        incomplete.append(f"purity: {summary['purity_unjudged']} unjudged, stopped={summary['purity_stopped']}")

    sample, verdicts = extra["pur_sample"], extra["pur_verdicts"]
    if len(sample) < purity_sample:
        incomplete.append(f"sample: only {len(sample)} non-singleton moments exist, {purity_sample} were asked for")
    keyed = [(r5s._moment_key("r5s_pur", m["entity_id"], m["sids"]), m, arts) for m, arts in sample]
    dev_b_moments = [{"key": k, "entity_name": m["entity_name"], "n_articles": len(arts), "sids": m["sids"],
                      "panel": "pure" if verdicts[k].label == "pure" else "mixed"}
                     for k, m, arts in keyed if k in verdicts]
    articles = {r.sitemap_id: r for _, _, arts in keyed for r in arts}
    all_rows = dict(rows_by_id)
    if dev_a:
        missing = sorted({s for m in dev_a["moments"] for s in m["sids"]} - set(dev_a["rows_by_id"]))
        if missing:
            incomplete.append(f"dev A: {len(missing)} article(s) not found: sitemap_id {missing}")
        for m in dev_a["moments"]:
            articles.update({s: dev_a["rows_by_id"][s] for s in m["sids"] if s in dev_a["rows_by_id"]})
        all_rows.update(dev_a["rows_by_id"])

    frames: Dict[int, FrameV2] = {}
    unparsed: Dict[str, str] = {}
    attempts_total = refused_attempts = 0
    if not incomplete:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = {pool.submit(frame_fn, tracker, row, log_usage): sid for sid, row in sorted(articles.items())}
            for done, fut in enumerate(as_completed(futs), 1):
                sid = futs[fut]
                frame, reason, attempts = fut.result()
                attempts_total += attempts
                refused_attempts += attempts - (1 if frame is not None else 0)
                if frame is None:
                    unparsed[str(sid)] = reason or "no frame"
                else:
                    frames[sid] = frame
                if done % 100 == 0 or done == len(futs):
                    print(f"    frames {done}/{len(futs)} (spend=${tracker.spent:.4f})", flush=True)
        if unparsed:
            incomplete.append(f"frames: {len(unparsed)} of {len(articles)} article(s) without a parsed frame: "
                              f"sitemap_id {sorted(int(s) for s in unparsed)}")

    arms = _arm_report(dev_b_moments, frames, all_rows)
    dev_a_report = None
    if dev_a:
        a_moments = [m for m in dev_a["moments"] if all(s in frames for s in m["sids"])]
        dev_a_report = {"moments_n": len(a_moments), "arms": _arm_report(a_moments, frames, all_rows)}
    n_mixed = sum(m["panel"] == "mixed" for m in dev_b_moments)

    report = {
        "seed": seed, "max_usd": max_usd, "arm": WINNER_ARM["name"], "sample_n": len(sample),
        "mixed_n": n_mixed, "pure_n": len(dev_b_moments) - n_mixed,
        "bar": {"mixed_lower_min": KEEP_MIXED_LOWER, "pure_upper_max": KEEP_PURE_UPPER},
        "arms": arms, "dev_a": dev_a_report,
        "frames_total": len(articles), "frames_unparsed": unparsed,
        "frame_attempts": attempts_total, "frame_refused_attempts": refused_attempts,
        "frame_refusal_rate": (refused_attempts / attempts_total) if attempts_total else 0.0,
        "decision": "INCOMPLETE" if incomplete else "DECIDED", "incomplete": incomplete,
        "spend_usd": {"total": round(tracker.spent, 6), "moment_panel": round(m_panel.spent, 6)},
        "moments": [{**m, "frame_split": {n: MOMENT_RULES[n](
            [(frames[s], r8._publication_date(all_rows[s].published_at)) for s in m["sids"] if s in frames])
            for n in ARMS}} for m in dev_b_moments],
        "frames": {str(sid): f._asdict() for sid, f in sorted(frames.items())},
    }
    if incomplete:
        for a in arms.values():
            a["decision"] = "INCOMPLETE"
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, REPORT)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=str)
        f.write("\n")
    _print_report(report, out_path)
    return report


def exit_status(report: dict) -> int:
    return 2 if report.get("overlap") else (1 if report["incomplete"] else 0)


def _print_arms(arms: Dict[str, dict]) -> None:
    for name, a in arms.items():
        print(f"  {name:<9s} mixed frame-split {a['mixed_split']}/{a['mixed_n']} (Wilson lower {a['mixed_lower']:.3f}, "
              f"bar >= {KEEP_MIXED_LOWER:.2f}) by reason {a['mixed_split_by_reason']}", flush=True)
        print(f"  {'':<9s} pure frame-split  {a['pure_split']}/{a['pure_n']} (Wilson upper {a['pure_upper']:.3f}, "
              f"bar <= {KEEP_PURE_UPPER:.2f}) by reason {a['pure_split_by_reason']}", flush=True)


def _print_report(report: dict, out_path: str) -> None:
    print("\n=== SYS-258 E1b: FRAME RULE V2 ON DEV B ===", flush=True)
    print(f"arm {report['arm']}: {report['sample_n']} sampled moments "
          f"({report['mixed_n']} mixed, {report['pure_n']} pure by the panel)", flush=True)
    _print_arms(report["arms"])
    if report["dev_a"]:
        print(f"dev A (report only, {report['dev_a']['moments_n']} moments):", flush=True)
        _print_arms(report["dev_a"]["arms"])
    print(f"frame refusal rate: {report['frame_refusal_rate']:.3f} "
          f"({report['frame_refused_attempts']}/{report['frame_attempts']} attempts refused; "
          f"{len(report['frames_unparsed'])}/{report['frames_total']} articles without a frame)", flush=True)
    for stage in report["incomplete"]:
        print(f"INCOMPLETE {stage}", flush=True)
    print(f"spend: ${report['spend_usd']['total']:.4f} of <= ${report['max_usd']:.2f}; wrote {out_path}", flush=True)
    for name, a in report["arms"].items():
        print(f"arm {name}: {a['decision']}", flush=True)


# ---------------------------------------------------------------------------------------------- the dev B read

def load_dev_b_dataset(db, entities: Sequence[dict], l1_ids, vecs: Dict[int, Sequence[float]], encode: Callable):
    """Dev B's central rows (those with a stored L1 vector, as dev A's), their e5 vectors (`encode(rows)` fills the
    ones `vecs` lacks) and event types, every read inside a READ ONLY transaction."""
    from sqlalchemy import text
    rows_by_entity, rows_by_id = {}, {}
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for e in entities:
            rows = [r for r in te.load_rows(session, e["entity_id"]) if r.sitemap_id in l1_ids]
            rows_by_entity[e["entity_id"]] = (e, rows)
            for r in rows:
                rows_by_id[r.sitemap_id] = r
    need = [r for sid, r in sorted(rows_by_id.items()) if sid not in vecs]
    if need:
        vecs.update(encode(need))
    event_types: Dict[int, Optional[str]] = {}
    sids = sorted(rows_by_id)
    if sids:
        with db.get_session() as session:
            session.execute(text("SET TRANSACTION READ ONLY"))
            for sid, et in session.execute(
                    text("SELECT sitemap_id, min(event_type) FROM entity_mentions WHERE sitemap_id = ANY(:ids) "
                         "GROUP BY sitemap_id"), {"ids": sids}):
                event_types[int(sid)] = et
    rows_by_entity = {eid: (e, [r for r in rows if r.sitemap_id in vecs]) for eid, (e, rows) in rows_by_entity.items()}
    rows_by_id = {sid: r for sid, r in rows_by_id.items() if sid in vecs}
    return rows_by_entity, rows_by_id, event_types


# ---------------------------------------------------------------------------------------------- live CLI

def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-258: ADR-036 E1b, frame rule v2 on dev B.")
    parser.add_argument("--dev-b", action="store_true", help="Run on SYS-257's dev B draw (seed 20261201)")
    args = parser.parse_args()
    if not args.dev_b:
        raise SystemExit("pass --dev-b (the held-out gate run is out of scope for SYS-258)")

    import numpy as np
    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from newscrawler.core import event_moments as em, judge_panel as jp
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )

    if not os.path.exists(DEV_B_ENTITIES):
        raise SystemExit(f"no dev B draw at {DEV_B_ENTITIES}: run timeline_r0_draws.py --seed {SEED} (SYS-257)")
    dev_b_entities = json.load(open(DEV_B_ENTITIES, encoding="utf-8"))["entities"]
    dev_a_ids = {e["entity_id"] for e in te.dev_entities()}
    clash = sorted({e["entity_id"] for e in dev_b_entities} & dev_a_ids)
    if clash:
        print(f"SYS-258: dev B shares entities {clash} with dev A; nothing was run", flush=True)
        return 2

    encoder = json.load(open(r5g.R3_REPORT, encoding="utf-8"))["encoder"]
    vecs: Dict[int, Sequence[float]] = {}
    for cache in (r3.load_vec_cache(encoder), _load_vec_file(DEV_B_VEC_CACHE)):
        vecs.update(cache)
    l1_ids = set(te.l1_vectors())

    def encode(rows):
        model, prefix = r3._load_encoder(encoder)
        out: Dict[int, Sequence[float]] = {}
        for start in range(0, len(rows), 512):
            part = rows[start:start + 512]
            enc = model.encode([f"{prefix}{r.title}. {r.lead}" for r in part], batch_size=32,
                               normalize_embeddings=True, show_progress_bar=False)
            out.update({r.sitemap_id: np.asarray(v, dtype=np.float32) for r, v in zip(part, enc)})
            print(f"  encoded {encoder}: {start + len(part)}/{len(rows)}", flush=True)
        saved = {**_load_vec_file(DEV_B_VEC_CACHE), **out}
        os.makedirs(te.OUT_DIR, exist_ok=True)
        ids = np.asarray(sorted(saved), dtype=np.int64)
        np.savez(DEV_B_VEC_CACHE + ".tmp.npz", ids=ids, vecs=np.asarray([saved[int(i)] for i in ids], dtype=np.float32))
        os.replace(DEV_B_VEC_CACHE + ".tmp.npz", DEV_B_VEC_CACHE)
        return out

    db = te.client()
    rows_by_entity, rows_by_id, event_types = load_dev_b_dataset(db, dev_b_entities, l1_ids, vecs, encode)

    dev_a = None
    if os.path.exists(DEV_A_REPORT):
        a_moments = json.load(open(DEV_A_REPORT, encoding="utf-8"))["moments"]
        dev_a = {"moments": a_moments, "rows_by_id": load_rows_by_ids(db, sorted({s for m in a_moments for s in m["sids"]}))}

    usage_ds = SQLAlchemyKnowledgeDataSource(db)
    usage_lock = threading.Lock()

    def safe_log_usage(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-258: refusing non-eval usage key {model_key!r}")
        with usage_lock:
            usage_ds.increment_api_call_count(model_key, inp, out, usd)

    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    base_url = os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL
    model = os.environ.get("OPENAI_MODEL") or OPENAI_MODEL
    if not api_key:
        raise SystemExit("SYS-258 requires OPENAI_API_KEY for SumoPod")

    from newscrawler.core import event_card
    from timeline_r4_judge import CachedSingleJudge
    pair_provider = OpenAICompatProvider(model, api_key, base_url, timeout_s=30, max_tokens=200, reasoning_effort="none")
    pair_judge = CachedSingleJudge(pair_provider, safe_log_usage, os.path.join(te.OUT_DIR, PAIR_CACHE), MAX_USD)

    def make_pair_judge(tracker, _log_fn):
        served = {"usd": 0.0}

        def _ask(card_a, card_b) -> str:
            key = r8.pair_key(card_a, card_b)
            with pair_judge.lock:
                if key in pair_judge.cache:
                    return pair_judge.cache[key]["verdict"]
            if not tracker.try_reserve(0.0006):
                raise em.BudgetSpent(f"global cap ${tracker.max_usd:.2f}")
            actual = 0.0
            try:
                for attempt in range(r7.PAIR_RETRIES + 1):      # SumoPod drops connections under load
                    try:
                        rec = pair_judge.ask(key, r7.strict_card_pair_prompt(card_a, card_b))
                        break
                    except em.BudgetSpent:
                        raise
                    except Exception:
                        if attempt == r7.PAIR_RETRIES:
                            raise
                        time.sleep(2.0 * 2 ** attempt)
                actual = float(rec.get("cost_usd", 0.0))
                served["usd"] += actual
                return rec["verdict"]
            finally:
                tracker.settle(0.0006, actual)
        return _ask, (lambda: pair_judge.spent), (lambda: served["usd"])

    frame_provider = OpenAICompatProvider(model, api_key, base_url, timeout_s=30, max_tokens=FRAME_MAX_TOKENS,
                                          reasoning_effort="none")
    cache_path = os.path.join(te.OUT_DIR, FRAME_CACHE)
    cache = r8._read_jsonl_by_key(cache_path)
    cache_lock = threading.Lock()

    def frame_fn(tracker, row, log_usage):
        candidates = dict(row.entities)
        key = f"r10_frame|{row.sitemap_id}"
        with cache_lock:
            rec = cache.get(key)
        if rec is not None:
            return parse_frame_v2(rec["reply"], row.published_at, list(candidates)), None, rec["attempts"]
        reason = "no attempt"
        for attempt in range(1, FRAME_ATTEMPTS + 1):
            if not tracker.try_reserve(FRAME_EST_USD):
                return None, "budget_spent", attempt - 1
            usd = 0.0
            try:
                reply = frame_provider.complete(frame_prompt_v2(row, candidates))
                usd = jp._cost(frame_provider.name, reply.input_tokens, reply.output_tokens)
                log_usage(f"eval:{frame_provider.name}", reply.input_tokens, reply.output_tokens, usd)
            except Exception as e:
                reason = f"error:{type(e).__name__}"
                time.sleep(2.0 * attempt)
                continue
            finally:
                tracker.settle(FRAME_EST_USD, usd)
            try:
                frame = parse_frame_v2(reply.text, row.published_at, list(candidates))
            except FrameRefused as e:
                reason = e.reason
                continue
            rec = {"key": key, "model": frame_provider.name, "reply": reply.text, "cost_usd": usd, "attempts": attempt}
            with cache_lock:
                cache[key] = rec
                with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            return frame, None, attempt
        return None, reason, FRAME_ATTEMPTS

    def make_panels(tracker, _log_fn):
        m_raw, _ = te.panel(jp.MOMENT, db)
        return (r5s._BudgetPanel(m_raw, tracker),)

    print(f"SYS-258 E1b: forming {WINNER_ARM['name']} cold on dev B ({len(rows_by_id)} articles), cap ${MAX_USD:.2f}...",
          flush=True)
    report = run_frames_v2(rows_by_entity, rows_by_id, event_types, vecs, out_dir=te.OUT_DIR,
                           make_pair_judge=make_pair_judge, make_panels=make_panels, frame_fn=frame_fn,
                           log_usage=safe_log_usage, dev_a=dev_a, dev_a_entity_ids=dev_a_ids)
    return exit_status(report)


def _load_vec_file(path: str) -> Dict[int, Sequence[float]]:
    import numpy as np
    if not os.path.exists(path):
        return {}
    data = np.load(path)
    return {int(i): v for i, v in zip(data["ids"], data["vecs"])}


if __name__ == "__main__":
    sys.exit(main())
