#!/usr/bin/env python3
"""
SYS-259 (#549, ADR-036 AC2): `core.entity_central` and the research loader `timeline_eval.load_rows` must list the same
central articles. For each of dev A's entities (reports/timeline_eval/dev_entities.json) compare the two sitemap-id
sets over the research window; exit 0 when all are identical, 1 on any difference.

    venv\Scripts\python.exe scripts/check_entity_central_parity.py

Read-only on the database.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts", "experiments"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))

import timeline_eval as te  # noqa: E402

from newscrawler.core import entity_central  # noqa: E402


def main() -> int:
    entities = te.dev_entities()
    db = te.client()
    bad = 0
    for e in entities:
        with db.get_session() as session:
            core = entity_central.central_sitemap_ids(session, e["entity_id"], te.WINDOW_DAYS)
            research = {r.sitemap_id for r in te.load_rows(session, e["entity_id"])}
        same = core == research
        bad += not same
        print("%-4s %-40s core=%d research=%d%s" % ("ok" if same else "DIFF", e["name"][:40], len(core), len(research),
                                                    "" if same else " only-core=%s only-research=%s" % (
                                                        sorted(core - research)[:5], sorted(research - core)[:5])))
    print("%d/%d entities identical" % (len(entities) - bad, len(entities)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
