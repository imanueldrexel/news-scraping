#!/usr/bin/env python3
"""
SYS-324 (#685, ADR-042): nightly scipy.sparse solver computing Leontief effective
indirect ownership (W_eff = W(I - W)^-1), elementary cycles of length <= 4, and
separated KSEI vs hub-damped SYS-320-cleaned co-mention PPR (alpha = 0.85).

Usage:
    venv\\Scripts\\python.exe scripts/build_conglomerate_graph.py --dry-run
    venv\\Scripts\\python.exe scripts/build_conglomerate_graph.py [--as-of YYYY-MM-DD]
"""
import argparse
import logging
import os
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv

load_dotenv(os.path.join(ROOT, ".env"))

import psycopg2  # noqa: E402

from newscrawler.core.conglomerate_graph import run_solver  # noqa: E402

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger("build_conglomerate_graph")


def _connect():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=os.getenv("POSTGRES_DB_PORT", 5431),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build Leontief effective ownership and separated PPR (SYS-324)")
    parser.add_argument("--dry-run", action="store_true", help="Read-only audit (transaction_read_only = on); write nothing")
    parser.add_argument("--as-of", type=date.fromisoformat, default=None, help="KSEI snapshot date (default: latest)")
    parser.add_argument("--alpha", type=float, default=0.85, help="PPR continuation probability (default: 0.85)")
    parser.add_argument("--top-k", type=int, default=20, help="Top-K neighbors per channel per seed (default: 20)")
    args = parser.parse_args(argv)

    conn = _connect()
    try:
        if args.dry_run:
            conn.set_session(readonly=True, autocommit=True)
        else:
            conn.autocommit = False

        summary = run_solver(
            conn,
            as_of=args.as_of,
            dry_run=args.dry_run,
            alpha=args.alpha,
            top_k=args.top_k,
        )
    except Exception:
        if not args.dry_run:
            conn.rollback()
        logger.exception("conglomerate graph build failed")
        return 1
    finally:
        conn.close()

    mode = "dry-run" if summary.dry_run else "applied"
    print(
        f"conglomerate_graph [{mode}] as_of={summary.as_of} "
        f"ksei_nodes={summary.n_ksei_nodes} ksei_edges={summary.n_ksei_edges} "
        f"comention_edges={summary.n_comention_edges} seeds={summary.n_seeds} "
        f"rho={summary.spectral_radius:.6f} residual={summary.residual:.3e} "
        f"iters={summary.iterations} cycles={summary.n_cycles} cycle_nodes={summary.n_cycle_nodes} "
        f"eff_rows={summary.n_effective_rows} ppr_rows={summary.n_ppr_rows} "
        f"runtime={summary.runtime_s:.2f}s peak_rss={summary.peak_rss_mb:.1f}MB"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
