"""QA OPS-65 AC3 (2026-12-08): replay the 12-07 05:30 health check's notification decision.

Read-only. The scheduled task keeps no stdout, so this rebuilds what it sent:
the saved crawler_health/<date>.json report + exit code 1 -> decide_notification,
and the trigger line from the newest crawl_memory row that existed at that time.
"""
import json
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "scripts"))
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(REPO, ".env"))
import run_scheduled_health_check as hc  # noqa: E402
from newscrawler.tools.memory_monitor import adr040_trigger_line  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

day = sys.argv[1] if len(sys.argv) > 1 else "2026-12-07"
report = json.load(open(os.path.join(REPO, "crawler_health", f"{day}.json"), encoding="utf-8"))
decision = hc.decide_notification(1, report, hc.HEALTH_ALERT_ON_NO_CHANGE)
print(f"{day} report generated_at={report['generated_at']} unhealthy={report['unhealthy']}")
print(f"decide_notification(rc=1) -> send={decision['send']} reason={decision['reason']!r}")

url = "postgresql://%s:%s@%s:%s/newsaggregator" % (
    os.getenv("POSTGRES_DB_USER", "postgres"), os.getenv("POSTGRES_DB_PASS", "postgres"),
    os.getenv("POSTGRES_DB_HOST", "localhost"), os.getenv("POSTGRES_DB_PORT", "5431"))
with create_engine(url).connect() as c:
    c.execute(text("SET TRANSACTION READ ONLY"))
    row = c.execute(text(
        "SELECT log_id, error_msg FROM crawl_log WHERE task='crawl_memory' AND status='completed' "
        "AND finished_at < CAST(:t AS timestamp) - interval '7 hours' ORDER BY log_id DESC LIMIT 1"),
        {"t": report["generated_at"]}).fetchone()
print(f"newest crawl_memory row before the check: {tuple(row) if row else None}")
peak = float(row[1].split("peak_total_gb=")[1].split()[0]) if row else None
print(f"line the check printed/sent: {adr040_trigger_line(peak)}")
print(f"line now (_adr040_trigger_line on prod): {hc._adr040_trigger_line()}")
