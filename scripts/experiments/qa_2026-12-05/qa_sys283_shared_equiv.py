"""QA of SYS-283 (#592): does the smaller-first shared_articles return what the pre-fix query returned?

Read-only on prod. For a sample of entities (every entity with >= 20 mentions, random 150, seed 283) it builds
the rail's pairs exactly as the page does (store.comention_rail), runs the pre-fix SQL (657f2a1) and the live
EntityStore.shared_articles, and compares the per-pair article lists. Also prints the two data facts the rewrite
relies on: (entity_id, sitemap_id) duplicates in entity_mentions, and sitemaps whose mention rows disagree on posted_at.

    venv\\Scripts\\python.exe scripts/experiments/qa_2026-12-05/qa_sys283_shared_equiv.py
"""
import os
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
from dotenv import load_dotenv  # noqa: E402

load_dotenv()
from sqlalchemy import text  # noqa: E402

from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402
from newscrawler.web import entity_pages  # noqa: E402
from newscrawler.web.entity_pages import _ARTICLE_COLUMNS, _row, RAIL_LINKS, RAIL_SIZE  # noqa: E402

OLD_SQL = (
    f"SELECT x.other, {_ARTICLE_COLUMNS}, x.posted_at "
    "FROM unnest(CAST(:others AS bigint[])) AS t(other) "
    "CROSS JOIN LATERAL ("
    "  SELECT t.other, o.sitemap_id, o.posted_at FROM entity_mentions o "
    "  WHERE o.entity_id = t.other AND o.posted_at >= :since AND EXISTS ("
    "    SELECT 1 FROM entity_mentions m "
    "    WHERE m.entity_id = :id AND m.sitemap_id = o.sitemap_id)"
    "  ORDER BY o.posted_at DESC, o.sitemap_id DESC LIMIT :per_pair"
    ") x "
    "JOIN articles a ON a.sitemap_id = x.sitemap_id "
    "JOIN sitemaps s ON s.sitemap_id = x.sitemap_id "
    "ORDER BY x.posted_at DESC, s.sitemap_id DESC"
)


def old_shared(client, entity_id, others, since):
    with client.get_session() as s:
        rows = s.execute(text(OLD_SQL), {"id": entity_id, "others": list(others), "since": since,
                                         "per_pair": RAIL_LINKS}).fetchall()
    out = {}
    for r in rows:
        out.setdefault(r.other, []).append(_row(r, r.posted_at))
    return out


def main():
    client = SQLAlchemyClient()
    store = entity_pages.EntityStore(client)
    with client.get_session() as s:
        dup = s.execute(text("SELECT COUNT(*) FROM (SELECT entity_id, sitemap_id FROM entity_mentions "
                             "GROUP BY 1, 2 HAVING COUNT(*) > 1) d")).scalar()
        skew = s.execute(text("SELECT COUNT(*) FROM (SELECT sitemap_id FROM entity_mentions "
                              "GROUP BY 1 HAVING COUNT(DISTINCT posted_at) > 1) d")).scalar()
        ids = [r[0] for r in s.execute(text(
            "SELECT entity_id FROM entities WHERE mention_count >= 20 AND entity_type = ANY(:t) ORDER BY entity_id"),
            {"t": list(entity_pages.PAGE_TYPES)}).fetchall()]
    print(f"(entity_id, sitemap_id) groups with >1 mention row: {dup}")
    print(f"sitemaps whose mention rows disagree on posted_at: {skew}")
    rnd = random.Random(283)
    sample = rnd.sample(ids, min(150, len(ids)))
    since = date.today() - timedelta(days=entity_pages.WINDOW_DAYS) if hasattr(entity_pages, "WINDOW_DAYS") else None
    checked = same = 0
    diffs = []
    for eid in sample:
        ent = store.entity(eid)
        if ent is None:
            continue
        res = store.comention_rail(ent, RAIL_SIZE)
        if res.reason is not None or not res.entries:
            continue
        others = [p.entity_id for p in res.entries]
        s_since = since or (date.today() - timedelta(days=90))
        old = old_shared(client, eid, others, s_since)
        new = store.shared_articles(eid, others, s_since)
        checked += 1
        old_t = {k: [a.sitemap_id for a in v[:RAIL_LINKS]] for k, v in old.items()}
        new_t = {k: [a.sitemap_id for a in v[:RAIL_LINKS]] for k, v in new.items()}
        if old_t == new_t and old == new:
            same += 1
        else:
            diffs.append((eid, ent.name, {k: (old_t.get(k), new_t.get(k)) for k in set(old_t) | set(new_t)
                                          if old_t.get(k) != new_t.get(k)}))
    print(f"since used: {since or 'today-90 (no WINDOW_DAYS)'}")
    print(f"entities with a comention rail checked: {checked}; identical: {same}; differing: {len(diffs)}")
    for d in diffs[:10]:
        print("  DIFF", d)


if __name__ == "__main__":
    main()
