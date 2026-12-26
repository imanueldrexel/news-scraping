#!/usr/bin/env python3
"""SYS-285 (#594, ADR-040 Phase 0) AC4: warm `QueryProcessor._fts_search` timing on the frozen questions.

    venv\\Scripts\\python.exe scripts/experiments/time_rag_fts.py --warm --label before   # on the code before SYS-285
    venv\\Scripts\\python.exe scripts/experiments/time_rag_fts.py --warm                  # after: prints both, gates p95

Each of the 50 questions in `reports/rag_latency/queries_v1.json` builds its keyword query
(`_keyword_query`, untimed) and runs the served FTS statement (`_fts_search`, timed): once to
warm, then 3 timed rounds. A run's timings and each question's chunk ids, in order, are saved to
`reports/rag_latency/fts_<label>.json`; `after` prints the saved `before` beside its own and
`ids identical N/50`. Gate: after p95 < 450 ms and no question's ids differing from `before`
(exit 1 otherwise). Postgres only: no model, no FAISS. A question whose FTS statement fails aborts
the run (exit 2), so a failure is never timed as a fast query; an `after` run with no `before` ids
to compare is not measured either (exit 2).

SYS-307 (#644): the `before` ids come from this script run in a tree of the baseline code (the
a0a8c30 script records none), on the same corpus: no crawl between the two runs. Copy this script
into an a0a8c30 scratch copy, run `--label before` there, then copy that copy's
`reports/rag_latency/fts_before.json` into the HEAD scratch copy before running `--warm` there.
"""
import argparse
import json
import logging
import os
import statistics
import sys
import time
from datetime import date
from typing import List

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.path.join(REPO_ROOT, ".env"))

from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402
from newscrawler.web import keywords  # noqa: E402
from newscrawler.web.filters import Filters  # noqa: E402
from newscrawler.web.query_processor import SEARCH_K, QueryProcessor  # noqa: E402

QUERIES = os.path.join(REPO_ROOT, "reports", "rag_latency", "queries_v1.json")
OUT = os.path.join(REPO_ROOT, "reports", "rag_latency", "fts_{}.json")
ROUNDS = 3
P95_GATE_MS = 450.0


class _Failures(logging.Handler):
    """`_fts_search` logs and returns [] on a failure; the run must not time that as a query."""
    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages: List[str] = []

    def emit(self, record):
        if "FTS search failed" in record.getMessage():
            self.messages.append(record.getMessage())


def _p95(values: List[float]) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]


def _summary(label: str, ms: List[float]) -> str:
    return (f"{label}: n={len(ms)} min={min(ms):.1f} ms median={statistics.median(ms):.1f} ms "
            f"p95={_p95(ms):.1f} ms max={max(ms):.1f} ms")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--warm", action="store_true", required=True, help="one warm-up round, then 3 timed rounds")
    ap.add_argument("--label", default="after", choices=("before", "after"))
    args = ap.parse_args(argv)

    failures = _Failures()
    log = logging.getLogger("newscrawler.web.query_processor")
    log.addHandler(failures)
    try:
        return _run(args.label, failures)
    finally:
        log.removeHandler(failures)


def _run(label: str, failures: _Failures) -> int:
    with open(QUERIES, encoding="utf-8") as fh:
        frozen = json.load(fh)
    today = date.fromisoformat(frozen["today"])

    qp = QueryProcessor(None, SQLAlchemyClient(), summarizer=None, usage=None, rewriter=None)
    cases = []
    for q in frozen["queries"]:
        kq = qp._keyword_query(q["query"])
        if kq is None:
            print(f"SYS-285: no keyword query for {q['query']!r} (df lookup failed or no content word)", file=sys.stderr)
            return 2
        cases.append((q["query"], kq, Filters(topic=q.get("topic"), days=q.get("days")),
                      keywords.recency_cue(q["query"]) is not None))

    per_question = {text_: [] for text_, *_ in cases}
    hits, ids = {}, {}
    for rnd in range(ROUNDS + 1):
        for text_, kq, filters, recent in cases:
            t0 = time.perf_counter()
            got = qp._fts_search(kq, SEARCH_K, filters, today, recent)
            ms = (time.perf_counter() - t0) * 1000.0
            if failures.messages:
                print(f"SYS-285: FTS failed on {text_!r}: {failures.messages[-1]}", file=sys.stderr)
                return 2
            hits[text_] = len(got)
            ids[text_] = [h["chunk_id"] for h in got]
            if rnd > 0:
                per_question[text_].append(ms)

    timings = [ms for v in per_question.values() for ms in v]
    with open(OUT.format(label), "w", encoding="utf-8") as fh:
        json.dump({"label": label, "queries": QUERIES, "rounds": ROUNDS, "today": frozen["today"],
                   "p95_ms": _p95(timings), "median_ms": statistics.median(timings),
                   "per_question_ms": per_question, "hits": hits, "ids": ids}, fh, ensure_ascii=False, indent=1)

    print(f"questions={len(cases)} rounds={ROUNDS} (after 1 warm-up) hits>0 on {sum(1 for n in hits.values() if n)}")
    before_path = OUT.format("before")
    moved, compared = [], False
    if label == "after" and not os.path.exists(before_path):
        print("no fts_before.json, so no chunk ids were compared: record --label before first")
    elif label == "after":
        with open(before_path, encoding="utf-8") as fh:
            before = json.load(fh)
        print(_summary("before (fts_before.json)", [ms for v in before["per_question_ms"].values() for ms in v]))
        changed = [t for t in hits if before["hits"].get(t) != hits[t]]
        print(f"hit counts equal to before on {len(hits) - len(changed)}/{len(hits)} questions"
              + (f"; differ: {changed}" if changed else ""))
        if "ids" in before:
            compared = True
            asked = list(ids) + [t for t in before["ids"] if t not in ids]
            moved = [t for t in asked if before["ids"].get(t) != ids.get(t)]
            print(f"ids identical {len(asked) - len(moved)}/{len(asked)}" + (f"; differ: {moved}" if moved else ""))
        else:
            print("fts_before.json holds no chunk ids, so none were compared: record --label before again")
    print(_summary(label, timings))
    if label == "before":
        return 0
    gate = f"GATE (FTS warm p95 < {P95_GATE_MS:.0f} ms)"
    if not compared:
        print(f"{gate}: NOT MEASURED, no ids compared ({_p95(timings):.1f} ms)")
        return 2
    passed = _p95(timings) < P95_GATE_MS and not moved
    print(f"{gate}: {'PASS' if passed else 'FAIL'} ({_p95(timings):.1f} ms"
          + (f"; ids differ on {len(moved)}" if moved else "") + ")")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
