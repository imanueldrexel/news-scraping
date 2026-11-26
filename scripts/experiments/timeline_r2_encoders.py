"""SYS-240 (#520) AC3, ADR-036 R2: which encoder separates one event's angles from a same-entity different event.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r2_encoders.py

Silver pairs from the R0 dev entities' last 60 days, every one confirmed by the panel's `event_pair` task:
  - candidate positives: two articles of one entity, <= 48 h apart, different outlets, not copies (different MinHash
    groups, SYS-236), sharing a non-target entity and >= POS_TITLE_JACCARD of their title words; kept when `same`;
  - candidate hard negatives: two articles of one entity, <= 48 h apart, not copies, with no non-target entity and
    no number (value and unit, event_card) in common and under NEG_TITLE_JACCARD of their title words; kept when
    `different`.
Candidates are chosen without any encoder, at most PER_ENTITY of each kind per entity, seeded. The panel first
calibrates on constructed anchors (no anchor is `undecided`, so its recall counts `different`, OPS-59): `same` = two
outlets' copies in one MinHash group; `different` = the canonical articles of two of the entity's multi-outlet
groups more than 7 days apart sharing under 0.2 of their title words (OPS-57's splice rule). Uncalibrated: exit 1.

On the silver pairs it prints the hard-negative AUC (a positive's cosine above a hard negative's) with a 95%
bootstrap CI for: the stored MiniLM L1 vector; multilingual-e5-large ("query: "); multilingual-e5-large-instruct with
an event instruction and, as the control, a topic instruction -- and the encoder ADR-036's rule picks (instruct only
if its paired AUC-difference CI is above 0 against both incumbents). Then each veto's share of the same-event pairs
it would block. Pairs without a stored L1 vector are left out of every arm. Spend is eval:<model>, capped at MAX_USD.
Writes reports/timeline_eval/r2_encoders.json (the silver pairs, for R3). Exit 0, 1 uncalibrated or too few silver
pairs, 2 incomplete.
"""
import os
import random
import sys
from datetime import timedelta

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402

SEED, MAX_USD = 20261124, 0.70
PAIR_HOURS, PER_ENTITY, MIN_SILVER = 48, 45, 300
POS_TITLE_JACCARD, NEG_TITLE_JACCARD = 0.25, 0.10
ANCHORS_EACH, FAR_DAYS, FAR_TITLE_JACCARD = 30, 7, 0.2
E5, E5_INSTRUCT = "intfloat/multilingual-e5-large", "intfloat/multilingual-e5-large-instruct"
EVENT = "Given a news article, retrieve news articles that report the same real-world event"
TOPIC = "Given a news article, retrieve news articles about the same topic"
ARMS = ("minilm_l1", "e5_large", "e5_instruct_event", "e5_instruct_topic")


def _numbers(row):
    from newscrawler.core import event_card
    return {n[:2] for n in event_card.numbers(f"{row.title}. {row.lead}")}


def _key(a, b) -> str:
    return f"{min(a.sitemap_id, b.sitemap_id)}|{max(a.sitemap_id, b.sitemap_id)}"


def candidates(rows, group_of, target_id, rng):
    """(positive candidates, hard-negative candidates) of one entity, each at most PER_ENTITY, seeded."""
    pos, neg = [], []
    words = {r.sitemap_id: te.title_words(r.title) for r in rows}
    others = {r.sitemap_id: set(r.entities) - {target_id} for r in rows}
    numbers = {r.sitemap_id: _numbers(r) for r in rows}
    window = timedelta(hours=PAIR_HOURS)
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if b.published_at - a.published_at > window:
                break
            if group_of[a.sitemap_id] == group_of[b.sitemap_id]:
                continue
            overlap = te.jaccard(words[a.sitemap_id], words[b.sitemap_id])
            if a.source != b.source and others[a.sitemap_id] & others[b.sitemap_id] and overlap >= POS_TITLE_JACCARD:
                pos.append((a, b))
            elif (not others[a.sitemap_id] & others[b.sitemap_id] and not numbers[a.sitemap_id] & numbers[b.sitemap_id]
                  and overlap < NEG_TITLE_JACCARD):
                neg.append((a, b))
    return rng.sample(pos, min(PER_ENTITY, len(pos))), rng.sample(neg, min(PER_ENTITY, len(neg)))


def anchor_pairs(groups, rows_by_id, rng):
    """(same, different) constructed pairs of one entity's copy groups."""
    multi = sorted((g for g in groups if g.n_outlets >= 2), key=lambda g: (g.canonical.published_at,
                                                                            g.canonical.sitemap_id))
    same = []
    for g in multi:
        by_source = {}
        for m in g.members:
            by_source.setdefault(m.source, m)
        first, second = list(by_source.values())[:2]
        same.append((rows_by_id[first.sitemap_id], rows_by_id[second.sitemap_id]))
    different = [(rows_by_id[a.canonical.sitemap_id], rows_by_id[b.canonical.sitemap_id])
                 for i, a in enumerate(multi) for b in multi[i + 1:]
                 if b.canonical.published_at - a.canonical.published_at > timedelta(days=FAR_DAYS)
                 and te.jaccard(te.title_words(a.canonical.title), te.title_words(b.canonical.title))
                 < FAR_TITLE_JACCARD]
    return same, different


def _encode(model, texts):
    return np.asarray(model.encode(texts, batch_size=16, normalize_embeddings=True, show_progress_bar=False))


def main() -> int:
    db = te.client()
    from newscrawler.core import event_card, judge_panel as jp, syndication

    vectors = te.l1_vectors()
    rng = random.Random(SEED)
    pos_c, neg_c, same_a, diff_a = [], [], [], []
    with db.get_session() as session:
        for e in te.dev_entities():
            rows = [r for r in te.load_rows(session, e["entity_id"]) if r.sitemap_id in vectors]
            groups = syndication.collapse([te.syndication_article(r) for r in rows], rule="minhash")
            group_of = {m.sitemap_id: k for k, g in enumerate(groups) for m in g.members}
            p, n = candidates(rows, group_of, e["entity_id"], rng)
            pos_c += [(e["entity_id"], a, b) for a, b in p]
            neg_c += [(e["entity_id"], a, b) for a, b in n]
            s, d = anchor_pairs(groups, {r.sitemap_id: r for r in rows}, rng)
            same_a += s
            diff_a += d
    print(f"R2 candidates: {len(pos_c)} positive, {len(neg_c)} hard-negative "
          f"(<= {PER_ENTITY} of each per entity, <= {PAIR_HOURS} h, not copies)")

    panel, script = te.panel(jp.EVENT_PAIR, db)
    items, anchors = {}, []
    for label, pool in (("same", same_a), ("different", diff_a)):
        for a, b in rng.sample(pool, min(ANCHORS_EACH, len(pool))):
            key = f"anchor|{label}|{_key(a, b)}"
            items[key] = {"a": te.panel_article(a), "b": te.panel_article(b)}
            anchors.append(jp.Anchor(key, label, "constructed", "syndicated" if label == "same" else "far_apart"))
    verdicts, unjudged, stopped = te.judge_all_parallel(panel, items, MAX_USD)
    calibration = jp.report_calibration(jp.EVENT_PAIR, verdicts, anchors)
    if stopped or unjudged:
        print(f"incomplete calibration: {len(unjudged)} unjudged{', stopped: ' + stopped if stopped else ''}")
        return 2
    if not jp.calibrated(calibration, jp.EVENT_PAIR):
        print("event_pair: uncalibrated; no silver pair counts")
        return 1

    pairs = {f"r2|{_key(a, b)}": (kind, eid, a, b) for kind, pool in (("pos", pos_c), ("neg", neg_c))
             for eid, a, b in pool}
    judged, unjudged, stopped = te.judge_all_parallel(
        panel, {k: {"a": te.panel_article(a), "b": te.panel_article(b)} for k, (_, _, a, b) in pairs.items()}, MAX_USD)
    if stopped or unjudged:
        print(f"incomplete: {len(judged)} of {len(pairs)} judged ({len(unjudged)} unjudged"
              f"{', stopped: ' + stopped if stopped else ''}); spend ${panel.spent:.4f}; a rerun resumes")
        return 2
    silver_pos = [v for k, v in pairs.items() if v[0] == "pos" and judged[k].label == "same"]
    silver_neg = [v for k, v in pairs.items() if v[0] == "neg" and judged[k].label == "different"]
    for kind, want, got in (("pos", "same", silver_pos), ("neg", "different", silver_neg)):
        n = sum(v[0] == kind for v in pairs.values())
        print(f"silver {'positives' if kind == 'pos' else 'hard negatives'}: {len(got)} of {n} candidates "
              f"judged {want} ({len(got) / n if n else 0:.3f})")
    if len(silver_pos) < MIN_SILVER or len(silver_neg) < MIN_SILVER:
        print(f"too few silver pairs (needs >= {MIN_SILVER} of each); spend ${panel.spent:.4f}")
        return 1

    from sentence_transformers import SentenceTransformer
    articles = {r.sitemap_id: r for _, _, a, b in silver_pos + silver_neg for r in (a, b)}
    ids = sorted(articles)
    texts = [f"{articles[i].title}. {articles[i].lead}" for i in ids]
    arm_vectors = {"minilm_l1": np.asarray([vectors[i] / np.linalg.norm(vectors[i]) for i in ids])}
    e5 = SentenceTransformer(E5, device="cpu")
    e5.max_seq_length = 256
    arm_vectors["e5_large"] = _encode(e5, [f"query: {t}" for t in texts])
    instruct = SentenceTransformer(E5_INSTRUCT, device="cpu")
    instruct.max_seq_length = 256
    arm_vectors["e5_instruct_event"] = _encode(instruct, [f"Instruct: {EVENT}\nQuery: {t}" for t in texts])
    arm_vectors["e5_instruct_topic"] = _encode(instruct, [f"Instruct: {TOPIC}\nQuery: {t}" for t in texts])
    row_of = {i: k for k, i in enumerate(ids)}

    def cosines(arm, silver):
        m = arm_vectors[arm]
        return [float(m[row_of[a.sitemap_id]] @ m[row_of[b.sitemap_id]]) for _, _, a, b in silver]

    scores = {arm: (cosines(arm, silver_pos), cosines(arm, silver_neg)) for arm in ARMS}
    report = {"silver_positives": len(silver_pos), "silver_hard_negatives": len(silver_neg),
              "calibration": jp.calibration_text(jp.EVENT_PAIR, calibration), "arms": {}}
    for arm in ARMS:
        value, (lo, hi) = te.auc(*scores[arm]), te.auc_ci(*scores[arm], seed=SEED)
        print(f"{arm}: hard-negative AUC {value:.3f} (95% CI {lo:.3f}-{hi:.3f}) on {len(silver_pos)} positives, "
              f"{len(silver_neg)} hard negatives")
        report["arms"][arm] = {"auc": value, "ci": [lo, hi]}
    choice, why = te.choose_encoder(scores, "e5_instruct_event", ["minilm_l1", "e5_large"], seed=SEED)
    print(f"encoder (ADR-036 rule): {choice} -- {why}")
    report["encoder"], report["encoder_why"] = choice, why

    blocked = {v: 0 for v in te.VETOES}
    blocked_any = 0
    for _, eid, a, b in silver_pos:
        card_a = event_card.build_card([event_card.Atom("a", [te.card_article(a)], [1.0])])
        card_b = event_card.build_card([event_card.Atom("b", [te.card_article(b)], [1.0])])
        kinds = te.veto_kinds(card_a, card_b, eid)
        blocked_any += bool(kinds)
        for kind in kinds:
            blocked[kind] += 1
    for kind, n in blocked.items():
        print(f"veto {kind}: blocks {n} of {len(silver_pos)} same-event pairs ({n / len(silver_pos):.3f})")
    print(f"any veto: blocks {blocked_any} of {len(silver_pos)} ({blocked_any / len(silver_pos):.3f})")
    report["veto_blocked_share"] = {k: n / len(silver_pos) for k, n in blocked.items()}
    report["veto_blocked_any"] = blocked_any / len(silver_pos)
    report["silver"] = {"pos": [[eid, a.sitemap_id, b.sitemap_id] for eid, a, b in
                                ((v[1], v[2], v[3]) for v in silver_pos)],
                        "neg": [[eid, a.sitemap_id, b.sitemap_id] for eid, a, b in
                                ((v[1], v[2], v[3]) for v in silver_neg)]}
    report["spend_usd"] = panel.spent
    print(f"spend ${panel.spent:.4f} (eval:<model>); wrote {te.write_report('r2_encoders.json', report)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
