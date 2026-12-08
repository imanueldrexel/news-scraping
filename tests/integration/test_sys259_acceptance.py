"""SYS-259 (#549, ADR-036 build lane 1/5): the nightly timeline atoms on newsaggregator_test, no model.

Fixture (one entity, "Budi Sistuju", three articles on 2026-11-28 and one late copy):
  A1 and A3 are one event told twice (near vectors, different bodies) -> one atom, one event;
  A2 is another event (orthogonal vector) -> its own event;
  C1 is a copy of A1 (same body, 30 minutes later) that reaches the database only after the first night.
"""
import uuid
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

SOURCE = "SYS259"
NAME = "Budi Sistuju"
DAY = date(2026, 11, 28)
WIB = timezone(timedelta(hours=7))
ENCODER = {"model": "intfloat/multilingual-e5-large", "revision": "test-rev", "prefix": "query: ",
           "max_seq_length": 256}
TABLES = ("events", "event_members", "event_pair_verdicts", "entity_events")

BODY_1 = ("Budi Sistuju diperiksa penyidik pada Jumat pagi terkait aliran dana proyek jalan tol.\n"
          "Pemeriksaan berlangsung enam jam di gedung utama dan dihadiri dua kuasa hukumnya.\n"
          "Penyidik menyebut pemeriksaan lanjutan akan dijadwalkan pekan depan.")
BODY_3 = ("Penyidik memeriksa Budi Sistuju hari ini soal dana proyek tol, kata juru bicara.\n"
          "Ia datang sebelum siang dan pulang menjelang sore tanpa memberi keterangan kepada wartawan.")
BODY_2 = ("Budi Sistuju meresmikan pabrik baru di kawasan industri Karawang.\n"
          "Pabrik itu menyerap seribu tenaga kerja dan mulai berproduksi bulan depan.")
VECTORS = {"A1": [1.0, 0.0, 0.0], "A3": [0.999, 0.02, 0.0], "A2": [0.0, 1.0, 0.0], "C1": [1.0, 0.0, 0.0]}


@pytest.fixture
def client(tmp_path):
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


def _clean(c):
    with c.get_session() as s:
        for table in ("entity_events", "event_members", "events"):
            if s.execute(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": table}).scalar():
                s.execute(text(f"DELETE FROM {table}"))
        s.execute(text("DELETE FROM entity_mentions WHERE source LIKE :s"), {"s": SOURCE + "%"})
        s.execute(text("DELETE FROM entities WHERE name = :n"), {"n": NAME})
        s.execute(text("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources LIKE :s)"),
                  {"s": SOURCE + "%"})
        s.execute(text("DELETE FROM sitemaps WHERE sources LIKE :s"), {"s": SOURCE + "%"})
        s.execute(text("DELETE FROM crawl_log WHERE task = 'timeline'"))
        s.commit()


def _timeline():
    try:
        from newscrawler.core import timeline_build
    except ImportError:
        timeline_build = None
    assert timeline_build is not None, "SYS-259: newscrawler.core.timeline_build does not exist"
    return timeline_build


def _entity(client):
    with client.get_session() as s:
        eid = s.execute(text("INSERT INTO entities (name, normalized_name, entity_type) VALUES (:n, :nn, 'PERSON') "
                             "RETURNING entity_id"), {"n": NAME, "nn": NAME.lower()}).scalar()
        s.commit()
    return eid


def _article(client, eid, key, headline, body, outlet, at):
    with client.get_session() as s:
        sid = s.execute(text(
            "INSERT INTO sitemaps (headline, link, sources, category, posted_at, published_at, crawl_status) "
            "VALUES (:h, :l, :s, 'news', :p, :t, 'saved') RETURNING sitemap_id"),
            {"h": headline, "l": f"https://sys259.test/{key}/{uuid.uuid4().hex}",
             "p": int(at.strftime("%Y%m%d")), "t": at, "s": SOURCE + outlet}).scalar()
        aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:i, :b) RETURNING articles_id"),
                        {"i": sid, "b": body}).scalar()
        s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                       "VALUES (:e, :s, :a, :p, :src)"),
                  {"e": eid, "s": sid, "a": aid, "p": at.date(), "src": SOURCE + outlet})
        s.commit()
    return sid


def _embed_for(titles):
    """A fake encoder: the vector of the fixture article whose headline starts the text."""
    def embed(texts):
        out = []
        for t in texts:
            key = next(k for k, h in titles.items() if t.startswith(h))
            out.append(VECTORS[key])
        return np.asarray(out, dtype=np.float32)
    return embed


@pytest.fixture
def world(client):
    eid = _entity(client)
    t = datetime(2026, 11, 28, 8, 0, tzinfo=WIB)
    titles = {"A1": f"{NAME} Diperiksa Penyidik Soal Dana Tol", "A3": f"Penyidik Periksa {NAME} Hari Ini",
              "A2": f"{NAME} Resmikan Pabrik Baru Karawang", "C1": f"{NAME} Diperiksa Penyidik Soal Dana Tol"}
    ids = {
        "A1": _article(client, eid, "a1", titles["A1"], BODY_1, "A", t),
        "A3": _article(client, eid, "a3", titles["A3"], BODY_3, "B", t + timedelta(hours=1)),
        "A2": _article(client, eid, "a2", titles["A2"], BODY_2, "C", t + timedelta(hours=2)),
    }
    return eid, titles, ids


def _night(client, titles, tmp_path):
    tb = _timeline()
    return tb.build(client, DAY, encoder=ENCODER, embed=_embed_for(titles), vec_dir=str(tmp_path / "EVENT_VEC"))


def _state(client):
    with client.get_session() as s:
        events = [tuple(r) for r in s.execute(text(
            "SELECT event_id, status, first_date, last_date, event_date, n_articles, n_canonical, n_outlets, "
            "updated_at, label FROM events ORDER BY event_id")).fetchall()]
        members = [tuple(r) for r in s.execute(text(
            "SELECT event_id, sitemap_id, canonical_sitemap_id, atom_key FROM event_members "
            "ORDER BY sitemap_id")).fetchall()]
    return events, members


def test_ac3_migrate_py_creates_the_four_tables(client):
    with client.get_session() as s:
        for table in TABLES:
            assert s.execute(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": table}).scalar(), (
                f"SYS-259: migrate.py did not create {table}")
        cols = {r[0] for r in s.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'events'"))}
        assert {"event_id", "status", "successor_id", "first_date", "last_date", "event_date", "label",
                "label_member_hash", "label_model", "label_refused", "n_articles", "n_canonical", "n_outlets",
                "updated_at"} <= cols
        assert {r[0] for r in s.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'event_members'"))} >= {
            "event_id", "sitemap_id", "canonical_sitemap_id", "atom_key"}
        assert {r[0] for r in s.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'event_pair_verdicts'"))} >= {
            "a_sitemap_id", "b_sitemap_id", "prompt_version", "verdict", "orders_agree", "model", "created_at"}
        assert {r[0] for r in s.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'entity_events'"))} >= {
            "entity_id", "event_id", "central_count", "salience", "shown"}


def test_ac3_the_atoms_step_twice_on_one_day_gives_identical_rows(client, world, tmp_path):
    eid, titles, ids = world
    first_counts = _night(client, titles, tmp_path)
    first = _state(client)
    events, members = first
    assert len(events) == 2, "A1+A3 are one atom and A2 another"
    by_sid = {m[1]: m for m in members}
    assert by_sid[ids["A1"]][0] == by_sid[ids["A3"]][0] != by_sid[ids["A2"]][0]
    assert {e[5] for e in events} == {2, 1}                           # n_articles
    second_counts = _night(client, titles, tmp_path)
    assert _state(client) == first, "a second run on the same day changed a row"
    assert first_counts == second_counts


def test_ac3_a_late_syndicated_copy_joins_its_existing_group_instead_of_making_an_atom(client, world, tmp_path):
    eid, titles, ids = world
    _night(client, titles, tmp_path)
    events_before, members_before = _state(client)
    late = _article(client, eid, "c1", titles["C1"], BODY_1, "D", datetime(2026, 11, 28, 8, 30, tzinfo=WIB))
    counts = _night(client, titles, tmp_path)
    events, members = _state(client)
    assert [e[0] for e in events] == [e[0] for e in events_before], "the copy made or retired an event"
    by_sid = {m[1]: m for m in members}
    assert by_sid[late][0] == by_sid[ids["A1"]][0]
    assert by_sid[late][2] == ids["A1"], "the copy's canonical is the earlier article"
    group_event = next(e for e in events if e[0] == by_sid[ids["A1"]][0])
    assert group_event[5] == 3 and group_event[6] == 2 and group_event[7] == 3      # articles, canonicals, outlets
    assert {m[1]: m[0] for m in members_before}.items() <= {m[1]: m[0] for m in members}.items()
    assert counts.articles == 4 and counts.groups == 3 and counts.atoms == 2


def test_ac3_vectors_are_written_by_day_with_the_encoder_recorded(client, world, tmp_path):
    eid, titles, ids = world
    _night(client, titles, tmp_path)
    from newscrawler.core import event_vectors
    got_ids, got_vectors = event_vectors.read_day(str(tmp_path / "EVENT_VEC"), DAY, ENCODER)
    assert sorted(got_ids.tolist()) == sorted(ids.values())
    assert got_vectors.shape == (3, 3)


def test_ac4_a_night_writes_its_crawl_log_row_and_no_timeline_usage_row(client, world, tmp_path):
    eid, titles, ids = world
    tb = _timeline()
    counts = tb.run(client, DAY, encoder=ENCODER, embed=_embed_for(titles), vec_dir=str(tmp_path / "EVENT_VEC"))
    assert counts.articles == 3 and counts.groups == 3 and counts.atoms == 2
    with client.get_session() as s:
        row = s.execute(text("SELECT status, article_count, error_msg, finished_at FROM crawl_log "
                             "WHERE task = 'timeline' ORDER BY log_id DESC LIMIT 1")).fetchone()
        usage = s.execute(text("SELECT COUNT(*) FROM api_usage_log WHERE api_name LIKE 'timeline:%'")).scalar()
    assert row is not None, "SYS-259: no crawl_log row with task='timeline'"
    assert row.status == "completed" and row.article_count == 3 and row.finished_at is not None
    for part in ("articles=3", "groups=3", "atoms=2", "runtime_s="):
        assert part in row.error_msg, f"the crawl_log note lacks {part}: {row.error_msg}"
    assert usage == 0


def test_ac4_a_failed_night_is_recorded_and_re_raised(client, world, tmp_path):
    eid, titles, ids = world
    tb = _timeline()

    def broken(texts):
        raise RuntimeError("encoder down")
    with pytest.raises(RuntimeError):
        tb.run(client, DAY, encoder=ENCODER, embed=broken, vec_dir=str(tmp_path / "EVENT_VEC"))
    with client.get_session() as s:
        row = s.execute(text("SELECT status, error_msg FROM crawl_log WHERE task = 'timeline' "
                             "ORDER BY log_id DESC LIMIT 1")).fetchone()
    assert row.status == "failed" and "encoder down" in row.error_msg
