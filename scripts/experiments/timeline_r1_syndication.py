"""SYS-240 (#520) AC2, ADR-036 R1: which SYS-236 syndication rule to use.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r1_syndication.py

Over the R0 dev entities' articles of the last 60 days (timeline_eval.WINDOW_DAYS), collapses each entity's articles
with both rules -- `minhash` (body MinHash Jaccard >= 0.8) and `cosine` (stored MiniLM L1 cosine >= 0.95 and title
Jaccard >= 0.6), both within +-24 h -- on the same articles (those with a stored L1 vector), and prints each rule's
group count and syndication rate, overall and per tier. The panel's `moment` task (calibrated on OPS-57's
constructed anchors, recalibrated here from its cache) then judges SAMPLE seeded groups of >= 2 articles per rule,
and the run prints the `pure` share with the one-sided 95% Wilson upper bound of the mixed rate. Spend is logged as
eval:<model> and capped at MAX_USD. Writes reports/timeline_eval/r1_syndication.json. Exit 0, 1 when the panel is
uncalibrated, 2 when incomplete.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402

SAMPLE, SEED, MAX_USD = 100, 20261124, 0.15
MAX_MEMBERS = 8                 # a large group is shown by its earliest members (the prompt stays bounded)


def main() -> int:
    db = te.client()
    from newscrawler.core import judge_panel as jp
    from newscrawler.core import syndication

    vectors = te.l1_vectors()
    entities = te.dev_entities()
    groups = {rule: {} for rule in syndication.RULES}
    no_vector = total = 0
    with db.get_session() as session:
        for e in entities:
            rows = te.load_rows(session, e["entity_id"])
            total += len(rows)
            kept = [r for r in rows if r.sitemap_id in vectors]
            no_vector += len(rows) - len(kept)
            key = (e["entity_id"], e["name"])
            groups["minhash"][key] = syndication.collapse([te.syndication_article(r) for r in kept], rule="minhash")
            groups["cosine"][key] = syndication.collapse(
                [te.syndication_article(r, vectors[r.sitemap_id].tolist()) for r in kept], rule="cosine")
    print(f"R1: {len(entities)} dev entities, {total} entity-articles in {te.WINDOW_DAYS} days, "
          f"{no_vector} without a stored L1 vector left out of both rules")
    tiers = {e["entity_id"]: e["tier"] for e in entities}
    report = {"entities": len(entities), "articles": total, "no_l1_vector": no_vector, "rules": {}}
    for rule in syndication.RULES:
        flat = [g for gs in groups[rule].values() for g in gs]
        n_groups, n_articles, n_multi, rate = te.syndication_stats(flat)
        per_tier = {}
        for tier in ("top", "mid", "tail"):
            sub = [g for (eid, _), gs in groups[rule].items() if tiers[eid] == tier for g in gs]
            per_tier[tier] = te.syndication_stats(sub)
        print(f"{rule}: {n_groups} groups of {n_articles} articles ({n_multi} of >= 2), syndication rate {rate:.3f}; "
              + ", ".join(f"{t} {s[0]} groups / {s[1]} articles rate {s[3]:.3f}" for t, s in per_tier.items()))
        report["rules"][rule] = {"groups": n_groups, "articles": n_articles, "multi_groups": n_multi,
                                 "syndication_rate": rate, "per_tier": per_tier}

    panel, script = te.panel(jp.MOMENT, db)
    with db.get_session() as session:
        anchor_items, anchors = script.moment_anchors(session, SEED)
    verdicts, unjudged, stopped = script.judge_all(panel, anchor_items, MAX_USD)
    calibration = jp.report_calibration(jp.MOMENT, verdicts, anchors)
    report["calibration"] = jp.calibration_text(jp.MOMENT, calibration)
    if stopped or unjudged:
        print(f"incomplete calibration: {len(unjudged)} unjudged{', stopped: ' + stopped if stopped else ''}")
        return 2
    if not jp.calibrated(calibration, jp.MOMENT):
        print("moment: uncalibrated; no rule is scored")
        return 1

    for rule in syndication.RULES:
        sample = te.sample_multi_groups(groups[rule], SAMPLE, SEED)
        items = {f"r1|{rule}|{eid}|{g.canonical.sitemap_id}|{g.n_articles}": {
            "entity": name, "members": [te.panel_article(te.Row(m.sitemap_id, m.source, m.published_at, m.title,
                                                               m.body, te.lead_of(m.body), {}))
                                        for m in g.members[:MAX_MEMBERS]]} for eid, name, g in sample}
        judged, unjudged, stopped = script.judge_all(panel, items, MAX_USD)
        if stopped or unjudged:
            print(f"{rule}: incomplete: {len(judged)} of {len(items)} judged "
                  f"({len(unjudged)} unjudged{', stopped: ' + stopped if stopped else ''}); a rerun resumes")
            return 2
        mixed = [k for k, v in judged.items() if v.label != "pure"]
        n = len(judged)
        bound = jp.wilson_upper(len(mixed), n)
        print(f"{rule}: panel pure {n - len(mixed)} of {n} ({(n - len(mixed)) / n:.3f}); mixed or undecided "
              f"{len(mixed)}, one-sided 95% Wilson upper bound {bound:.3f}")
        for k in mixed:
            print(f"  !pure {k}: {judged[k].reason}")
        report["rules"][rule].update({"sampled": n, "pure": n - len(mixed), "mixed_upper_bound": bound,
                                      "not_pure": mixed})
    report["spend_usd"] = panel.spent
    print(f"spend ${panel.spent:.4f} (eval:<model>); wrote {te.write_report('r1_syndication.json', report)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
