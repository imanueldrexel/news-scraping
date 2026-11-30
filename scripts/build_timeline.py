#!/usr/bin/env python3
"""
SYS-259 (#549, ADR-036 build lane 1/5): the entity timeline's nightly part -- event vectors, syndication collapse
and atoms -- with its crawl_log row (task 'timeline'); SYS-260 (#550): the atoms are joined into moments by the
cached pair judge (`event_judge.for_night`, capped at TIMELINE_DAILY_COST_LIMIT_USD). Run nightly by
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

from newscrawler.core import event_judge, timeline_build  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger("build_timeline")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="the entity timeline's nightly atoms and moments (SYS-259, SYS-260)")
    parser.add_argument("--day", type=date.fromisoformat, help="the window's last day (default: today, WIB)")
    args = parser.parse_args(argv)
    client = SQLAlchemyClient()
    try:
        counts = timeline_build.run(client, args.day, judge=event_judge.for_night(client))
    except Exception:  # noqa: BLE001 -- recorded in crawl_log by timeline_build.run (or the judge never started)
        logger.exception("timeline build failed")
        return 1
    print(f"timeline: {counts.articles} articles, {counts.groups} groups, {counts.atoms} atoms, "
          f"{counts.moments} moments, {counts.judge_calls} judge calls (${counts.spend_usd:.4f})"
          + (f"; judge stopped: {counts.stopped}" if counts.stopped else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
