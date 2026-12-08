#!/usr/bin/env python3
"""SYS-284 (#593, ADR-040 Phase 0): rebuild `fts_lexeme_df` from L2 chunks via `ts_stat`,
with its `crawl_log` row (task `fts_lexeme_df`). Run nightly by `scripts/run_scheduled_extraction.py`.

    venv\\Scripts\\python.exe scripts/build_fts_lexeme_df.py

SQL only: no model, no FAISS. Exit codes: 0 built, 1 failed (the `crawl_log` row says why).
"""
import logging
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core import fts_lexeme_df  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger("build_fts_lexeme_df")


def main() -> int:
    try:
        count = fts_lexeme_df.run(SQLAlchemyClient())
    except Exception:  # noqa: BLE001 -- recorded in crawl_log by fts_lexeme_df.run
        logger.exception("fts_lexeme_df build failed")
        return 1
    print("fts_lexeme_df: %d lexemes" % count)
    return 0


if __name__ == "__main__":
    sys.exit(main())
