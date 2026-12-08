#!/usr/bin/env python3
"""SYS-284 (#593, ADR-040 Phase 0) AC4: cold `DocFrequency` timing (`fts_lexeme_df` vs live `_count`).

    venv\\Scripts\\python.exe scripts/experiments/time_doc_frequency.py --cold

Looks up 50 frozen Indonesian words outside `pg_stats`'s `most_common_elems` in a fresh
process, comparing `fts_lexeme_df` lookup timing against the live `COUNT` fallback.
"""
import argparse
import os
import statistics
import sys
import time
from typing import List

from sqlalchemy import text

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.path.join(REPO_ROOT, ".env"))

from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402
from newscrawler.web.keywords import DocFrequency  # noqa: E402


FROZEN_WORDS = (
    "danantara", "dividen", "sritex", "impor", "obligasi",
    "emiten", "buyback", "tambang", "nikel", "batubara",
    "migas", "smelter", "hilirisasi", "telkom", "garuda",
    "antam", "indofood", "mandiri", "bni", "bri",
    "bca", "bpk", "bps", "apbn", "tarif",
    "subsidi", "pln", "pelabuhan", "bandara", "properti",
    "otomotif", "asuransi", "fintech", "startup", "logistik",
    "sanksi", "suspensi", "akuisisi", "merger", "restrukturisasi",
    "utang", "defisit", "surplus", "resesi", "stagflasi",
    "likuiditas", "moneter", "fiskal", "devisa", "sukuk",
)

P95_GATE_MS = 5.0


def _p95(values: List[float]) -> float:
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(0.95 * (len(s) - 1) + 0.999999)))
    return s[idx]


def _summary(label: str, values: List[float]) -> str:
    return (
        f"{label}: min={min(values):.2f} ms, median={statistics.median(values):.2f} ms, "
        f"p95={_p95(values):.2f} ms, max={max(values):.2f} ms"
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cold", action="store_true", help="Cold lookup timing over the 50 frozen words")
    args = ap.parse_args(argv)
    del args

    client = SQLAlchemyClient()
    with client.get_session() as session:
        exists = session.execute(text("SELECT to_regclass('fts_lexeme_df') IS NOT NULL")).scalar()
        if not exists:
            print("SYS-284: fts_lexeme_df table does not exist (apply migrate_fts_lexeme_df.sql first)", file=sys.stderr)
            return 2
        n_rows = session.execute(text("SELECT COUNT(*) FROM fts_lexeme_df")).scalar() or 0
        if n_rows <= 0:
            print("SYS-284: fts_lexeme_df is empty (run scripts/build_fts_lexeme_df.py first)", file=sys.stderr)
            return 2

    dfq = DocFrequency(client)
    dfq._reload()
    in_common = [w for w in FROZEN_WORDS if w in dfq._common]
    if in_common:
        print(f"SYS-284: frozen word(s) drifted into pg_stats common list: {in_common}", file=sys.stderr)
        return 2

    table_ms: List[float] = []
    for w in FROZEN_WORDS:
        t0 = time.perf_counter()
        dfq.get([w])
        table_ms.append((time.perf_counter() - t0) * 1000.0)

    count_ms: List[float] = []
    for w in FROZEN_WORDS:
        t0 = time.perf_counter()
        dfq._count([w])
        count_ms.append((time.perf_counter() - t0) * 1000.0)

    print(f"fts_lexeme_df rows={n_rows}, frozen_words={len(FROZEN_WORDS)}")
    print(_summary("count path (_count)", count_ms))
    print(_summary("table path (fts_lexeme_df)", table_ms))
    p95_table = _p95(table_ms)
    passed = p95_table < P95_GATE_MS
    print(f"GATE (< {P95_GATE_MS:.1f} ms p95): {'PASS' if passed else 'FAIL'} ({p95_table:.2f} ms)")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
