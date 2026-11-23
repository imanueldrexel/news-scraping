"""SRC-47 (#157) AC3, changed by the owner 2026-11-23: replay the fix over the real soft-host URLs already stored.

    venv\Scripts\python.exe scripts/experiments/qa_20261123/src47_ac3_replay.py

Every OKEZONE sitemap row whose link is on a bola / sports / women / celebrity host goes through
OkezoneCrawler._get_branch_name_from_url (the category `_scrape` stores) and category_gate(.., "OKEZONE").
Exit 0 only when there is at least one such row and every one gets its host label and `deny` (a denied row is
settled `rejected_filter` before it is fetched: SYS-50, tests/unit/test_sitemap_terminal_state.py). Read-only."""
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.core.importance_filter import category_gate  # noqa: E402
from newscrawler.infrastructure.datasource.scrapers.okezone.okezone_crawler import OkezoneCrawler  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

SOFT_HOSTS = ("bola", "sports", "women", "celebrity")


def main() -> int:
    with SQLAlchemyClient().get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        links = session.execute(text(
            "SELECT link FROM sitemaps WHERE sources = 'OKEZONE' AND link ~ :p"),
            {"p": r"^https?://(%s)\.okezone" % "|".join(SOFT_HOSTS)}).scalars().all()
    results, wrong = Counter(), []
    for link in links:
        host = link.split("//", 1)[1].split(".", 1)[0]
        category = OkezoneCrawler._get_branch_name_from_url(link)
        gate = category_gate(category, "OKEZONE") if category else None
        results[(host, category, gate)] += 1
        if category != host or gate != "deny":
            wrong.append((link, category, gate))
    for (host, category, gate), n in sorted(results.items()):
        print("%-10s -> category %-10s gate %-6s %4d" % (host, category, gate, n))
    for link, category, gate in wrong[:10]:
        print("WRONG", category, gate, link)
    ok = bool(links) and not wrong
    print("%s: %d soft-host rows, %d with the host label and deny" % (
        "PASS" if ok else "FAIL", len(links), len(links) - len(wrong)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
