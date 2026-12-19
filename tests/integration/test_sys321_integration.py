"""SYS-321 (#681, ADR-041) AC1 integration test on newsaggregator_test:
seed split hub variants for Danantara, Andi Syamsuddin Arsyad/Haji Isam, Kementerian ATR/BPN,
and truncated TRIM (Trimegah Sekuritas Indonesia T), execute the Batch 2 merge runner,
verify each hub collapses to 1 canonical entity ID with every merged name in entity_aliases,
and verify undo_merges restores exact pre-merge rows."""
import importlib.util
import uuid
from pathlib import Path

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from newscrawler.core.entity_normalizer import EntityNormalizer  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "merge_entities.py"
SOURCE = "SYS321"
_normalize = EntityNormalizer().normalize

SEED_ENTITIES = [
    ("Danantara", "ORGANIZATION", None, 4),
    ("Danantara Indonesia", "ORGANIZATION", None, 3),
    ("Badan Pengelola Investasi (BPI) Danantara", "ORGANIZATION", None, 2),
    ("Danantara Monitor", "ORGANIZATION", None, 2),
    ("Wisma Danantara", "LOCATION", None, 2),
    ("Andi Syamsuddin Arsyad", "PERSON", None, 4),
    ("Haji Isam", "PERSON", None, 3),
    ("H Isam", "PERSON", None, 2),
    ("Isam", "PERSON", None, 1),
    ("Putri Haji Isam", "PERSON", None, 1),
    ("Kementerian Agraria dan Tata Ruang/Badan Pertanahan Nasional (ATR/BPN)", "ORGANIZATION", None, 4),
    ("Kementerian ATR/BPN", "ORGANIZATION", None, 3),
    ("Kantor Wilayah ATR/BPN Jawa Barat", "ORGANIZATION", None, 2),
    ("Trimegah Sekuritas Indonesia", "ORGANIZATION", None, 4),
    ("PT Trimegah Sekuritas Indonesia Tbk", "ORGANIZATION", None, 3),
    ("Trimegah Sekuritas Indonesia T", "ORGANIZATION", "TRIM", 2),
    ("PT Trimegah Bangun Persada Tbk", "ORGANIZATION", "NCKL", 3),
]
SEED_NAMES = [row[0] for row in SEED_ENTITIES]


def _script():
    spec = importlib.util.spec_from_file_location("merge_entities", str(SCRIPT))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _clean(client):
    ours = "SELECT entity_id FROM entities WHERE name = ANY(:n)"
    with client.get_session() as s:
        s.execute(text(f"DELETE FROM entity_merges WHERE survivor_id IN ({ours})"), {"n": SEED_NAMES})
        s.execute(text(f"DELETE FROM entity_ticker_removals WHERE entity_id IN ({ours})"), {"n": SEED_NAMES})
        s.execute(
            text(f"DELETE FROM entity_mentions WHERE entity_id IN ({ours}) OR source = :src"),
            {"n": SEED_NAMES, "src": SOURCE},
        )
        s.execute(
            text(f"DELETE FROM entity_aliases WHERE entity_id IN ({ours}) OR normalized_alias = ANY(:nn)"),
            {"n": SEED_NAMES, "nn": [_normalize(n) for n in SEED_NAMES]},
        )
        s.execute(text("DELETE FROM entities WHERE name = ANY(:n)"), {"n": SEED_NAMES})
        s.execute(
            text("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources = :src)"),
            {"src": SOURCE},
        )
        s.execute(text("DELETE FROM sitemaps WHERE sources = :src"), {"src": SOURCE})
        s.commit()


def _insert_mention(session, entity_id: int):
    sid = session.execute(
        text(
            "INSERT INTO sitemaps (headline, link, sources, posted_at) "
            "VALUES ('sys321', :link, :src, 20261219) RETURNING sitemap_id"
        ),
        {"link": f"https://sys321.test/{uuid.uuid4().hex}", "src": SOURCE},
    ).scalar()
    aid = session.execute(
        text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:sid, 'sys321 body') RETURNING articles_id"),
        {"sid": sid},
    ).scalar()
    session.execute(
        text(
            "INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
            "VALUES (:eid, :sid, :aid, '2026-12-19', :src)"
        ),
        {"eid": entity_id, "sid": sid, "aid": aid, "src": SOURCE},
    )


@pytest.fixture
def client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    c = SQLAlchemyClient()
    try:
        with c.get_session() as s:
            s.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    _clean(c)
    yield c
    _clean(c)


@pytest.fixture
def seeded(client):
    ids = {}
    with client.get_session() as s:
        for name, entity_type, ticker, mentions in SEED_ENTITIES:
            eid = s.execute(
                text(
                    "INSERT INTO entities (name, normalized_name, entity_type, ticker) "
                    "VALUES (:name, :nn, :et, :ticker) RETURNING entity_id"
                ),
                {"name": name, "nn": _normalize(name), "et": entity_type, "ticker": ticker},
            ).scalar()
            ids[name] = eid
            for _ in range(mentions):
                _insert_mention(s, eid)
            s.execute(
                text("UPDATE entities SET mention_count = :c WHERE entity_id = :e"),
                {"c": mentions, "e": eid},
            )
        s.commit()
    return ids


def _snapshot(client):
    with client.get_session() as s:
        return {
            t: [tuple(r) for r in s.execute(text(f"SELECT * FROM {t} ORDER BY 1")).fetchall()]
            for t in ("entities", "entity_mentions", "entity_aliases")
        }


def test_ac1_batch2_hubs_collapse_alias_and_undo_merges_exact_restore(client, seeded):
    before = _snapshot(client)

    me = _script()
    assert me.main(["--batch-manifest", "batch2_hubs", "--apply"]) == 0

    expected_survivors = {
        "Danantara Indonesia": "Danantara",
        "Badan Pengelola Investasi (BPI) Danantara": "Danantara",
        "Haji Isam": "Andi Syamsuddin Arsyad",
        "H Isam": "Andi Syamsuddin Arsyad",
        "Kementerian ATR/BPN": "Kementerian Agraria dan Tata Ruang/Badan Pertanahan Nasional (ATR/BPN)",
        "PT Trimegah Sekuritas Indonesia Tbk": "Trimegah Sekuritas Indonesia",
        "Trimegah Sekuritas Indonesia T": "Trimegah Sekuritas Indonesia",
    }
    untouched_names = [
        "Danantara Monitor",
        "Wisma Danantara",
        "Isam",
        "Putri Haji Isam",
        "Kantor Wilayah ATR/BPN Jawa Barat",
        "PT Trimegah Bangun Persada Tbk",
    ]

    with client.get_session() as s:
        for merged_name, survivor_name in expected_survivors.items():
            alias_target = s.execute(
                text("SELECT entity_id FROM entity_aliases WHERE normalized_alias = :nn"),
                {"nn": _normalize(merged_name)},
            ).scalar()
            assert alias_target == seeded[survivor_name], f"{merged_name!r} -> {alias_target}, expected {seeded[survivor_name]}"
            still_present = s.execute(
                text("SELECT count(*) FROM entities WHERE entity_id = :eid"),
                {"eid": seeded[merged_name]},
            ).scalar()
            assert still_present == 0

        for name in untouched_names:
            assert s.execute(text("SELECT count(*) FROM entities WHERE entity_id = :eid"), {"eid": seeded[name]}).scalar() == 1

        trim_ticker = s.execute(
            text("SELECT ticker FROM entities WHERE entity_id = :eid"),
            {"eid": seeded["Trimegah Sekuritas Indonesia"]},
        ).scalar()
        assert trim_ticker == "TRIM"

        survivor_ids = [seeded[name] for name in set(expected_survivors.values())]
        open_merges = s.execute(
            text(
                "SELECT merge_id, batch_id FROM entity_merges "
                "WHERE survivor_id = ANY(:sids) AND undone_at IS NULL ORDER BY merge_id"
            ),
            {"sids": survivor_ids},
        ).fetchall()

    assert len(open_merges) == len(expected_survivors)
    batch_ids = {r.batch_id for r in open_merges}
    assert len(batch_ids) == 1
    batch_id = next(iter(batch_ids))

    with client.get_session() as s:
        undone = me.undo_merges(s, batch_id, [r.merge_id for r in open_merges])
    assert undone == len(open_merges)

    assert _snapshot(client) == before
