"""SYS-261 (#551) AC3 on newsaggregator_test: changed moments relabelled once, unchanged cost $0, and
entity_events holds at most 1 moment per entity per day and 12 per month."""
import math
import threading
import uuid
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from newscrawler.core.extraction_provider import Completion  # noqa: E402

SOURCE = "SYS261"
NAME = "Budi Sistuju"
DAY = date(2026, 11, 28)
WIB = timezone(timedelta(hours=7))
ENCODER = {"model": "intfloat/multilingual-e5-large", "revision": "test-rev", "prefix": "query: ",
           "max_seq_length": 256}
PAIR_MODEL = "deepseek-v4-flash"
LABEL_MODEL = "glm-5.3-flash"

VECTORS = {
    "A1": [1.0, 0.0, 0.0],
    "A3": [0.999, 0.02, 0.0],
    "A4": [0.998, 0.03, 0.0],
    "A2": [0.0, 1.0, 0.0],
}
BODY = {
    "A1": "Budi Sistuju diperiksa penyidik pada Jumat pagi terkait aliran dana proyek jalan tol.\n"
          "Pemeriksaan berlangsung enam jam di gedung utama.",
    "A3": "Penyidik memeriksa Budi Sistuju hari ini soal dana proyek tol, kata juru bicara.\n"
          "Ia datang sebelum siang dan pulang menjelang sore.",
    "A4": "Pemeriksaan Budi Sistuju soal dana proyek tol berlanjut hingga petang di gedung utama.\n"
          "Kuasa hukum menyatakan kliennya menjawab semua pertanyaan.",
    "A2": "Budi Sistuju meresmikan pabrik baru di kawasan industri Karawang.\n"
          "Pabrik itu menyerap seribu tenaga kerja.",
}
TITLES = {
    "A1": f"{NAME} Diperiksa Penyidik Soal Dana Tol",
    "A3": f"Penyidik Periksa {NAME} Soal Dana Tol",
    "A4": f"Pemeriksaan {NAME} Soal Dana Tol Berlanjut",
    "A2": f"{NAME} Resmikan Pabrik Baru Karawang",
}


class _SameJudgeProvider:
    name = PAIR_MODEL
    priced = True

    def __init__(self):
        self.calls = 0
        self._lock = threading.Lock()

    def complete(self, prompt):
        with self._lock:
            self.calls += 1
        return Completion('{"label": "same", "why": "satu pemeriksaan"}', 300, 12)


class _LabelProvider:
    name = LABEL_MODEL
    priced = True

    def __init__(self, label_text: str):
        self.label_text = label_text
        self.calls = 0
        self._lock = threading.Lock()

    def complete(self, prompt):
        with self._lock:
            self.calls += 1
        return Completion(f'{{"label": "{self.label_text}"}}', 240, 16)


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


def _clean(c):
    with c.get_session() as s:
        for table in ("entity_events", "event_members", "events", "event_pair_verdicts"):
            s.execute(text(f"DELETE FROM {table}"))
        s.execute(text("DELETE FROM api_usage_log WHERE api_name LIKE 'timeline:%'"))
        s.execute(text("DELETE FROM entity_mentions WHERE source LIKE :s"), {"s": SOURCE + "%"})
        s.execute(text("DELETE FROM entities WHERE name = :n"), {"n": NAME})
        s.execute(text("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources LIKE :s)"),
                  {"s": SOURCE + "%"})
        s.execute(text("DELETE FROM sitemaps WHERE sources LIKE :s"), {"s": SOURCE + "%"})
        s.execute(text("DELETE FROM crawl_log WHERE task = 'timeline'"))
        s.commit()


def _insert_article(client, eid, key, headline, body, outlet, at):
    with client.get_session() as s:
        sid = s.execute(text(
            "INSERT INTO sitemaps (headline, link, sources, category, posted_at, published_at, crawl_status) "
            "VALUES (:h, :l, :s, 'news', :p, :t, 'saved') RETURNING sitemap_id"),
            {"h": headline, "l": f"https://sys261.test/{key}/{uuid.uuid4().hex}",
             "p": int(at.strftime("%Y%m%d")), "t": at, "s": SOURCE + outlet}).scalar()
        aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:i, :b) "
                             "RETURNING articles_id"), {"i": sid, "b": body}).scalar()
        s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                       "VALUES (:e, :s, :a, :p, :src)"),
                  {"e": eid, "s": sid, "a": aid, "p": at.date(), "src": SOURCE + outlet})
        s.commit()
    return sid


def _entity(client):
    with client.get_session() as s:
        eid = s.execute(text("INSERT INTO entities (name, normalized_name, entity_type) VALUES (:n, :nn, 'PERSON') "
                             "RETURNING entity_id"), {"n": NAME, "nn": NAME.lower()}).scalar()
        s.commit()
    return eid


def _moment_label_mod():
    try:
        from newscrawler.core import moment_label
    except ImportError:
        moment_label = None
    assert moment_label is not None, "SYS-261: newscrawler.core.moment_label does not exist"
    return moment_label


def _usage(client):
    with client.get_session() as s:
        return {
            r[0]: (int(r[1]), float(r[2]))
            for r in s.execute(text(
                "SELECT api_name, call_count, cost_usd FROM api_usage_log "
                "WHERE api_name LIKE 'timeline:%' AND log_date = CURRENT_DATE"
            )).fetchall()
        }


def test_ac3_changed_moment_relabelled_once_and_unchanged_costs_zero(client, tmp_path):
    from newscrawler.core import event_judge, timeline_build
    ml = _moment_label_mod()

    eid = _entity(client)
    t = datetime(2026, 11, 28, 8, 0, tzinfo=WIB)
    _insert_article(client, eid, "A1", TITLES["A1"], BODY["A1"], "A", t)
    _insert_article(client, eid, "A3", TITLES["A3"], BODY["A3"], "B", t + timedelta(hours=1))
    _insert_article(client, eid, "A2", TITLES["A2"], BODY["A2"], "C", t + timedelta(hours=2))

    def embed(texts):
        return np.asarray([VECTORS[next(k for k, h in TITLES.items() if text_in.startswith(h))] for text_in in texts],
                          dtype=np.float32)

    vec_dir = str(tmp_path / "EVENT_VEC")
    judge = event_judge.for_night(client, _SameJudgeProvider())

    lp1 = _LabelProvider(f"{NAME} diperiksa penyidik soal dana tol")
    lab1 = ml.for_night(client, lp1)
    timeline_build.build(client, DAY, encoder=ENCODER, embed=embed, vec_dir=vec_dir, judge=judge, labeller=lab1)
    assert lp1.calls == 1, "only the non-singleton moment is labelled"
    assert _usage(client)[f"timeline:{LABEL_MODEL}"][0] == 1

    with client.get_session() as s:
        non_single = s.execute(text(
            "SELECT event_id, label, label_member_hash, label_refused FROM events WHERE n_articles = 2"
        )).fetchone()
    assert non_single is not None
    assert non_single[1] == f"{NAME} diperiksa penyidik soal dana tol"
    assert non_single[2] and non_single[3] is False
    hash1 = non_single[2]

    # Night 2: unchanged members -> 0 calls, $0
    lp2 = _LabelProvider(f"{NAME} diperiksa penyidik soal dana tol lagi")
    lab2 = ml.for_night(client, lp2)
    timeline_build.build(client, DAY, encoder=ENCODER, embed=embed, vec_dir=vec_dir,
                         judge=event_judge.for_night(client, _SameJudgeProvider()), labeller=lab2)
    assert lp2.calls == 0
    assert _usage(client)[f"timeline:{LABEL_MODEL}"][0] == 1

    # Night 3: new member joins -> changed moment relabelled once
    _insert_article(client, eid, "A4", TITLES["A4"], BODY["A4"], "D", t + timedelta(hours=3))
    lp3 = _LabelProvider(f"Pemeriksaan {NAME} soal dana tol berlanjut")
    lab3 = ml.for_night(client, lp3)
    timeline_build.build(client, DAY, encoder=ENCODER, embed=embed, vec_dir=vec_dir,
                         judge=event_judge.for_night(client, _SameJudgeProvider()), labeller=lab3)
    assert lp3.calls == 1
    assert _usage(client)[f"timeline:{LABEL_MODEL}"][0] == 2

    with client.get_session() as s:
        updated = s.execute(text(
            "SELECT label, label_member_hash, label_refused FROM events WHERE event_id = :id"
        ), {"id": non_single[0]}).fetchone()
    assert updated[0] == f"Pemeriksaan {NAME} soal dana tol berlanjut"
    assert updated[1] != hash1 and updated[2] is False

    # Night 4: unchanged again -> 0 calls
    lp4 = _LabelProvider("Unused label")
    lab4 = ml.for_night(client, lp4)
    timeline_build.build(client, DAY, encoder=ENCODER, embed=embed, vec_dir=vec_dir,
                         judge=event_judge.for_night(client, _SameJudgeProvider()), labeller=lab4)
    assert lp4.calls == 0


def test_ac3_entity_events_enforces_at_most_one_per_day_and_twelve_per_month(client, tmp_path):
    from newscrawler.core import timeline_build
    assert hasattr(timeline_build, "rebuild_entity_events"), (
        "SYS-261: timeline_build.rebuild_entity_events does not exist"
    )

    eid = _entity(client)
    vec_map = {}
    titles = {}

    for day_num in range(1, 29):
        key = f"D{day_num:02d}"
        title = f"{NAME} Hadiri Agenda Hari {day_num:02d}"
        body = f"{NAME} menghadiri agenda kerja nomor {day_num:02d} di Jakarta.\nKegiatan berlangsung tertib."
        at = datetime(2026, 11, day_num, 9, 0, tzinfo=WIB)
        _insert_article(client, eid, key, title, body, "A", at)
        v = np.array([math.cos(day_num * 1.1), math.sin(day_num * 1.1), (day_num % 3) * 0.5], dtype=np.float32)
        v /= np.linalg.norm(v)
        vec_map[title] = v
        titles[key] = title

    # Add a higher-salience 2-outlet event on 2026-11-05 (distinct orthogonal direction along z-axis)
    at5 = datetime(2026, 11, 5, 11, 0, tzinfo=WIB)
    t5b1 = f"{NAME} Resmikan Jembatan Nusantara Lima"
    t5b2 = f"Jembatan Nusantara Lima Diresmikan {NAME}"
    _insert_article(client, eid, "D05B1", t5b1, f"{NAME} meresmikan Jembatan Nusantara.\nWarga menyambut baik.", "B", at5)
    _insert_article(client, eid, "D05B2", t5b2, f"Peresmian jembatan berlangsung lancar oleh {NAME}.\nAcara selesai siang.",
                    "C", at5 + timedelta(minutes=30))
    vec_map[t5b1] = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    vec_map[t5b2] = np.array([0.0, 0.02, 0.9998], dtype=np.float32)

    def embed(texts):
        return np.asarray([vec_map[next(h for h in vec_map if text_in.startswith(h + "."))] for text_in in texts],
                          dtype=np.float32)

    vec_dir = str(tmp_path / "EVENT_VEC")
    for build_day in (date(2026, 11, 3), date(2026, 11, 6), date(2026, 11, 9), date(2026, 11, 12),
                      date(2026, 11, 15), date(2026, 11, 18), date(2026, 11, 21), date(2026, 11, 24),
                      date(2026, 11, 27), date(2026, 11, 28)):
        timeline_build.build(client, build_day, encoder=ENCODER, embed=embed, vec_dir=vec_dir)

    with client.get_session() as s:
        rows = s.execute(text(
            "SELECT e.event_date, e.n_outlets, ee.shown, ee.salience "
            "FROM entity_events ee JOIN events e USING (event_id) "
            "WHERE ee.entity_id = :e ORDER BY e.event_date, ee.salience DESC"
        ), {"e": eid}).fetchall()

    assert len(rows) == 29
    by_day = {}
    for d, n_outlets, shown, salience in rows:
        by_day.setdefault(d, []).append((n_outlets, shown, salience))
    assert all(sum(int(s) for _, s, _ in items) <= 1 for items in by_day.values()), "at most 1 shown per day"
    day5 = by_day[date(2026, 11, 5)]
    assert len(day5) == 2 and day5[0][0] == 2 and day5[0][1] is True and day5[1][1] is False
    assert sum(int(shown) for _, _, shown, _ in rows) == 12, "at most 12 shown per month"

    with client.get_session() as s:
        timeline_build.rebuild_entity_events(s)
        s.commit()
        rows_again = s.execute(text(
            "SELECT e.event_date, e.n_outlets, ee.shown, ee.salience "
            "FROM entity_events ee JOIN events e USING (event_id) "
            "WHERE ee.entity_id = :e ORDER BY e.event_date, ee.salience DESC"
        ), {"e": eid}).fetchall()
    assert rows_again == rows
