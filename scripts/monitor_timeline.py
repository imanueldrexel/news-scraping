#!/usr/bin/env python3
r"""
SYS-263 (#553, ADR-036 build lane 5/5): weekly live monitor of production timeline moments.

Samples 100 non-singleton shown moments from Postgres (read-only), grades them with the frozen `MOMENT`
two-family panel (`eval:` usage, <= $0.05), prints each judge's pure rate beside the strict AND and its
one-sided 95% Wilson lower bound, sends the line to Telegram, records `crawl_log` (`task='timeline_monitor'`),
and writes `timeline_off.flag` at the repo root when LB < 0.75.

    venv\Scripts\python.exe scripts/monitor_timeline.py --once [--seed 202649]

Windows Task Scheduler (weekly Sunday 06:00 WIB, "NewsAggregator Timeline Monitor"):
    schtasks /Create /TN "NewsAggregator Timeline Monitor" /SC WEEKLY /D SUN /ST 06:00 ^
        /TR "<repo>\venv\Scripts\python.exe <repo>\scripts\monitor_timeline.py --once"
"""
import argparse
import logging
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core import timeline_monitor  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger("monitor_timeline")


def _notify(message: str) -> None:
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from notify_telegram import redact, send
    try:
        send(message)
    except Exception as e:  # noqa: BLE001
        logger.warning("Telegram notification failed: %s: %s", type(e).__name__, redact(e))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Weekly live monitor for production timeline moments (SYS-263)")
    parser.add_argument("--once", action="store_true", help="Run one 100-moment audit and exit")
    parser.add_argument("--seed", type=int, default=None, help="Deterministic sample seed (default: ISO week YYYYWW)")
    args = parser.parse_args(argv)

    client = SQLAlchemyClient()
    try:
        res = timeline_monitor.run_monitor(client, seed=args.seed, notify=_notify)
    except Exception:  # noqa: BLE001 -- failure recorded in crawl_log
        logger.exception("timeline monitor failed")
        return 1

    print(res.line)
    ok = res.n > 0 and res.unjudged == 0 and res.spend_usd <= timeline_monitor.MAX_SPEND_USD
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
