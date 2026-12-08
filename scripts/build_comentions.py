#!/usr/bin/env python3
"""
SYS-228 (#500, ADR-034 §8): rebuild entity_comentions from the last 90 days of entity_mentions, with its crawl_log
row (task 'comentions'). Run nightly by scripts/run_scheduled_extraction.py after extract_knowledge, in its own
process (the extraction process holds the whole pipeline); by hand:

    venv\\Scripts\\python.exe scripts/build_comentions.py

SQL only: no model, no FAISS. Exit codes: 0 built, 1 failed (the crawl_log row says why).
"""
import logging
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core import comentions  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger("build_comentions")


def main() -> int:
    try:
        count = comentions.run(SQLAlchemyClient())
    except Exception:  # noqa: BLE001 -- recorded in crawl_log by comentions.run
        logger.exception("co-mention build failed")
        return 1
    print("co-mentions: %d pairs" % count)
    return 0


if __name__ == "__main__":
    sys.exit(main())
