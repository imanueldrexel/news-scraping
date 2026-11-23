"""QA 2026-11-23b, SYS-229: which KSEI holders (latest as_of) look like Danantara / TASPEN / ASABRI, and does
NOT_GROUP_HOLDERS catch them? Read-only."""
from dotenv import load_dotenv
load_dotenv()
from sqlalchemy import text
from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.link_graph import NOT_GROUP_HOLDERS
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

with SQLAlchemyClient().get_session() as s:
    rows = s.execute(text(
        "SELECT h.entity_id, h.name, count(*) n, max(r.stake_pct) mx FROM entity_relations r "
        "JOIN entities h ON h.entity_id = r.subject_id WHERE r.source='ksei' "
        "AND r.as_of = (SELECT max(as_of) FROM entity_relations WHERE source='ksei') "
        "AND (h.name ILIKE '%danantara%' OR h.name ILIKE '%taspen%' OR h.name ILIKE '%asabri%' "
        "OR h.name ILIKE '%negara republik%' OR h.name ILIKE '%pemerintah%') "
        "GROUP BY 1,2 ORDER BY n DESC")).fetchall()
n = EntityNormalizer()
for r in rows:
    print(r.entity_id, repr(r.name), "edges", r.n, "max", float(r.mx), "norm", repr(n.normalize(r.name)),
          "EXCLUDED" if n.normalize(r.name) in NOT_GROUP_HOLDERS else "kept")
