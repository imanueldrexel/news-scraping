"""SYS-241 (#521) AC2, ADR-036 R5 budget replay: judge one busy dev week once with no cap, then replay the cached
verdicts at $0.25, $0.50 and $1.00 a day, each with and without the SYS-239 fair share (0.15 vs 1.0), at $0 new spend.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r5_replay.py

Read-only on prod tables (`SET TRANSACTION READ ONLY`); spend logged only as `eval:<model>`, capped at MAX_USD.
Writes reports/timeline_eval/r5_replay.json.
"""
import json
import os
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402
import timeline_r4_judge as r4  # noqa: E402

MAX_USD = 0.80
CAPS = (0.25, 0.50, 1.00)
SHARES = (0.15, 1.0)
WEEK_START = datetime(2026, 11, 15, 0, 0, tzinfo=timezone(timedelta(hours=7)))
WEEK_DAYS = 7
R5_WEEK_CACHE = os.path.join(te.OUT_DIR, "r5_week_cache.jsonl")
R3_REPORT = os.path.join(te.OUT_DIR, "r3_atom_cut.json")
R4_REPORT = os.path.join(te.OUT_DIR, "r4_judge.json")


def replay_budget(proposals_by_day: Dict[str, Sequence], cached_verdicts: Dict[str, dict],
                  cap_per_day: float, share: float, entity_tiers: Dict[int, str]) -> dict:
    """Replay cached verdicts day-by-day through SYS-239's Scheduler at $0 actual new spend."""
    from newscrawler.core import timeline_budget as tb

    total_sim_spend = 0.0
    total_deferrals = 0
    total_drained = 0
    tail_queued = set()
    tail_judged = set()
    duplicates = 0
    unmerged_entities_by_tier = {"top": set(), "mid": set(), "tail": set()}

    for day in sorted(proposals_by_day):
        day_props = list(proposals_by_day[day])
        if not day_props:
            continue
        sched = tb.Scheduler(log_usage=lambda *a: None, cap=cap_per_day, share=share)

        def _replay_judge(proposal: tb.Proposal) -> tb.JudgeCall:
            rec = cached_verdicts[proposal.pair_id]
            return tb.JudgeCall(
                verdict=rec["verdict"],
                model=rec.get("model", "deepseek-v4-flash"),
                input_tokens=int(rec.get("input_tokens", 0)),
                output_tokens=int(rec.get("output_tokens", 0)),
                cost_usd=float(rec.get("cost_usd", 0.0)),
                cached=False,   # simulate real daily spend against cap_per_day
            )

        verdicts = sched.run_round(day_props, _replay_judge)
        rep = sched.report()
        total_sim_spend += rep.spend
        total_deferrals += rep.cap_deferrals_count
        total_drained += sched.drained
        tail_queued |= sched.tail_queued
        tail_judged |= sched.tail_judged

        for p in day_props:
            if p.pair_id not in verdicts and cached_verdicts[p.pair_id]["verdict"] == "same":
                duplicates += 1
                for ent in p.entities:
                    tier = entity_tiers.get(ent.entity_id)
                    if tier in unmerged_entities_by_tier:
                        unmerged_entities_by_tier[tier].add(ent.entity_id)

    return {
        "cap_per_day": cap_per_day,
        "share": share,
        "new_spend_usd": 0.0,
        "simulated_spend_usd": round(total_sim_spend, 6),
        "duplicates": duplicates,
        "unmerged_tail_by_tier": {t: len(s) for t, s in unmerged_entities_by_tier.items()},
        "cap_deferrals_count": total_deferrals,
        "tail_entity_coverage": len(tail_judged & tail_queued) / len(tail_queued) if tail_queued else None,
        "deferred_drain_ratio": total_drained / total_deferrals if total_deferrals else None,
    }


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from sqlalchemy import text
    from newscrawler.core import event_atoms, event_card, event_moments as em, syndication, timeline_budget as tb

    r3_rep = json.load(open(R3_REPORT, encoding="utf-8"))
    encoder, cut = r3_rep["encoder"], r3_rep["cut"]
    vecs = r3.load_vec_cache(encoder)
    if not vecs:
        raise SystemExit(f"no cached {encoder} vectors: run timeline_r3_atom_cut.py first")

    db = te.client()
    entities = te.dev_entities()
    entity_tiers = {e["entity_id"]: e["tier"] for e in entities}
    entity_types = {}
    rows_by_entity = {}
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for eid, etype in session.execute(text(
                "SELECT entity_id, entity_type FROM entities WHERE entity_id = ANY(:ids)"),
                {"ids": [e["entity_id"] for e in entities]}):
            entity_types[eid] = etype
        for e in entities:
            rows = [r for r in te.load_rows(session, e["entity_id"])
                    if r.sitemap_id in vecs and WEEK_START <= r.published_at < WEEK_START + timedelta(days=WEEK_DAYS)]
            rows_by_entity[e["entity_id"]] = (e, rows)

    judge = r4.build_single_judge(db, R5_WEEK_CACHE, MAX_USD)
    # Seed from R4's cache if present to avoid paying twice for identical branch comparisons
    if os.path.exists(r4.R4_CACHE):
        with open(r4.R4_CACHE, encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                judge.cache.setdefault(row["key"], row)

    proposals_by_day: Dict[str, List[tb.Proposal]] = defaultdict(list)
    cached_verdicts: Dict[str, dict] = {}
    multi_cards = truncated_cards = 0

    def _run_entity_week(eid):
        e, rows = rows_by_entity[eid]
        if not rows:
            return eid, [], {}, 0, 0
        groups = syndication.collapse([te.syndication_article(r) for r in rows], rule="minhash")
        canon_ids = {g.canonical.sitemap_id for g in groups}
        crows = [r for r in rows if r.sitemap_id in canon_ids]
        atoms = event_atoms.build_atoms([te.card_article(r) for r in crows],
                                        [vecs[r.sitemap_id] for r in crows], cut, eid)
        if len(atoms) < 2:
            return eid, [], {}, 0, 0
        pe = tb.PairEntity(eid, entity_types.get(eid, "ORGANIZATION"), central=True, has_timeline=True,
                           prominence=float(e["mentions"]), mentions=int(e["mentions"]))
        e_props, e_verdicts = [], {}
        mc = tc = 0

        def _uncapped_judge(card_a, card_b) -> str:
            nonlocal mc, tc
            for c in (card_a, card_b):
                if c.atom_count >= 2:
                    mc += 1
                    tc += bool(c.card_truncation)
            ka = f"{card_a.span}|{card_a.atom_count}|{card_a.headline[:60]}"
            kb = f"{card_b.span}|{card_b.atom_count}|{card_b.headline[:60]}"
            pair_id = f"r4_form|branch|ab|{ka}||{kb}"
            rec = judge.ask(pair_id, r4.card_pair_prompt(card_a, card_b))
            day = max(card_a.span.split("..")[-1], card_b.span.split("..")[-1])
            sal_a = float(card_a.atom_count) * (1.0 + pe.mentions / 1000.0)
            sal_b = float(card_b.atom_count) * (1.0 + pe.mentions / 1000.0)
            uid = f"{eid}|{pair_id}"
            if uid not in e_verdicts:
                e_verdicts[uid] = rec
                e_props.append((day, tb.Proposal(uid, sal_a, sal_b, [pe])))
            return rec["verdict"]

        r4.form_moments_gated(atoms, _uncapped_judge, eid, max_dist=r4.PROPOSAL_MAX_DIST)
        return eid, e_props, e_verdicts, mc, tc

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = sorted((f.result() for f in as_completed(
            [pool.submit(_run_entity_week, eid) for eid in sorted(rows_by_entity)])), key=lambda x: x[0])
    for _, e_props, e_verdicts, mc, tc in results:
        multi_cards += mc
        truncated_cards += tc
        cached_verdicts.update(e_verdicts)
        for day, prop in e_props:
            proposals_by_day[day].append(prop)

    trunc_rate = truncated_cards / multi_cards if multi_cards else 0.0
    print(f"R5 busy week ({WEEK_START.date()}..{(WEEK_START + timedelta(days=WEEK_DAYS - 1)).date()}): "
          f"{len(cached_verdicts)} unique proposals judged across {len(proposals_by_day)} days, "
          f"card_truncation_rate {trunc_rate:.3f} ({truncated_cards}/{multi_cards}), "
          f"initial spend ${judge.spent:.4f}", flush=True)

    replays = []
    spend_before = judge.spent
    for cap in CAPS:
        for share in SHARES:
            res = replay_budget(proposals_by_day, cached_verdicts, cap, share, entity_tiers)
            res["card_truncation_rate"] = trunc_rate
            replays.append(res)
            tag = f"fair({share:.2f})" if share < 1.0 else "no-share  "
            tc = "n/a" if res["tail_entity_coverage"] is None else f"{res['tail_entity_coverage']:.3f}"
            dr = "n/a" if res["deferred_drain_ratio"] is None else f"{res['deferred_drain_ratio']:.3f}"
            print(f"  cap ${cap:.2f}/day {tag}: sim_spend ${res['simulated_spend_usd']:.4f} "
                  f"(new ${res['new_spend_usd']:.4f}), duplicates {res['duplicates']}, "
                  f"unmerged_by_tier {res['unmerged_tail_by_tier']}, "
                  f"cap_deferrals {res['cap_deferrals_count']}, tail_cov {tc}, drain {dr}, "
                  f"card_trunc {trunc_rate:.3f}", flush=True)
    assert judge.spent == spend_before, "replay must incur $0 new spend"

    report = {
        "week_start": WEEK_START.date().isoformat(),
        "week_days": WEEK_DAYS,
        "proposals": len(cached_verdicts),
        "card_truncation_rate": trunc_rate,
        "initial_spend_usd": judge.spent,
        "replays": replays,
    }
    print(f"R5 replay spend ${judge.spent:.4f} (cap ${MAX_USD:.2f}); wrote {te.write_report('r5_replay.json', report)}",
          flush=True)
    return 0 if judge.spent <= MAX_USD else 1


if __name__ == "__main__":
    sys.exit(main())
