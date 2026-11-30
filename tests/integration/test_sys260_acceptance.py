"""SYS-260 (#550) AC3 on newsaggregator_test: a judged night run twice on cached verdicts is idempotent, its usage is
logged as `timeline:<model>`, and total spend never crosses TIMELINE_DAILY_COST_LIMIT_USD.

Fixture (one entity, three articles on 2026-11-28): A1 and A3 tell one event (near vectors) and are separate atoms at
the arm's cut 0.00, so the judge is asked about them once; A2 is far away and is never proposed."""
import threading
import uuid
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from newscrawler.core.extraction_provider import Completion  # noqa: E402

SOURCE = "SYS260"
NAME = "Budi Sistuju"
DAY = date(2026, 11, 28)
WIB = timezone(timedelta(hours=7))
ENCODER = {"model": "intfloat/multilingual-e5-large", "revision": "test-rev", "prefix": "query: ",
           "max_seq_length": 256}
MODEL = "deepseek-v4-flash"
USAGE_KEY = f"timeline:{MODEL}"
VECTORS = {"A1": [1.0, 0.0, 0.0], "A3": [0.999, 0.02, 0.0], "A2": [0.0, 1.0, 0.0]}
BODY = {"A1": "Budi Sistuju diperiksa penyidik pada Jumat pagi terkait aliran dana proyek jalan tol.\n"
              "Pemeriksaan berlangsung enam jam di gedung utama.",
        "A3": "Penyidik memeriksa Budi Sistuju hari ini soal dana proyek tol, kata juru bicara.\n"
              "Ia datang sebelum siang dan pulang menjelang sore.",
        "A2": "Budi Sistuju meresmikan pabrik baru di kawasan industri Karawang.\n"
              "Pabrik itu menyerap seribu tenaga kerja."}
TITLES = {"A1": f"{NAME} Diperiksa Penyidik Soal Dana Tol", "A3": f"Penyidik Periksa {NAME} Soal Dana Tol",
          "A2": f"{NAME} Resmikan Pabrik Baru Karawang"}


class _Provider:
    name = MODEL
    priced = True

    def __init__(self):
        self.calls = 0
        self._lock = threading.Lock()

    def complete(self, prompt):
        with self._lock:
            self.calls += 1
        return Completion('{"label": "same", "why": "satu pemeriksaan"}', 300, 12)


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


@pytest.fixture
def world(client):
    with client.get_session() as s:
        eid = s.execute(text("INSERT INTO entities (name, normalized_name, entity_type) VALUES (:n, :nn, 'PERSON') "
                             "RETURNING entity_id"), {"n": NAME, "nn": NAME.lower()}).scalar()
        s.commit()
    t = datetime(2026, 11, 28, 8, 0, tzinfo=WIB)
    ids = {}
    for k, (key, outlet) in enumerate((("A1", "A"), ("A3", "B"), ("A2", "C"))):
        at = t + timedelta(hours=k)
        with client.get_session() as s:
            sid = s.execute(text(
                "INSERT INTO sitemaps (headline, link, sources, category, posted_at, published_at, crawl_status) "
                "VALUES (:h, :l, :s, 'news', :p, :t, 'saved') RETURNING sitemap_id"),
                {"h": TITLES[key], "l": f"https://sys260.test/{key}/{uuid.uuid4().hex}", "p": int(at.strftime("%Y%m%d")),
                 "t": at, "s": SOURCE + outlet}).scalar()
            aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:i, :b) "
                                 "RETURNING articles_id"), {"i": sid, "b": BODY[key]}).scalar()
            s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                           "VALUES (:e, :s, :a, :p, :src)"),
                      {"e": eid, "s": sid, "a": aid, "p": at.date(), "src": SOURCE + outlet})
            s.commit()
        ids[key] = sid
    return ids


def _embed(texts):
    return np.asarray([VECTORS[next(k for k, h in TITLES.items() if t.startswith(h))] for t in texts],
                      dtype=np.float32)


def _night(client, provider, tmp_path, cap=None):
    from newscrawler.core import timeline_build
    try:
        from newscrawler.core import event_judge
    except ImportError:
        event_judge = None
    assert event_judge is not None, "SYS-260: newscrawler.core.event_judge does not exist"
    judge = event_judge.for_night(client, provider) if cap is None else event_judge.for_night(client, provider, cap=cap)
    return timeline_build.build(client, DAY, encoder=ENCODER, embed=_embed, vec_dir=str(tmp_path / "EVENT_VEC"),
                                judge=judge)


def _state(client):
    with client.get_session() as s:
        events = [tuple(r) for r in s.execute(text(
            "SELECT event_id, status, first_date, last_date, n_articles, n_canonical, n_outlets, updated_at "
            "FROM events ORDER BY event_id")).fetchall()]
        members = [tuple(r) for r in s.execute(text(
            "SELECT event_id, sitemap_id, canonical_sitemap_id, atom_key FROM event_members "
            "ORDER BY sitemap_id")).fetchall()]
        verdicts = [tuple(r) for r in s.execute(text(
            "SELECT a_sitemap_id, b_sitemap_id, prompt_version, verdict, model FROM event_pair_verdicts "
            "ORDER BY 1, 2")).fetchall()]
    return events, members, verdicts


def _usage(client):
    with client.get_session() as s:
        return s.execute(text("SELECT api_name, call_count, cost_usd FROM api_usage_log "
                              "WHERE api_name LIKE 'timeline:%' AND log_date = CURRENT_DATE")).fetchall()


def test_ac3_a_judged_night_twice_is_idempotent_and_logs_timeline_usage(client, world, tmp_path):
    provider = _Provider()
    _night(client, provider, tmp_path)
    assert provider.calls == 1, "A1 vs A3 is the one proposal"
    first = _state(client)
    events, members, verdicts = first
    by_sid = {m[1]: m[0] for m in members}
    assert by_sid[world["A1"]] == by_sid[world["A3"]] != by_sid[world["A2"]], "the judge's same joins A1 and A3"
    assert len(verdicts) == 1 and verdicts[0][3] == "same"
    usage = _usage(client)
    assert [(u[0], u[1]) for u in usage] == [(USAGE_KEY, 1)]

    second = _Provider()
    _night(client, second, tmp_path)
    assert second.calls == 0, "the second night re-asked a cached pair"
    assert _state(client) == first, "a second night on cached verdicts changed a row"
    assert [(u[0], u[1]) for u in _usage(client)] == [(USAGE_KEY, 1)]


def test_ac3_total_spend_never_crosses_the_daily_cap(client, world, tmp_path):
    from newscrawler.core.constants import TIMELINE_DAILY_COST_LIMIT_USD
    with client.get_session() as s:     # earlier timeline calls today have already spent the cap
        s.execute(text("INSERT INTO api_usage_log (log_date, api_name, call_count, input_tokens, output_tokens, "
                       "cost_usd) VALUES (CURRENT_DATE, :k, 1, 0, 0, :c)"),
                  {"k": USAGE_KEY, "c": TIMELINE_DAILY_COST_LIMIT_USD})
        s.commit()
    provider = _Provider()
    _night(client, provider, tmp_path)
    assert provider.calls == 0
    _, members, verdicts = _state(client)
    assert len({m[0] for m in members}) == 3 and verdicts == [], "with the cap spent every atom stays its own moment"
    spent = sum(float(u[2]) for u in _usage(client))
    assert spent <= TIMELINE_DAILY_COST_LIMIT_USD
