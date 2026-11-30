#!/usr/bin/env python3
"""
SYS-259 (#549, ADR-036 build lane 1/5): the entity timeline's nightly part with no model call -- event vectors,
syndication collapse and atoms -- with its crawl_log row (task 'timeline'). Run nightly by
scripts/run_scheduled_extraction.py after build_comentions, in its own process (the extraction process holds the
whole pipeline and this one loads the 2.2 GB encoder); by hand:

    venv\\Scripts\\python.exe scripts/build_timeline.py [--day 2026-11-28]

Exit codes: 0 built, 1 failed (the crawl_log row says why).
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

from newscrawler.core import timeline_build  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger("build_timeline")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="the entity timeline's nightly atoms (SYS-259)")
    parser.add_argument("--day", type=date.fromisoformat, help="the window's last day (default: today, WIB)")
    args = parser.parse_args(argv)
    try:
        counts = timeline_build.run(SQLAlchemyClient(), args.day)
    except Exception:  # noqa: BLE001 -- recorded in crawl_log by timeline_build.run
        logger.exception("timeline build failed")
        return 1
    print("timeline: %d articles, %d groups, %d atoms" % counts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
