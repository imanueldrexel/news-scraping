#!/usr/bin/env python3
r"""
SYS-122 (#299): run the link job (task=extract_links) once, without loading FAISS or the news filter.

    venv\Scripts\python.exe scripts/extract_links.py              # until the queue is empty or a stop fires
    venv\Scripts\python.exe scripts/extract_links.py --limit 300  # at most 300 articles (the pilot, SYS-123)

It writes entity_relations and the articles' link state on the database in .env, and spends from
LINKS_DAILY_COST_LIMIT_USD; the crawl_log row (task extract_links) says what it spent and why it stopped.
Not scheduled: OPS-48.

Exit codes: 0 ran (a budget, peak-window or empty-queue stop is normal), 1 failed.
"""
import argparse
import logging
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(REPO_ROOT, ".env"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("extract_links")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=None, help="try at most N articles")
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")

    from newscrawler.application.links_app import build_links_repo, run_logged
    try:
        result = run_logged(build_links_repo(), args.limit)
    except Exception as e:  # noqa: BLE001 -- crawl_log already has the failed row
        logger.error(f"extract_links failed: {type(e).__name__}: {e}")
        return 1
    print(result.note())
    return 0


if __name__ == "__main__":
    sys.exit(main())
