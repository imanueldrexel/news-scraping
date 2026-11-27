#!/usr/bin/env python3
"""
SYS-226 (#498, ADR-034 §4): the LLM tie-break for batch 1's tie queue (data/wikidata/tie_queue.jsonl, SYS-224).

A pair is a queued entity and a same-type entity named by a label or alias of one of its Wikidata candidates
(Gerindra / Partai Gerindra, The Fed / Federal Reserve) that SYS-225's keys and rules do not already group. A
single-word PERSON is in no pair: it is never merged globally (ADR-034 §6). Each pair is judged by
`core.entity_tiebreak`; nothing is merged here.

    venv\\Scripts\\python.exe scripts/tiebreak_entities.py --sample 200 --seed 20261121   # the pilot (AC3)
    venv\\Scripts\\python.exe scripts/tiebreak_entities.py                                # the whole queue

Writes <out>/candidates.jsonl (complete `same` answers), <out>/review.jsonl (everything else, with the reason) and
<out>/handcheck.csv (the `same` answers, for the owner's check). Reads the database; writes only api_usage_log
(kb:<model>). A model-judged merge goes to SYS-225's apply only after the pilot's hand check reaches 0.95.
Exit codes: 0 ok, 1 no provider is configured.
"""
import argparse
import csv
import importlib.util
import json
import os
import random
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.core.constants import OPENAI_MODEL  # noqa: E402
from newscrawler.core.entity_normalizer import EntityNormalizer  # noqa: E402
from newscrawler.core.entity_tiebreak import HEADLINES, Pair, PairEntity, TieBreaker  # noqa: E402
from newscrawler.core.extraction_provider import build_provider  # noqa: E402
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (  # noqa: E402,E501
    SQLAlchemyKnowledgeDataSource,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

TIE_QUEUE = os.path.join(ROOT, "data", "wikidata", "tie_queue.jsonl")
OUT_DIR = os.path.join(ROOT, "reports", "SYS-226-tiebreak")
BATCH_TOP = 500
_normalize = EntityNormalizer().normalize


def _merge_entities():
    spec = importlib.util.spec_from_file_location("merge_entities", os.path.join(ROOT, "scripts", "merge_entities.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _single_word_person(entity_type: str, normalized: str) -> bool:
    return entity_type == "PERSON" and len(normalized.split()) < 2


def build_pairs(entities, groups, tie_rows):
    """(queued entity, partner) pairs, once each, that no SYS-225 group already holds together."""
    group_of = {e.entity_id: i for i, g in enumerate(groups) for e in [g.survivor] + g.merged}
    by_name = defaultdict(list)
    for e in entities:
        if e.mentions and not _single_word_person(e.entity_type, e.normalized_name):
            by_name[(e.entity_type, e.normalized_name)].append(e)
    by_id = {e.entity_id: e for e in entities}
    pairs, seen = [], set()
    for row in tie_rows:
        queued = by_id.get(row["entity_id"])
        if queued is None or queued.normalized_name != row["normalized_name"] or \
                _single_word_person(queued.entity_type, queued.normalized_name):
            continue
        names = sorted({_normalize(n) for c in row["candidates"] for n in c["labels"] + c["aliases"]})
        for name in names:
            for other in by_name.get((queued.entity_type, name), []):
                key = tuple(sorted((queued.entity_id, other.entity_id)))
                if other.entity_id == queued.entity_id or key in seen or \
                        group_of.get(other.entity_id, -1) == group_of.get(queued.entity_id, -2):
                    continue
                seen.add(key)
                pairs.append((queued, other, row["reason"]))
    return pairs


def headlines(session, entity_ids):
    rows = session.execute(text(
        "SELECT e.id, h.headline FROM unnest(CAST(:ids AS bigint[])) AS e(id) CROSS JOIN LATERAL ("
        "SELECT s.headline FROM entity_mentions m JOIN sitemaps s ON s.sitemap_id = m.sitemap_id "
        "WHERE m.entity_id = e.id ORDER BY m.posted_at DESC NULLS LAST, m.sitemap_id DESC LIMIT :n) h"),
        {"ids": sorted(entity_ids), "n": HEADLINES}).fetchall()
    out = defaultdict(list)
    for r in rows:
        out[r.id].append(r.headline)
    return out


def write_handcheck(candidates, out_dir: str) -> None:
    with open(os.path.join(out_dir, "handcheck.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["a_id", "a", "a_mentions", "b_id", "b", "b_mentions", "queue_reason", "model reason",
                    "correct (y/n)"])
        for c in candidates:
            w.writerow([c["a"]["entity_id"], c["a"]["name"], c["a"]["mentions"], c["b"]["entity_id"], c["b"]["name"],
                        c["b"]["mentions"], c["queue_reason"], c["reason"], ""])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sample", type=int, help="Judge only this many pairs, drawn with --seed (the pilot)")
    parser.add_argument("--seed", type=int, default=20261121)
    parser.add_argument("--out", default=OUT_DIR, help="Directory for candidates / review / handcheck")
    args = parser.parse_args(argv)

    provider = build_provider(model=OPENAI_MODEL, reasoning_effort="none")
    if provider is None:
        print("no extraction provider configured (KNOWLEDGE_LLM_PROVIDER and its key)")
        return 1
    client = SQLAlchemyClient()
    merge_entities = _merge_entities()
    with client.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        entities = merge_entities.load_entities(session)
        groups = merge_entities.batch_plan(session, BATCH_TOP)
        with open(TIE_QUEUE, encoding="utf-8") as f:
            raw = build_pairs(entities, groups, [json.loads(line) for line in f])
        raw.sort(key=lambda p: (p[0].entity_id, p[1].entity_id))     # the draw must not hang on row order
        if args.sample:
            raw = random.Random(args.seed).sample(raw, min(args.sample, len(raw)))
        heads = headlines(session, {e.entity_id for a, b, _ in raw for e in (a, b)})
    pairs = [Pair(*(PairEntity(e.entity_id, e.name, e.entity_type, e.mentions, heads[e.entity_id]) for e in (a, b)),
                  reason) for a, b, reason in raw]
    print("pairs to judge: %d" % len(pairs))
    candidates, review = TieBreaker(SQLAlchemyKnowledgeDataSource(client), provider).run(pairs, args.out)
    write_handcheck(candidates, args.out)
    reasons = defaultdict(int)
    for r in review:
        reasons[r["reason"].split(":")[0]] += 1
    print("same: %d, to the owner: %d (%s); files in %s" % (
        len(candidates), len(review), ", ".join("%s %d" % kv for kv in sorted(reasons.items())), args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
