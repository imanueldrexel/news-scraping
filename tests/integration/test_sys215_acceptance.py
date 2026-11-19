"""SYS-215 (#484): scripts/merge_entities.py clears a ticker that listed_companies does not list.

Fixture: SYS-117's listed company (the anchor, so --apply runs) plus three organisation rows holding the
unlisted ticker SYZZ, two of them mentioned by one article."""
import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from tests.integration import test_sys117_acceptance as sys117  # noqa: E402
from tests.integration.test_sys117_acceptance import client, world  # noqa: E402,F401  (fixtures)

SOURCE = "SYS215"
FOREIGN = "SYZZ"


def _clean(c):
    with c.get_session() as s:
        ids = "SELECT entity_id FROM entities WHERE normalized_name LIKE '%sys215%'"
        s.execute(text(f"DELETE FROM entity_ticker_removals WHERE entity_id IN ({ids})"))
        s.execute(text(f"DELETE FROM entity_mentions WHERE entity_id IN ({ids}) OR source = :s"), {"s": SOURCE})
        s.execute(text(f"DELETE FROM entity_aliases WHERE entity_id IN ({ids})"))
        s.execute(text("DELETE FROM entities WHERE normalized_name LIKE '%sys215%'"))
        s.execute(text("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources=:s)"),
                  {"s": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :s"), {"s": SOURCE})
        s.commit()


def _batches(c):
    with c.get_session() as s:
        return {r[0] for r in s.execute(text(
            "SELECT batch_id FROM entity_ticker_removals WHERE undone_at IS NULL UNION "
            "SELECT batch_id FROM entity_merges WHERE undone_at IS NULL"))}


@pytest.fixture
def foreign(client, world):  # noqa: F811
    """-> the three SYZZ holders; the article mentions apple and maps. Teardown undoes this test's batches,
    so other rows of the test DB that hold an unlisted ticker get it back."""
    _clean(client)
    before = _batches(client)
    with client.get_session() as s:
        holders = {k: sys117._entity(s, name, FOREIGN) for k, name in (
            ("apple", "Apple Sys215 Inc"), ("maps", "Apple Sys215 Maps"), ("store", "Apple Sys215 App Store"))}
        sid = s.execute(text("INSERT INTO sitemaps (headline, link, sources, posted_at) VALUES ('t', "
                             "'https://sys215.test/1', :s, 20261110) RETURNING sitemap_id"), {"s": SOURCE}).scalar()
        aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:i, 'x') "
                             "RETURNING articles_id"), {"i": sid}).scalar()
        for k in ("apple", "maps"):
            s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                           "VALUES (:e, :s, :a, '2026-11-10', :src)"),
                      {"e": holders[k], "s": sid, "a": aid, "src": SOURCE})
        s.commit()
    yield holders
    for batch in sorted(_batches(client) - before):
        sys117._script().main(["--undo-batch", batch])
    _clean(client)


def _mentions(c, ids):
    with c.get_session() as s:
        return sorted(tuple(r) for r in s.execute(text(
            "SELECT entity_id, sitemap_id FROM entity_mentions WHERE entity_id = ANY(:i)"), {"i": list(ids)}))


def test_ac1_apply_leaves_at_most_one_holder_of_an_unlisted_ticker(client, foreign):
    mentions_before = _mentions(client, foreign.values())
    assert sys117._script().main(["--apply"]) == 0
    with client.get_session() as s:
        holders = s.execute(text("SELECT entity_id FROM entities WHERE ticker = :t"), {"t": FOREIGN}).fetchall()
        assert len(holders) <= 1
        assert s.execute(text("SELECT count(*) FROM entities WHERE entity_id = ANY(:i)"),
                         {"i": list(foreign.values())}).scalar() == 3     # names stay: cleared, not merged
    after = _mentions(client, foreign.values())
    assert after == mentions_before and len(after) == len(set(after))     # every mention kept, once per article


def test_ac2_undo_batch_restores_the_snapshot_row_for_row(client, foreign):
    before = sys117._snapshot(client)
    assert sys117._script().main(["--apply"]) == 0
    with client.get_session() as s:
        batch = s.execute(text("SELECT DISTINCT batch_id FROM entity_ticker_removals WHERE entity_id = ANY(:i) "
                               "AND undone_at IS NULL"), {"i": list(foreign.values())}).scalar()
    assert batch is not None, "the unlisted ticker was not cleared through entity_ticker_removals"
    assert sys117._script().main(["--undo-batch", batch]) == 0
    assert sys117._snapshot(client) == before


def test_ac3_listed_company_outcome_is_unchanged(client, world, foreign):  # noqa: F811
    sys117.test_ac2_apply_folds_the_variants_into_one_entity(client, world)
