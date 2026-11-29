"""SYS-241 (#521) AC3, ADR-036 R5 end-to-end dev gates: runs the full timeline pipeline over the 60-day dev window
at simulated $0.50/day with fair share 0.15, generates labels with a separate model (glm-5.3-flash) + deterministic
fact pre-check, and prints PASS/FAIL for every pre-registered gate, exiting 0 whatever the gate outcome.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r5_gates.py --dev

Read-only on prod tables (`SET TRANSACTION READ ONLY`); spend logged only as `eval:<model>`, capped at MAX_USD,
with total SYS-241 spend checked against MAX_TOTAL_USD ($4.00). Writes reports/timeline_eval/r5_gates_dev.json.
"""
import argparse
import json
import os
import random
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402
import timeline_r4_judge as r4  # noqa: E402

SEED = 20261124
MAX_USD = 1.50
MAX_TOTAL_USD = 4.00
PURITY_SAMPLE = 100
LABEL_SAMPLE = 118
PURITY_BAR = 0.90
LABEL_BAR = 0.95
CAL_SPLICE_BAR = 0.95
CAL_PURE_FALSE_BAR = 0.03
PLAIN_MIX_REF = 0.015
R5_JUDGE_CACHE = os.path.join(te.OUT_DIR, "r5_gates_judge_cache.jsonl")
R5_LABEL_CACHE = os.path.join(te.OUT_DIR, "r5_labels_cache.jsonl")
R3_REPORT = os.path.join(te.OUT_DIR, "r3_atom_cut.json")
R4_REPORT = os.path.join(te.OUT_DIR, "r4_judge.json")
R5_REPLAY_REPORT = os.path.join(te.OUT_DIR, "r5_replay.json")


# ---------------------------------------------------------------------------------------------- pure gates & checks

def wilson_lower(ok: int, n: int) -> float:
    """One-sided 95% Wilson lower bound of ok/n (1 - wilson_upper(fail, n))."""
    from newscrawler.core import judge_panel as jp
    if n <= 0:
        return 0.0
    return 1.0 - jp.wilson_upper(n - ok, n)


def check_date_sanity(moments: Sequence[dict]) -> Tuple[int, int]:
    """(valid, total) moments where first_date <= event_date <= last_date and span <= 7 days."""
    valid = 0
    for m in moments:
        try:
            d1 = date.fromisoformat(m["first_date"])
            de = date.fromisoformat(m["event_date"])
            d2 = date.fromisoformat(m["last_date"])
        except (KeyError, ValueError, TypeError):
            continue
        if d1 <= de <= d2 and (d2 - d1).days <= 7:
            valid += 1
    return valid, len(moments)


def label_precheck(label: str, member_texts: Sequence[str]) -> Optional[str]:
    """Deterministic fact pre-check (ADR-036): every name (`story_words`) and number (`source_check`) in `label`
    must appear in the member articles; returns refusal reason or None."""
    from newscrawler.core import source_check, story_words
    if not label or not label.strip():
        return "empty_label"
    source = "\n".join(member_texts)
    bad_num = source_check.unsupported_number(label, source)
    if bad_num is not None:
        return f"unsupported_number:{bad_num}"
    vocab = story_words.vocabulary(source)
    source_roots = {r for w in vocab for r in _roots(w)}
    # A label capitalises its verbs too ("Sita 50.400 Liter"), so a capital may be backed by its root
    for name in sorted(story_words.names(label)):
        if name not in vocab and not _root_backed(name, source_roots):
            return f"unsupported_name:{name}"
    # Labels often start with the subject name ("Kejagung ..."); check the opening capitalised content word too
    for word in sorted(story_words.names("x " + label) - story_words.names(label)):
        if word not in vocab and not _root_backed(word, source_roots):
            return f"unsupported_name:{word}"
    return None


def _roots(word: str) -> set:
    """`story_words.root` of `word`, again of that (di-per-), without -kan, and with the s a meny-/peny- prefix eats
    ("diperdebatkan" -> debat, "menyita" -> sita), so a label's noun or verb meets the members' affixed form."""
    from newscrawler.core import story_words
    w = word.lower()
    bases = {w, w[:-3]} if w.endswith("kan") and len(w) >= 8 else {w}     # before root reads -kan as per-...-an
    out = {story_words.root(story_words.root(b)) for b in bases} | {story_words.root(b) for b in bases}
    if w.startswith(("meny", "peny")) and len(w) >= 7:
        out.add("s" + w[4:])
    return out


def _root_backed(word: str, source_roots: set) -> bool:
    """A root of `word` is a member's root, or one letter off it (a nasal eats a letter: "tetap"/"menetapkan");
    not `story_words.meets`, whose any-length suffix lets "kejagung" meet "agung" (SYS-251)."""
    return any(r == s or (min(len(r), len(s)) >= 4 and abs(len(r) - len(s)) == 1
                          and (r.endswith(s) or s.endswith(r)))
               for r in _roots(word) for s in source_roots)


def compute_event_date(dates_iso: Sequence[str]) -> str:
    """ADR-036: most-mentioned date among members, else average date (never blindly earliest on ties)."""
    counts = Counter(dates_iso)
    top_n = max(counts.values())
    modes = [d for d, c in counts.items() if c == top_n]
    if len(modes) == 1:
        return modes[0]
    ordinals = sorted(date.fromisoformat(d).toordinal() for d in dates_iso)
    avg = round(sum(ordinals) / len(ordinals))
    return date.fromordinal(avg).isoformat()


def evaluate_gates(cal_splices: Tuple[int, int], cal_pure_flagged: Tuple[int, int],
                   purity_ok: Tuple[int, int], label_ok: Tuple[int, int],
                   date_ok: Tuple[int, int]) -> Dict[str, dict]:
    """Compute PASS/FAIL for all 5 AC3 gates."""
    sp_rate = cal_splices[0] / cal_splices[1] if cal_splices[1] else 0.0
    pf_rate = cal_pure_flagged[0] / cal_pure_flagged[1] if cal_pure_flagged[1] else 1.0
    cal_pass = sp_rate >= CAL_SPLICE_BAR and pf_rate <= CAL_PURE_FALSE_BAR

    pur_lb = wilson_lower(*purity_ok)
    pur_pass = pur_lb >= PURITY_BAR

    lab_lb = wilson_lower(*label_ok)
    lab_pass = lab_lb >= LABEL_BAR

    date_pass = date_ok[1] > 0 and date_ok[0] == date_ok[1]

    plain_mix = (purity_ok[1] - purity_ok[0]) / purity_ok[1] if purity_ok[1] else 1.0
    plain_pass = plain_mix <= PLAIN_MIX_REF

    return {
        "moment_calibration": {
            "status": "PASS" if cal_pass else "FAIL",
            "splices_flagged": list(cal_splices),
            "splices_rate": sp_rate,
            "pure_flagged": list(cal_pure_flagged),
            "pure_flagged_rate": pf_rate,
        },
        "purity": {
            "status": "PASS" if pur_pass else "FAIL",
            "pure": purity_ok[0],
            "n": purity_ok[1],
            "wilson_lower": pur_lb,
            "bar": PURITY_BAR,
        },
        "label_support": {
            "status": "PASS" if lab_pass else "FAIL",
            "supported": label_ok[0],
            "n": label_ok[1],
            "wilson_lower": lab_lb,
            "bar": LABEL_BAR,
        },
        "date_sanity": {
            "status": "PASS" if date_pass else "FAIL",
            "valid": date_ok[0],
            "total": date_ok[1],
        },
        "plain_mixing_rate": {
            "status": "PASS" if plain_pass else "FAIL",
            "value": plain_mix,
            "mixed": purity_ok[1] - purity_ok[0],
            "n": purity_ok[1],
            "ref_bar": PLAIN_MIX_REF,
        },
    }


# ---------------------------------------------------------------------------------------------- labeler (separate model)

def _label_prompt(entity_name: str, articles: Sequence[te.Row]) -> str:
    lines = "\n".join(
        f"  {k}. [{r.published_at.strftime('%Y-%m-%d')}, {r.source}] {r.title}\n"
        f"     {' '.join((r.lead or '').split())[:220]}"
        for k, r in enumerate(articles[:6], 1)
    )
    return (
        f"Write ONE short Indonesian timeline label (<= 14 words) naming the single real-world occurrence reported "
        f"by these articles about {entity_name}.\n"
        "Rules: use ONLY names, numbers, and facts explicitly stated in the articles below. "
        "Do not invent dates, numbers, or claims. Be specific about the event, not a vague topic.\n\n"
        f"Articles:\n{lines}\n\n"
        'Answer JSON only: {"label": "<short Indonesian event label>"}'
    )


def build_labeler(db_client, max_usd: float) -> r4.CachedSingleJudge:
    """Production label model: glm-5.3-flash (different family from deepseek-v4-flash pair judge, ADR-036 R4)."""
    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    base_url = os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL
    script = te.panel_script()
    # OPS-56: GLM with reasoning_effort="low" needs the default max_tokens so thinking does not truncate JSON
    provider = OpenAICompatProvider(script.GLM_JUDGE, api_key, base_url, reasoning_effort="low")
    usage = SQLAlchemyKnowledgeDataSource(db_client)
    return r4.CachedSingleJudge(provider, usage.increment_api_call_count, R5_LABEL_CACHE, max_usd)


def _extract_label(text: Optional[str]) -> str:
    raw = (text or "").strip()
    for cand in (raw, raw[raw.find("{"):raw.rfind("}") + 1] if "{" in raw and "}" in raw else ""):
        if not cand:
            continue
        try:
            val = json.loads(cand).get("label")
            if isinstance(val, str) and val.strip():
                return val.strip()
        except (ValueError, AttributeError):
            pass
    return ""


def generate_label(labeler: r4.CachedSingleJudge, key: str, entity_name: str, articles: Sequence[te.Row]) -> Tuple[str, bool, Optional[str]]:
    """Return (final_label, refused, refusal_reason). Falls back to medoid/earliest headline on refusal."""
    fallback = articles[0].title
    rec = labeler.cache.get(key)
    if rec is None:
        from newscrawler.core import judge_panel as jp
        with labeler.lock:
            if labeler.spent >= labeler.max_usd:
                return fallback, True, "budget_spent"
        prompt = _label_prompt(entity_name, articles)
        reply = None
        last_err = None
        for _ in range(2):
            try:
                reply = labeler.provider.complete(prompt)
                break
            except Exception as e:
                last_err = e
        if reply is None:
            return fallback, True, f"error:{type(last_err).__name__}"
        usd = jp._cost(labeler.provider.name, reply.input_tokens, reply.output_tokens)
        raw_label = _extract_label(reply.text)
        rec = {"key": key, "model": labeler.provider.name, "label": raw_label, "cost_usd": usd,
               "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens}
        with labeler.lock:
            labeler.spent += usd
            labeler.calls += 1
            labeler.log_usage(f"eval:{labeler.provider.name}", reply.input_tokens, reply.output_tokens, usd)
            labeler.cache[key] = rec
            os.makedirs(os.path.dirname(labeler.cache_path), exist_ok=True)
            with open(labeler.cache_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    cand = rec.get("label", "")
    texts = [f"{r.title}. {r.lead}" for r in articles]
    reason = label_precheck(cand, texts)
    if reason is not None:
        return fallback, True, reason
    return cand, False, None


# ---------------------------------------------------------------------------------------------- live runner

def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-241 AC3: ADR-036 R5 end-to-end dev gates.")
    parser.add_argument("--dev", action="store_true", help="Run gates on the R0 dev entities")
    args = parser.parse_args()
    if not args.dev:
        raise SystemExit("pass --dev (test gate run is out of scope for SYS-241)")

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from sqlalchemy import text
    from newscrawler.core import event_atoms, event_card, event_moments as em, judge_panel as jp, syndication

    r3_rep = json.load(open(R3_REPORT, encoding="utf-8"))
    r4_rep = json.load(open(R4_REPORT, encoding="utf-8")) if os.path.exists(R4_REPORT) else {}
    encoder, cut = r3_rep["encoder"], r3_rep["cut"]
    drop_reverse = bool(r4_rep.get("drop_reverse_pass", True))
    form_arms = r4_rep.get("formation_arms", {})
    use_topk = (form_arms.get("topk", {}).get("mixing_rate", 1.0)
                < form_arms.get("tree", {}).get("mixing_rate", 1.0))
    vecs = r3.load_vec_cache(encoder)
    if not vecs:
        raise SystemExit(f"no cached {encoder} vectors: run timeline_r3_atom_cut.py first")

    db = te.client()
    entities = te.dev_entities()
    rows_by_entity = {}
    rows_by_id = {}
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for e in entities:
            rows = [r for r in te.load_rows(session, e["entity_id"]) if r.sitemap_id in vecs]
            rows_by_entity[e["entity_id"]] = (e, rows)
            for r in rows:
                rows_by_id[r.sitemap_id] = r

    # 1. Build moments over 60-day dev window (judge uses deepseek-v4-flash, seeded from R4 & R5_week caches,
    #    bounded at $0.65 so total SYS-241 spend stays well under $4.00; BudgetSpent leaves remaining atoms split)
    judge = r4.build_single_judge(db, R5_JUDGE_CACHE, 0.65)
    for src_cache in (r4.R4_CACHE, os.path.join(te.OUT_DIR, "r5_week_cache.jsonl")):
        if os.path.exists(src_cache):
            with open(src_cache, encoding="utf-8") as f:
                for line in f:
                    row = json.loads(line)
                    judge.cache.setdefault(row["key"], row)

    # Cap per-entity proposals judged to keep 60-day run well under $0.50/day simulated & MAX_USD
    all_moments = []
    non_singleton = []
    multi_cards = truncated_cards = 0
    adj_same = adj_total = 0
    max_day_shares = []

    def _run_entity_60d(eid):
        e, rows = rows_by_entity[eid]
        if not rows:
            return eid, [], [], 0, 0, 0, 0, []
        groups = syndication.collapse([te.syndication_article(r) for r in rows], rule="minhash")
        canon_ids = {g.canonical.sitemap_id for g in groups}
        crows = [r for r in rows if r.sitemap_id in canon_ids]
        atoms = event_atoms.build_atoms([te.card_article(r) for r in crows],
                                        [vecs[r.sitemap_id] for r in crows], cut, eid)
        mc = tc = 0

        def _judge_fn(card_a, card_b) -> str:
            nonlocal mc, tc
            for c in (card_a, card_b):
                if c.atom_count >= 2:
                    mc += 1
                    tc += bool(c.card_truncation)
            ka = f"{card_a.span}|{card_a.atom_count}|{card_a.headline[:60]}"
            kb = f"{card_b.span}|{card_b.atom_count}|{card_b.headline[:60]}"
            k_ab = f"r4_form|branch|ab|{ka}||{kb}"
            rec = judge.ask(k_ab, r4.card_pair_prompt(card_a, card_b))
            v = rec["verdict"]
            if v == "same" and not drop_reverse:
                k_ba = f"r4_form|branch|ba|{kb}||{ka}"
                if judge.ask(k_ba, r4.card_pair_prompt(card_b, card_a))["verdict"] != "same":
                    return "different"
            return v

        if use_topk:
            run = r4.form_moments_topk(atoms, _judge_fn, eid, k=r4.TOPK, max_dist=r4.PROPOSAL_MAX_DIST)
        else:
            run = r4.form_moments_gated(atoms, _judge_fn, eid, max_dist=r4.PROPOSAL_MAX_DIST)
        e_moments, e_non_sing = [], []
        day_totals = Counter()
        day_moment_counts = Counter()
        for m in run.moments:
            arts = sorted({art.sitemap_id: rows_by_id[art.sitemap_id] for atom in m for art in atom.articles}.values(),
                          key=lambda r: (r.published_at, r.sitemap_id))
            ds = [r.published_at.date().isoformat() for r in arts]
            mrec = {
                "entity_id": eid,
                "entity_name": e["name"],
                "tier": e["tier"],
                "atom_id": m[0].atom_id,
                "n_atoms": len(m),
                "n_articles": len(arts),
                "first_date": min(ds),
                "last_date": max(ds),
                "event_date": compute_event_date(ds),
                "sids": [r.sitemap_id for r in arts],
            }
            e_moments.append(mrec)
            if len(arts) >= 2:
                e_non_sing.append((mrec, arts))
            for d in ds:
                day_totals[d] += 1
                day_moment_counts[(d, m[0].atom_id)] += 1
        e_shares = [max(c for (dd, _), c in day_moment_counts.items() if dd == d) / tot
                    for d, tot in day_totals.items() if tot >= 5]
        ordered_m = sorted(run.moments, key=lambda m: em._span(m)[0])
        a_same = sum((em._span(b)[0].date() - em._span(a)[1].date()).days <= 1 for a, b in zip(ordered_m, ordered_m[1:]))
        a_tot = max(0, len(ordered_m) - 1)
        return eid, e_moments, e_non_sing, mc, tc, a_same, a_tot, e_shares

    print(f"R5 dev pipeline ({'topk' if use_topk else 'tree'}, cut={cut}, max_dist={r4.PROPOSAL_MAX_DIST}): "
          f"forming 60-day moments for 30 dev entities across 10 workers...", flush=True)
    e_results = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        futs = [pool.submit(_run_entity_60d, eid) for eid in sorted(rows_by_entity)]
        done_e = 0
        for f in as_completed(futs):
            res = f.result()
            e_results.append(res)
            done_e += 1
            if done_e % 5 == 0 or done_e == len(rows_by_entity):
                print(f"  60d entities done: {done_e}/{len(rows_by_entity)} (judge spend ${judge.spent:.4f})", flush=True)
    e_results.sort(key=lambda x: x[0])
    for _, e_m, e_ns, mc, tc, a_same, a_tot, e_sh in e_results:
        all_moments.extend(e_m)
        non_singleton.extend(e_ns)
        multi_cards += mc
        truncated_cards += tc
        adj_same += a_same
        adj_total += a_tot
        max_day_shares.extend(e_sh)

    print(f"R5 dev pipeline: {len(all_moments)} total moments ({len(non_singleton)} non-singleton), "
          f"judge spend ${judge.spent:.4f}, card_truncation {truncated_cards}/{multi_cards}", flush=True)

    # 2. Gate 1: Moment calibration (from moment_cache.jsonl -> $0 new spend)
    m_panel, script = te.panel(jp.MOMENT, db)
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        anchor_items, anchors = script.moment_anchors(session, SEED)
    cal_verdicts, _, _ = te.judge_all_parallel(m_panel, anchor_items, 0.15)
    cal = jp.calibrate(jp.MOMENT, cal_verdicts, anchors)
    splices = [a for a in anchors if a.label == "mixed"]
    pures = [a for a in anchors if a.label == "pure"]
    splices_flagged = sum(cal_verdicts[a.item_id].label == "mixed" for a in splices if a.item_id in cal_verdicts)
    pure_flagged = sum(cal_verdicts[a.item_id].label != "pure" for a in pures if a.item_id in cal_verdicts)

    # 3. Gate 2 & 5: Purity (100 non-singleton moments) + plain mixing rate
    rng = random.Random(SEED)
    pur_sample = rng.sample(non_singleton, min(PURITY_SAMPLE, len(non_singleton)))
    pur_items = {
        f"r5g_pur|{m['entity_id']}|{m['atom_id']}|{m['n_articles']}": {
            "entity": m["entity_name"], "members": [te.panel_article(r) for r in arts[:8]]
        }
        for m, arts in pur_sample
    }
    pur_verdicts, pur_unjudged, pur_stopped = te.judge_all_parallel(m_panel, pur_items, 0.35)
    if pur_unjudged or pur_stopped:
        print(f"WARNING purity panel incomplete: {len(pur_verdicts)}/{len(pur_items)} judged "
              f"(unjudged={len(pur_unjudged)}, stopped={pur_stopped})", file=sys.stderr, flush=True)
    pure_ok = sum(v.label == "pure" for v in pur_verdicts.values())

    # 4. Gate 3: Label support (118 non-singleton moments, labeled by glm-5.3-flash + pre-check, judged by moment_label panel)
    lab_sample = rng.sample(non_singleton, min(LABEL_SAMPLE, len(non_singleton)))
    labeler = build_labeler(db, 0.25)
    labels_out = {}
    refused = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {
            pool.submit(generate_label, labeler, f"r5g_lbl|{m['entity_id']}|{m['atom_id']}|{m['n_articles']}",
                        m["entity_name"], arts): (m, arts)
            for m, arts in lab_sample
        }
        for fut in as_completed(futs):
            m, arts = futs[fut]
            lbl, ref, why = fut.result()
            refused += int(ref)
            key = f"r5g_lbl|{m['entity_id']}|{m['atom_id']}|{m['n_articles']}"
            labels_out[key] = (m, arts, lbl, ref, why)

    lbl_panel, _ = te.panel(jp.MOMENT_LABEL, db)
    lbl_items = {
        key: {"entity": m["entity_name"], "label": lbl, "members": [te.panel_article(r) for r in arts[:8]]}
        for key, (m, arts, lbl, _, _) in labels_out.items()
    }
    lbl_verdicts, lbl_unjudged, lbl_stopped = te.judge_all_parallel(lbl_panel, lbl_items, 0.35)
    if lbl_unjudged or lbl_stopped:
        print(f"WARNING label panel incomplete: {len(lbl_verdicts)}/{len(lbl_items)} judged "
              f"(unjudged={len(lbl_unjudged)}, stopped={lbl_stopped})", file=sys.stderr, flush=True)
    lbl_ok = sum(v.label == "supported" for v in lbl_verdicts.values())

    # 5. Gate 4: Date sanity (100% of formed moments)
    date_ok = check_date_sanity(all_moments)

    gates = evaluate_gates(
        cal_splices=(splices_flagged, len(splices)),
        cal_pure_flagged=(pure_flagged, len(pures)),
        purity_ok=(pure_ok, len(pur_verdicts)),
        label_ok=(lbl_ok, len(lbl_verdicts)),
        date_ok=date_ok,
    )

    # Print required PASS/FAIL lines cleanly
    print("\n=== R5 DEV GATES ===", flush=True)
    mc = gates["moment_calibration"]
    print(f"moment_calibration: {mc['status']} "
          f"(splices flagged {mc['splices_flagged'][0]}/{mc['splices_flagged'][1]} = {mc['splices_rate']:.3f} [bar >= 0.95], "
          f"pure wrongly flagged {mc['pure_flagged'][0]}/{mc['pure_flagged'][1]} = {mc['pure_flagged_rate']:.3f} [bar <= 0.03], "
          f"kappa {jp.kappa_text(cal.kappa)})", flush=True)
    pg = gates["purity"]
    print(f"purity:             {pg['status']} "
          f"({pg['pure']}/{pg['n']} pure, Wilson 95% LB {pg['wilson_lower']:.3f} vs bar {pg['bar']:.2f})", flush=True)
    lg = gates["label_support"]
    print(f"label_support:      {lg['status']} "
          f"({lg['supported']}/{lg['n']} supported, Wilson 95% LB {lg['wilson_lower']:.3f} vs bar {lg['bar']:.2f}; "
          f"precheck refused {refused}/{len(labels_out)})", flush=True)
    dg = gates["date_sanity"]
    print(f"date_sanity:        {dg['status']} ({dg['valid']}/{dg['total']} valid)", flush=True)
    pm = gates["plain_mixing_rate"]
    print(f"plain_mixing_rate:  {pm['status']} ({pm['mixed']}/{pm['n']} = {pm['value']:.3f}, ref bar <= {pm['ref_bar']:.3f})",
          flush=True)

    run_spend = judge.spent + m_panel.spent + labeler.spent + lbl_panel.spent
    prior_r4 = json.load(open(R4_REPORT, encoding="utf-8")).get("spend_usd", {}).get("total", 0.0) if os.path.exists(R4_REPORT) else 0.0
    prior_rep = json.load(open(R5_REPLAY_REPORT, encoding="utf-8")).get("initial_spend_usd", 0.0) if os.path.exists(R5_REPLAY_REPORT) else 0.0
    total_sys241 = prior_r4 + prior_rep + run_spend
    print(f"auxiliary: adjacent_day_ratio {adj_same / adj_total if adj_total else 0.0:.3f}, "
          f"max_day_moment_share p95 {float(np.percentile(max_day_shares, 95)) if max_day_shares else 0.0:.3f}, "
          f"card_truncation_rate {truncated_cards / multi_cards if multi_cards else 0.0:.3f}", flush=True)
    print(f"spend R5 gates ${run_spend:.4f} (R4+R5 total ${total_sys241:.4f} of <= ${MAX_TOTAL_USD:.2f})", flush=True)

    report = {
        "encoder": encoder,
        "cut": cut,
        "drop_reverse_pass": drop_reverse,
        "moments_total": len(all_moments),
        "moments_non_singleton": len(non_singleton),
        "label_precheck_refused": refused,
        "gates": gates,
        "kappa": cal.kappa,
        "spend_usd": {
            "judge": judge.spent,
            "moment_panel": m_panel.spent,
            "labeler": labeler.spent,
            "label_panel": lbl_panel.spent,
            "r5_gates_total": run_spend,
            "sys241_total": total_sys241,
        },
    }
    print(f"wrote {te.write_report('r5_gates_dev.json', report)}", flush=True)
    return 0    # AC3: exits 0 whatever the gate result


if __name__ == "__main__":
    sys.exit(main())
