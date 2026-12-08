"""OPS-63 (#543): the `moment` panel's false-fail rate on script-verified pure multi-outlet anchors.

    venv\\Scripts\\python.exe scripts/experiments/timeline_panel_anchors.py --dev

The panel was calibrated on splices and near-copy groups only. Here each anchor is a group of articles about one
entity of the R0 dev window (central articles only, timeline_eval.load_rows) that a script proves is one occurrence:
>= 2 articles from >= 2 outlets, one WIB publication day, a verbatim quote of >= QUOTE_TOKENS normalised tokens in
every member's body, and no pair a copy (MinHash Jaccard < syndication.JACCARD). The frozen two-family `moment`
panel judges up to MAX_ANCHORS of them; a `mixed`, `unsure` or unparseable answer on a pure anchor is a false fail.
The report gives each judge's, the strict-AND's and each size stratum's false-fail rate with its one-sided 95%
Wilson upper bound, and which judge dissented on each split. The database is read in a read-only transaction; usage
is logged as eval:<model> only, spend is capped at MAX_USD, and replies are cached in this run's own file, never in
reports/judge_panel. Writes reports/timeline_eval/panel_anchor_falsefail.json. Exit 0, 1 when fewer than
MIN_ANCHORS anchors were built or any anchor is unjudged.
"""
import argparse
import json
import os
import random
import re
import sys
import threading
from datetime import timedelta, timezone
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(te.ROOT, ".env"))
from newscrawler.core import judge_panel as jp, syndication  # noqa: E402

WIB = timezone(timedelta(hours=7))
MIN_ANCHORS, MAX_ANCHORS, MAX_USD = 200, 300, 1.00
QUOTE_TOKENS = 12
MAX_MEMBERS = 8                 # a large group is shown by its earliest members (the prompt stays bounded)
SEED = 20261129
WORKERS = 8
ITEM_COST_CEILING = 0.01        # what one anchor's two judge calls may cost at most; a started item can finish
REPORT_NAME, CACHE_NAME = "panel_anchor_falsefail.json", "panel_anchor_cache.jsonl"
STRATA = ("2", "3-4", "5+")
_WORD = re.compile(r"\w+")


class Candidate(NamedTuple):
    entity_id: int
    entity: str
    rows: Sequence             # timeline_eval.Row
    group_id: str


class PureAnchor(NamedTuple):
    item_id: str
    entity: str
    rows: Sequence
    stratum: str


# ---------------------------------------------------------------------------------------------- anchors

def stratum_of(n_articles: int) -> str:
    return "2" if n_articles == 2 else "3-4" if n_articles <= 4 else "5+"


def _tokens(text: str) -> List[str]:
    return _WORD.findall((text or "").lower())


def _grams(tokens: List[str]) -> set:
    return {tuple(tokens[i:i + QUOTE_TOKENS]) for i in range(len(tokens) - QUOTE_TOKENS + 1)}


def _wib_day(row) -> str:
    if row.published_at.tzinfo is None:
        raise ValueError(f"sitemap_id {row.sitemap_id}: published_at has no timezone, so its WIB day is unknown")
    return row.published_at.astimezone(WIB).date().isoformat()


def _reject_reason(rows: Sequence) -> Optional[str]:
    if len(rows) < 2:
        return "too_few_articles"
    if len({r.source for r in rows}) < 2:
        return "single_outlet"
    if len({_wib_day(r) for r in rows}) > 1:
        return "multiple_days"
    # a run of >= QUOTE_TOKENS tokens in every body exists exactly when one QUOTE_TOKENS-gram is in all of them
    if not set.intersection(*(_grams(_tokens(r.body)) for r in rows)):
        return "no_shared_quote"
    signatures = [syndication._minhash(r.body) for r in rows]
    if any(signatures[i].jaccard(signatures[j]) >= syndication.JACCARD
           for i in range(len(rows)) for j in range(i + 1, len(rows))):
        return "near_copy"
    return None


def build_pure_anchors(candidates: Sequence[Candidate]) -> Tuple[List[PureAnchor], List[Tuple[str, str]]]:
    """(anchors, [(item_id, reason)] of every rejected group)."""
    anchors, rejected = [], []
    for c in candidates:
        item_id = f"ops63|{c.entity_id}|{c.group_id}"
        reason = _reject_reason(c.rows)
        if reason:
            rejected.append((item_id, reason))
        else:
            anchors.append(PureAnchor(item_id, c.entity, list(c.rows), stratum_of(len(c.rows))))
    return anchors, rejected


def form_candidates(entity_id: int, entity: str, rows: Sequence) -> List[Candidate]:
    """An entity's candidate groups: its articles, copies collapsed to their canonical member, linked when they
    share a QUOTE_TOKENS-gram on the same WIB day (the checks of build_pure_anchors come after)."""
    canonical = {g.canonical.sitemap_id for g in syndication.collapse(
        [te.syndication_article(r) for r in rows], rule="minhash")}
    rows = [r for r in rows if r.sitemap_id in canonical]
    parent = list(range(len(rows)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen: Dict[tuple, int] = {}
    for i, r in enumerate(rows):
        for gram in _grams(_tokens(r.body)):
            key = (_wib_day(r), gram)
            if key in seen:
                parent[find(i)] = find(seen[key])
            else:
                seen[key] = i
    groups: Dict[int, list] = {}
    for i, r in enumerate(rows):
        groups.setdefault(find(i), []).append(r)
    return [Candidate(entity_id, entity, members, "-".join(str(s) for s in sorted(m.sitemap_id for m in members)))
            for members in groups.values() if len(members) >= 2]


def load_candidates(db, entities: Sequence[dict]) -> List[Candidate]:
    from sqlalchemy import text
    out = []
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for e in entities:
            out += form_candidates(e["entity_id"], e["name"], te.load_rows(session, e["entity_id"]))
    return out


def panel_item(anchor: PureAnchor) -> dict:
    """The panel's view of an anchor; dates are shown in WIB, the day the anchor was verified in."""
    rows = sorted(anchor.rows, key=lambda r: (r.published_at, r.sitemap_id))[:MAX_MEMBERS]
    return {"entity": anchor.entity,
            "members": [te.panel_article(r._replace(published_at=r.published_at.astimezone(WIB))) for r in rows]}


# ---------------------------------------------------------------------------------------------- report

def _rate(k: int, n: int) -> dict:
    return {"k": k, "n": n, "rate": k / n if n else 0.0, "upper": jp.wilson_upper(k, n) if n else None}


def build_report(anchors: Sequence[PureAnchor], answers: Dict[str, Dict[str, Optional[str]]]) -> dict:
    """`answers`: item_id -> {judge name: parsed label or None}. On a pure anchor `mixed`, `unsure` and an
    unparseable answer are all false fails; the strict AND fails when any judge does."""
    judges = list(next(iter(answers.values()))) if answers else []
    per_judge = {j: 0 for j in judges}
    strata_k, strata_n = {s: 0 for s in STRATA}, {s: 0 for s in STRATA}
    strict_k = both_fail = 0
    dissent, dissent_counts = [], {j: 0 for j in judges}
    for a in anchors:
        given = answers[a.item_id]
        failing = [j for j in judges if given[j] != "pure"]
        for j in failing:
            per_judge[j] += 1
        strata_n[a.stratum] += 1
        if jp.combine(jp.MOMENT, given).label != "pure":
            strict_k += 1
            strata_k[a.stratum] += 1
        if failing and len(failing) == len(judges):
            both_fail += 1
        elif failing:
            dissent.append({"item_id": a.item_id, "dissenters": failing, "answers": given})
            for j in failing:
                dissent_counts[j] += 1
    n = len(anchors)
    return {"n": n, "per_judge": {j: _rate(k, n) for j, k in per_judge.items()}, "strict_and": _rate(strict_k, n),
            "per_stratum": {s: _rate(strata_k[s], strata_n[s]) for s in STRATA},
            "dissent": dissent, "dissent_counts": dissent_counts, "both_fail": both_fail}


def _print_rates(report: dict) -> None:
    def line(label, r):
        upper = "n/a" if r["upper"] is None else f"{r['upper']:.3f}"
        print(f"  {label:<14s} {r['k']:>3d}/{r['n']:<3d} = {r['rate']:.3f}, one-sided 95% Wilson upper {upper}")

    print(f"false-fail rate on {report['n']} pure anchors (mixed, unsure or unparseable on a pure anchor):")
    for judge, r in report["per_judge"].items():
        line(judge, r)
    line("strict AND", report["strict_and"])
    for stratum, r in report["per_stratum"].items():
        line(f"size {stratum}", r)
    print(f"dissent (judge answering other than pure on a split): {report['dissent_counts']}; "
          f"both failed: {report['both_fail']}")


# ---------------------------------------------------------------------------------------------- run

def eval_only_logger(sink: Callable) -> Callable:
    def log(model_key: str, input_tokens: int, output_tokens: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"OPS-63: refusing non-eval usage key {model_key!r}")
        sink(model_key, input_tokens, output_tokens, usd)

    return log


def run_anchors(candidates: Sequence[Candidate], judges: Sequence, log_usage: Callable, guide_text: str,
                out_dir: str, cache_path: str, max_usd: float = MAX_USD, min_anchors: int = MIN_ANCHORS,
                seed: int = SEED) -> Tuple[dict, int]:
    """(report, exit code). Nothing is judged below `min_anchors` anchors; nothing is written unless every
    anchor is judged."""
    anchors, rejected = build_pure_anchors(candidates)
    reasons = {}
    for _, why in rejected:
        reasons[why] = reasons.get(why, 0) + 1
    print(f"{len(candidates)} candidate groups -> {len(anchors)} pure anchors; rejected {reasons}", flush=True)
    summary = {"candidates": len(candidates), "anchors_built": len(anchors), "rejected": reasons}
    if len(anchors) < min_anchors:
        print(f"only {len(anchors)} anchors, need >= {min_anchors}: nothing judged", flush=True)
        return summary, 1
    if len(anchors) > MAX_ANCHORS:
        anchors = random.Random(seed).sample(sorted(anchors, key=lambda a: a.item_id), MAX_ANCHORS)
    items = {a.item_id: panel_item(a) for a in anchors}

    cache: dict = {}
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                cache[(row["judge"], row["key"])] = row["reply"]
    lock = threading.Lock()

    def remember(judge: str, key: str, reply: str) -> None:
        with lock:
            with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"judge": judge, "key": key, "reply": reply}, ensure_ascii=False) + "\n")

    def locked_usage(*args) -> None:
        with lock:
            log_usage(*args)

    panel = jp.Panel(jp.MOMENT, judges, eval_only_logger(locked_usage), guide_text, cache, remember)
    panel._lock = lock
    # every item already started may still finish: stop early enough that they cannot pass max_usd
    verdicts, unjudged, stopped = te.judge_all_parallel(panel, items, max_usd - WORKERS * ITEM_COST_CEILING, WORKERS)
    summary["spend_usd"] = round(panel.spent, 6)
    if unjudged or stopped or len(verdicts) < len(items):
        print(f"incomplete: {len(verdicts)}/{len(items)} judged ({len(unjudged)} unjudged"
              f"{', stopped: ' + stopped if stopped else ''}), spend ${panel.spent:.4f}; a rerun resumes", flush=True)
        return summary, 1
    answers = {a.item_id: {j.name: jp.parse_answer(jp.MOMENT, panel.cache[(j.name, a.item_id)]) for j in judges}
               for a in anchors}
    report = {**summary, **build_report(anchors, answers)}
    _print_rates(report)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, REPORT_NAME)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"spend ${panel.spent:.4f} (eval:<model>); wrote {path}", flush=True)
    return report, 0


def main() -> int:
    parser = argparse.ArgumentParser(description="OPS-63: moment panel false-fail rate on pure multi-outlet anchors.")
    parser.add_argument("--dev", action="store_true", help="run on the R0 dev window")
    if not parser.parse_args().dev:
        raise SystemExit("pass --dev (the R0 dev window)")
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    db = te.client()
    candidates = load_candidates(db, te.dev_entities())
    usage = SQLAlchemyKnowledgeDataSource(db)
    guide = open(os.path.join(te.ROOT, jp.MOMENT.guide), encoding="utf-8").read()
    _, code = run_anchors(candidates, te.panel_script().judges(), usage.increment_api_call_count, guide,
                          te.OUT_DIR, os.path.join(te.OUT_DIR, CACHE_NAME))
    return code


if __name__ == "__main__":
    sys.exit(main())
