"""SYS-256 (#544, ADR-036 E3): the price of the floor timeline.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r9_floor.py --dev

The floor timeline's rows are the entity's central articles (timeline_eval.load_rows) that survive `evorg2`
(event_atoms.filter_evorg2), collapsed by SYS-236's MinHash rule (>= 0.8, +-24 h, earliest canonical). A group of
>= 2 articles is the only multi-article row. Over the R0 dev window the run prints the share of central articles
in a multi-article row, the frozen `moment` panel's purity of the multi-article rows (<= MAX_ROWS, seed SEED) with
its one-sided 95% Wilson lower bound, and rows per entity-month by tier, then PASS (bound >= PASS_BOUND),
FAIL, UNDERPOWERED (fewer than MIN_ROWS multi-article rows) or INCOMPLETE (a row left unjudged). The database is
read in a read-only transaction; usage is logged as eval:<model> only; spend is capped at MAX_USD; replies are
cached in this run's own file, never in reports/judge_panel. Writes reports/timeline_eval/r9_floor_dev.json.
Exit 0, 1 when any row is unjudged.
"""
import argparse
import json
import os
import random
import sys
import threading
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_panel_anchors as pa  # noqa: E402

from newscrawler.core import event_atoms, judge_panel as jp, syndication  # noqa: E402

SEED, MAX_ROWS, MIN_ROWS, MAX_USD = 20261124, 100, 58, 0.25
PASS_BOUND = 0.90
MAX_MEMBERS = 8                 # a large group is shown by its earliest members (the prompt stays bounded)
REPORT_NAME, CACHE_NAME = "r9_floor_dev.json", "r9_floor_cache.jsonl"
TIERS = ("top", "mid", "tail")


class FloorRow(NamedTuple):
    canonical: te.Row           # the earliest member
    members: Sequence           # earliest first
    n_articles: int
    n_outlets: int


def build_floor_rows(rows: Sequence[te.Row], event_types: Dict[int, Optional[str]]) -> List[FloorRow]:
    """One row per copy group of the articles that survive `evorg2`; a singleton is a row of one."""
    kept = event_atoms.filter_evorg2(rows, event_types)
    by_id = {r.sitemap_id: r for r in kept}
    groups = syndication.collapse([te.syndication_article(r) for r in kept], rule="minhash")
    return [FloorRow(by_id[g.canonical.sitemap_id], [by_id[m.sitemap_id] for m in g.members], g.n_articles,
                     g.n_outlets) for g in groups]


def load_floor_dataset(db, entities: Sequence[dict]) -> Tuple[Dict[int, tuple], Dict[int, Optional[str]]]:
    """({entity_id: (entity, central rows)}, {sitemap_id: event_type}), read in a READ ONLY transaction."""
    from sqlalchemy import text
    rows_by_entity: Dict[int, tuple] = {}
    event_types: Dict[int, Optional[str]] = {}
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for e in entities:
            rows_by_entity[e["entity_id"]] = (e, te.load_rows(session, e["entity_id"]))
        sids = sorted({r.sitemap_id for _, rows in rows_by_entity.values() for r in rows})
        if sids:
            for sid, et in session.execute(
                    text("SELECT sitemap_id, min(event_type) FROM entity_mentions "
                         "WHERE sitemap_id = ANY(:ids) GROUP BY sitemap_id"), {"ids": sids}):
                event_types[int(sid)] = et
    return rows_by_entity, event_types


def _item(entity: str, row: FloorRow) -> dict:
    """The panel's view of a row; dates are shown in WIB, as the rows are grouped by publication time."""
    return {"entity": entity, "members": [te.panel_article(m._replace(published_at=m.published_at.astimezone(pa.WIB)))
                        for m in row.members[:MAX_MEMBERS]]}


def _status(n_multi: int, incomplete: Sequence, lower: float) -> str:
    if incomplete:
        return "INCOMPLETE"
    if n_multi < MIN_ROWS:
        return "UNDERPOWERED"
    return "PASS" if lower >= PASS_BOUND else "FAIL"


def run_floor(rows_by_entity: Dict[int, tuple], event_types: Dict[int, Optional[str]], judges: Sequence,
              log_usage: Callable, guide_text: str, out_dir: str, cache_path: str, max_usd: float = MAX_USD,
              seed: int = SEED) -> Tuple[dict, int]:
    """(report, exit code); the report is written even when a row is unjudged (exit 1)."""
    central = 0
    floor: Dict[int, List[FloorRow]] = {}
    for eid, (_, rows) in sorted(rows_by_entity.items()):
        central += len(rows)
        floor[eid] = build_floor_rows(rows, event_types)
    multi = [(eid, r) for eid, rows in floor.items() for r in rows if r.n_articles >= 2]
    in_multi = sum(r.n_articles for _, r in multi)
    survivors = sum(r.n_articles for rows in floor.values() for r in rows)
    months = te.WINDOW_DAYS / 30
    per_month = {}
    for tier in TIERS:
        eids = [eid for eid, (e, _) in rows_by_entity.items() if e["tier"] == tier]
        n_rows = sum(len(floor[eid]) for eid in eids)
        n_multi = sum(r.n_articles >= 2 for eid in eids for r in floor[eid])
        per_month[tier] = {"entities": len(eids),
                           "all": n_rows / (len(eids) * months) if eids else 0.0,
                           "multi": n_multi / (len(eids) * months) if eids else 0.0}

    keyed = {f"r9|{eid}|{r.canonical.sitemap_id}|{r.n_articles}": (rows_by_entity[eid][0]["name"], r)
             for eid, r in multi}
    sample = random.Random(seed).sample(sorted(keyed), min(MAX_ROWS, len(keyed)))
    items = {k: _item(*keyed[k]) for k in sample}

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

    panel = jp.Panel(jp.MOMENT, judges, pa.eval_only_logger(locked_usage), guide_text, cache, remember)
    panel._lock = lock
    # a row already started may still finish: stop early enough that the started ones cannot pass max_usd
    verdicts, _, stopped = te.judge_all_parallel(panel, items, max_usd - pa.WORKERS * pa.ITEM_COST_CEILING,
                                                 pa.WORKERS)
    incomplete = [k for k in items if k not in verdicts]
    pure = sum(v.label == "pure" for v in verdicts.values())
    n = len(verdicts)
    lower = 1.0 - jp.wilson_upper(n - pure, n) if n else 0.0
    status = _status(len(multi), incomplete, lower)
    report = {
        "seed": seed, "central_articles": central, "articles_after_evorg2": survivors,
        "rows": sum(len(rows) for rows in floor.values()), "multi_rows": len(multi),
        "articles_in_multi_rows": in_multi,
        "share_central": in_multi / central if central else 0.0,
        "share_after_evorg2": in_multi / survivors if survivors else 0.0,
        "purity": {"pure": pure, "n": n, "rate": pure / n if n else 0.0, "lower": lower, "bar": PASS_BOUND},
        "rows_per_entity_month": per_month, "status": status, "incomplete": incomplete,
        "stopped": stopped, "spend_usd": round(panel.spent, 6),
        "not_pure": {k: v.reason for k, v in verdicts.items() if v.label != "pure"},
    }
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, REPORT_NAME)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"central articles {central}; after evorg2 {survivors}; floor rows {report['rows']}, "
          f"multi-article {len(multi)}")
    print(f"share of central articles in a multi-article row: {in_multi}/{central} = {report['share_central']:.3f} "
          f"({report['share_after_evorg2']:.3f} of the {survivors} after evorg2)")
    print(f"panel purity of {n} multi-article rows: {pure}/{n} = {report['purity']['rate']:.3f}, "
          f"one-sided 95% Wilson lower bound {lower:.3f} [>= {PASS_BOUND:.2f}]")
    for tier, m in per_month.items():
        print(f"rows per entity-month, {tier} ({m['entities']} entities): {m['all']:.2f} all, {m['multi']:.2f} multi")
    for key in incomplete:
        print(f"INCOMPLETE {key}")
    print(f"{status}; spend ${panel.spent:.4f} (eval:<model>); wrote {path}")
    return report, 1 if incomplete else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-256: the floor timeline's share grouped and purity.")
    parser.add_argument("--dev", action="store_true", help="run on the R0 dev window")
    if not parser.parse_args().dev:
        raise SystemExit("pass --dev (the R0 dev window)")
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    db = te.client()
    rows_by_entity, event_types = load_floor_dataset(db, te.dev_entities())
    guide = open(os.path.join(te.ROOT, jp.MOMENT.guide), encoding="utf-8").read()
    _, code = run_floor(rows_by_entity, event_types, te.panel_script().judges(),
                        SQLAlchemyKnowledgeDataSource(db).increment_api_call_count, guide, te.OUT_DIR,
                        os.path.join(te.OUT_DIR, CACHE_NAME))
    return code


if __name__ == "__main__":
    sys.exit(main())
