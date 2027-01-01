"""SYS-262 (#552): the /entitas Linimasa section behind TIMELINE_ENABLED and timeline_off.flag.

Offline acceptance tests using a fake store and fake SQLAlchemy client (no DB, no FAISS, no LLM).
AC3 (live cold p95 < 1 s) is checked by scripts/check_timeline_p95.py.
"""
import html as html_lib
import os
import pathlib
import re
import subprocess
import sys
from contextlib import contextmanager
from datetime import date, timedelta
from types import SimpleNamespace
from typing import NamedTuple, Optional

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import ProgrammingError

ROOT = pathlib.Path(__file__).resolve().parents[2]
TODAY = date(2026, 12, 4)


class ArticleRow(NamedTuple):
    sitemap_id: int
    headline: str
    link: str
    source: str
    posted_at: date
    l1_text: str


class EntityRow(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    mention_count: int
    ticker: Optional[str]


class PairRow(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    n_articles: int


class HolderRow(NamedTuple):
    name: str
    stake_pct: float
    as_of: date


class AngleRow(NamedTuple):
    atom_key: str
    sitemap_id: int
    headline: str
    link: str
    source: str
    posted_at: date


class MomentRow(NamedTuple):
    event_id: int
    event_date: date
    first_date: date
    last_date: date
    label: Optional[str]
    n_articles: int
    n_outlets: int
    angles: tuple


class _FakeUndefinedTable(Exception):
    pgcode = "42P01"


class _FakeSyntaxError(Exception):
    pgcode = "42601"


class TimelineWorld:
    """In-memory entities, articles, mentions and timeline moments."""

    def __init__(self):
        self.entities = {}
        self.aliases = {}
        self.articles = {}
        self.mentions = []
        self.pairs = []
        self.listed = {}
        self.holders = []
        self.editions = []
        self.moments = []  # (entity_id, shown, status, MomentRow)
        self.unbuilt = False

    def entity(self, eid, name, etype="ORGANIZATION", count=10, ticker=None, aliases=()):
        self.entities[eid] = (name, etype, count, ticker)
        self.aliases[eid] = list(aliases)
        return eid

    def article(self, sid, headline, posted_at, l1_text="", source="KOMPAS"):
        self.articles[sid] = ArticleRow(sid, headline, f"https://berita.test/a{sid}", source, posted_at, l1_text)
        return sid

    def mention(self, eid, sid):
        self.mentions.append((eid, sid, self.articles[sid].posted_at))

    def moment(
        self,
        eid,
        event_id,
        event_date,
        *,
        first_date=None,
        last_date=None,
        label="Momen contoh",
        n_articles=2,
        n_outlets=2,
        angles=(),
        shown=True,
        status="active",
    ):
        row = MomentRow(
            event_id=event_id,
            event_date=event_date,
            first_date=first_date or event_date,
            last_date=last_date or event_date,
            label=label,
            n_articles=n_articles,
            n_outlets=n_outlets,
            angles=tuple(angles),
        )
        self.moments.append((eid, shown, status, row))
        return row


class TimelineFakeStore:
    def __init__(self, world: TimelineWorld):
        self.w = world
        self.timeline_calls = []

    def search(self, q):
        q = q.casefold()
        return [
            EntityRow(eid, name, etype, count, ticker)
            for eid, (name, etype, count, ticker) in self.w.entities.items()
            if q in name.casefold() or any(q in a.casefold() for a in self.w.aliases[eid])
        ]

    def entity(self, eid):
        if eid not in self.w.entities:
            return None
        name, etype, count, ticker = self.w.entities[eid]
        return EntityRow(eid, name, etype, count, ticker)

    def names(self, eid):
        return [self.w.entities[eid][0]] + self.w.aliases[eid]

    def weekly_mentions(self, eid, since):
        weeks = {}
        for e, _sid, posted in self.w.mentions:
            if e == eid and posted >= since:
                start = posted - timedelta(days=posted.weekday())
                weeks[start] = weeks.get(start, 0) + 1
        return sorted(weeks.items())

    def recent_articles(self, eid, limit):
        sids = sorted(
            {sid for e, sid, _ in self.w.mentions if e == eid},
            key=lambda s: (self.w.articles[s].posted_at, s),
            reverse=True,
        )
        return [self.w.articles[s] for s in sids[:limit]]

    def comention_pairs(self, eid, limit):
        return []

    def shared_articles(self, eid, others, since):
        return {}

    def listed(self, eid):
        return self.w.listed.get(eid)

    def ksei_holders(self, eid):
        return []

    def ksei_edges(self):
        return []

    def listed_entities(self, ids):
        return {}

    def entity_sitemap_ids(self, eid, since):
        return {sid for e, sid, posted in self.w.mentions if e == eid and posted >= since}

    def edition_stories(self, since):
        return []

    def articles_by_id(self, ids):
        return {s: self.w.articles[s] for s in ids if s in self.w.articles}

    def timeline(self, entity_id, before_date=None, before_id=None, limit=20):
        self.timeline_calls.append((entity_id, before_date, before_id, limit))
        if self.w.unbuilt:
            raise ProgrammingError("SELECT * FROM entity_events", {}, _FakeUndefinedTable("entity_events missing"))
        rows = [
            row
            for eid, shown, status, row in self.w.moments
            if eid == entity_id and shown and status != "retired" and row.event_date is not None
        ]
        if before_date is not None:
            if before_id is not None:
                rows = [r for r in rows if (r.event_date, r.event_id) < (before_date, before_id)]
            else:
                rows = [r for r in rows if r.event_date < before_date]
        rows.sort(key=lambda r: (r.event_date, r.event_id), reverse=True)
        return rows[:limit]


@pytest.fixture
def env(monkeypatch):
    for key in [k for k in os.environ if k.startswith("POSTGRES_")]:
        monkeypatch.setenv(key, os.environ[key])
    import newscrawler.web.app as app_mod
    from newscrawler.web import entity_pages

    w = TimelineWorld()
    store = TimelineFakeStore(w)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store, raising=False)

    def no_faiss():
        raise AssertionError("an entity page loaded FAISS")

    monkeypatch.setattr(app_mod, "_get_processor", no_faiss)
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")
    return w, store, TestClient(app_mod.app, cookies={"ns2_lang": "id"}), entity_pages


def _fake_db_client(rows=(), error=None):
    executed = []

    class _Result:
        def fetchall(self):
            return list(rows)

    class _Session:
        def execute(self, stmt, params=None):
            executed.append((str(stmt), dict(params or {})))
            if error is not None:
                raise error
            return _Result()

    class _Client:
        @contextmanager
        def get_session(self):
            yield _Session()

    return _Client(), executed


def _timeline_section(html: str) -> str:
    m = re.search(r'<section[^>]*aria-labelledby="timeline-heading"[^>]*>.*?</section>', html, re.S)
    assert m is not None, "Linimasa section missing from HTML"
    return m.group(0)


# ── AC1 ──────────────────────────────────────────────────────────────────────


def test_ac1_timeline_disabled_by_default_and_flag_hides_block_leaving_page_unchanged(env, tmp_path, monkeypatch):
    from newscrawler.core import constants

    assert hasattr(constants, "TIMELINE_ENABLED"), "constants.TIMELINE_ENABLED must exist (SYS-262)"
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import os; os.environ.pop('TIMELINE_ENABLED', None); "
            "from newscrawler.core import constants; assert constants.TIMELINE_ENABLED is False",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"TIMELINE_ENABLED default must be False: {proc.stderr}"

    world, store, client, entity_pages = env
    assert hasattr(entity_pages, "TIMELINE_ENABLED"), "entity_pages.TIMELINE_ENABLED must exist (SYS-262)"
    assert hasattr(entity_pages, "TIMELINE_OFF_FLAG"), "entity_pages.TIMELINE_OFF_FLAG must exist (SYS-262)"
    assert pathlib.Path(entity_pages.TIMELINE_OFF_FLAG) == ROOT / "timeline_off.flag"

    world.entity(1, "Bank Indonesia", count=150)
    world.article(10, "Bank Indonesia Tahan Suku Bunga", TODAY, "Bank Indonesia menahan suku bunga acuan.")
    world.mention(1, 10)
    world.moment(
        1,
        501,
        TODAY - timedelta(days=1),
        label="BI menahan suku bunga acuan",
        angles=[AngleRow("atom-501", 10, "Bank Indonesia Tahan Suku Bunga", "https://berita.test/a10", "KOMPAS", TODAY)],
    )

    absent_flag = tmp_path / "absent.flag"
    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", absent_flag)
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", False)
    r_off = client.get("/entitas/1")
    assert r_off.status_code == 200
    html_disabled = r_off.text
    assert "Bank Indonesia" in html_disabled
    assert "Bank Indonesia Tahan Suku Bunga" in html_disabled
    assert "timeline-heading" not in html_disabled and "Linimasa" not in html_disabled
    assert store.timeline_calls == []

    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", True)
    r_on = client.get("/entitas/1")
    assert r_on.status_code == 200
    assert "timeline-heading" in r_on.text and "Linimasa" in r_on.text
    assert "BI menahan suku bunga acuan" in r_on.text

    flag = tmp_path / "timeline_off.flag"
    flag.write_text("disabled by monitor", encoding="utf-8")
    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", flag)
    calls_before = len(store.timeline_calls)
    r_flagged = client.get("/entitas/1")
    assert r_flagged.status_code == 200
    assert r_flagged.text == html_disabled
    assert len(store.timeline_calls) == calls_before


def test_ac1_empty_or_unbuilt_tables_hide_block_leaving_page_unchanged(env, tmp_path, monkeypatch):
    world, store, client, entity_pages = env
    assert hasattr(entity_pages, "TIMELINE_ENABLED"), "entity_pages.TIMELINE_ENABLED must exist (SYS-262)"
    assert hasattr(entity_pages, "TIMELINE_OFF_FLAG"), "entity_pages.TIMELINE_OFF_FLAG must exist (SYS-262)"
    assert hasattr(entity_pages.EntityStore, "timeline"), "EntityStore.timeline must exist (SYS-262)"

    world.entity(1, "Otoritas Jasa Keuangan", count=120)
    world.article(20, "Otoritas Jasa Keuangan Awasi Kredit", TODAY, "Otoritas Jasa Keuangan awasi kredit.")
    world.mention(1, 20)

    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", tmp_path / "absent.flag")
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", False)
    html_off = client.get("/entitas/1").text

    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", True)
    r_empty = client.get("/entitas/1")
    assert r_empty.status_code == 200
    assert r_empty.text == html_off
    assert "timeline-heading" not in r_empty.text

    world.unbuilt = True
    r_unbuilt = client.get("/entitas/1")
    assert r_unbuilt.status_code == 200
    assert r_unbuilt.text == html_off
    assert "timeline-heading" not in r_unbuilt.text

    unbuilt_client, _ = _fake_db_client(error=ProgrammingError("SELECT", {}, _FakeUndefinedTable("missing")))
    assert entity_pages.EntityStore(unbuilt_client).timeline(1) == []

    broken_client, _ = _fake_db_client(error=ProgrammingError("SELECT", {}, _FakeSyntaxError("bad sql")))
    with pytest.raises(ProgrammingError):
        entity_pages.EntityStore(broken_client).timeline(1)


def test_ac1_keyset_pagination_returns_each_moment_once(env, tmp_path, monkeypatch):
    world, _store, client, entity_pages = env
    assert hasattr(entity_pages, "TIMELINE_ENABLED"), "entity_pages.TIMELINE_ENABLED must exist (SYS-262)"
    assert hasattr(entity_pages, "timeline_page"), "entity_pages.timeline_page must exist (SYS-262)"
    assert hasattr(entity_pages, "TIMELINE_PAGE_SIZE"), "entity_pages.TIMELINE_PAGE_SIZE must exist (SYS-262)"

    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", tmp_path / "absent.flag")
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", True)
    monkeypatch.setattr(entity_pages, "TIMELINE_PAGE_SIZE", 3)

    world.entity(1, "Pertamina", count=300)
    # 8 shown moments including a same-date pair (events 205 and 204 on TODAY - 2d), plus 1 unshown and 1 retired
    shown_specs = [
        (208, TODAY),
        (207, TODAY - timedelta(days=1)),
        (205, TODAY - timedelta(days=2)),
        (204, TODAY - timedelta(days=2)),
        (203, TODAY - timedelta(days=4)),
        (202, TODAY - timedelta(days=5)),
        (201, TODAY - timedelta(days=6)),
        (200, TODAY - timedelta(days=7)),
    ]
    for eid, d in shown_specs:
        world.moment(
            1,
            eid,
            d,
            label=f"Momen Pertamina {eid}",
            angles=[AngleRow(f"atom-{eid}", 1000 + eid, f"Judul {eid}", f"https://berita.test/m{eid}", "KOMPAS", d)],
        )
    world.moment(1, 998, TODAY, label="Momen Tersembunyi", shown=False)
    world.moment(1, 999, TODAY, label="Momen Pensiun", shown=True, status="retired")

    r0 = client.get("/entitas/1")
    assert r0.status_code == 200
    section = _timeline_section(r0.text)
    seen = [int(x) for x in re.findall(r'data-event-id="(\d+)"', section)]
    assert len(seen) == 3

    pages = [list(seen)]
    next_match = re.search(r'hx-get="(/entitas/1/linimasa[^"]+)"', section)
    assert next_match is not None
    while next_match is not None:
        frag_res = client.get(html_lib.unescape(next_match.group(1)))
        assert frag_res.status_code == 200
        frag = frag_res.text
        ids = [int(x) for x in re.findall(r'data-event-id="(\d+)"', frag)]
        pages.append(ids)
        seen.extend(ids)
        next_match = re.search(r'hx-get="(/entitas/1/linimasa[^"]+)"', frag)

    assert [len(p) for p in pages] == [3, 3, 2]
    assert seen == [208, 207, 205, 204, 203, 202, 201, 200]
    assert len(seen) == len(set(seen)) == 8
    assert "Momen Tersembunyi" not in "".join(str(x) for x in seen)
    assert 998 not in seen and 999 not in seen
    assert client.get("/entitas/1/linimasa", params={"before_date": "not-a-date"}).status_code == 400


def test_ac1_entity_store_timeline_runs_single_select_and_groups_angles():
    from newscrawler.web import entity_pages

    assert hasattr(entity_pages.EntityStore, "timeline"), "EntityStore.timeline must exist (SYS-262)"
    mock_rows = [
        SimpleNamespace(
            event_id=77,
            first_date=date(2026, 12, 1),
            last_date=date(2026, 12, 2),
            event_date=date(2026, 12, 2),
            label="Rapat BI &amp; OJK",
            n_articles=4,
            n_outlets=2,
            atom_key="atom-1",
            sitemap_id=1001,
            headline="BI &amp; OJK Rapat",
            link="https://berita.test/1001",
            sources="KOMPAS",
            posted_at=date(2026, 12, 1),
        ),
        SimpleNamespace(
            event_id=77,
            first_date=date(2026, 12, 1),
            last_date=date(2026, 12, 2),
            event_date=date(2026, 12, 2),
            label="Rapat BI &amp; OJK",
            n_articles=4,
            n_outlets=2,
            atom_key="atom-2",
            sitemap_id=1002,
            headline="OJK Tambah Aturan",
            link="https://berita.test/1002",
            sources="KONTAN",
            posted_at=date(2026, 12, 2),
        ),
        SimpleNamespace(
            event_id=55,
            first_date=date(2026, 11, 28),
            last_date=date(2026, 11, 28),
            event_date=date(2026, 11, 28),
            label="BI Rilis Laporan",
            n_articles=1,
            n_outlets=1,
            atom_key="atom-3",
            sitemap_id=900,
            headline="BI Rilis Laporan",
            link="https://berita.test/900",
            sources="CNBC",
            posted_at=date(2026, 11, 28),
        ),
    ]
    fake_client, executed = _fake_db_client(rows=mock_rows)
    moments = entity_pages.EntityStore(fake_client).timeline(
        42, before_date=date(2026, 12, 3), before_id=100, limit=5
    )

    assert len(executed) == 1
    sql, params = executed[0]
    sql_low = sql.lower()
    assert "entity_events" in sql_low and "events" in sql_low and "event_members" in sql_low
    assert not any(w in sql_low for w in ("insert", "update", "delete", "salience"))
    assert params["id"] == 42 and params["limit"] == 5

    assert len(moments) == 2
    assert moments[0].event_id == 77
    assert moments[0].label == "Rapat BI & OJK"
    assert len(moments[0].angles) == 2
    assert moments[0].angles[0].headline == "BI & OJK Rapat"
    assert moments[0].angles[1].atom_key == "atom-2"
    assert moments[1].event_id == 55 and len(moments[1].angles) == 1


# ── AC2 ──────────────────────────────────────────────────────────────────────


def test_ac2_moment_lists_every_angle_inside_moment_with_no_importance_or_score(env, tmp_path, monkeypatch):
    from newscrawler.core import web_copy as copy
    from tests.unit import test_rag_page

    world, _store, client, entity_pages = env
    assert hasattr(entity_pages, "TIMELINE_ENABLED"), "entity_pages.TIMELINE_ENABLED must exist (SYS-262)"
    assert hasattr(copy, "ENTITY_TIMELINE"), "web_copy.ENTITY_TIMELINE must exist (SYS-262)"

    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", tmp_path / "absent.flag")
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", True)

    world.entity(1, "Sri Mulyani Indrawati", "PERSON", count=500)
    world.moment(
        1,
        301,
        date(2026, 12, 2),
        first_date=date(2026, 12, 1),
        last_date=date(2026, 12, 2),
        label="Sri Mulyani bahas APBN 2027",
        n_articles=5,
        n_outlets=3,
        angles=[
            AngleRow("atom-1", 11, "Sudut Anggaran Belanja", "https://berita.test/11", "KOMPAS", date(2026, 12, 1)),
            AngleRow("atom-2", 12, "Sudut Penerimaan Pajak", "https://berita.test/12", "KONTAN", date(2026, 12, 1)),
            AngleRow(
                "atom-3",
                13,
                "Sudut Utang <script>alert(1)</script>",
                "javascript:alert(1)",
                "CNBC",
                date(2026, 12, 2),
            ),
        ],
    )

    html = client.get("/entitas/1").text
    section = _timeline_section(html)
    assert copy.ENTITY_TIMELINE in section

    moment_match = re.search(r'<li class="timeline-moment" data-event-id="301">.*?</li>\s*(?=</ol>|<li class="timeline-)', section, re.S)
    assert moment_match is not None, "moment <li> block missing"
    moment_html = moment_match.group(0)

    assert "Sri Mulyani bahas APBN 2027" in moment_html
    assert "1–2 Des 2026" in moment_html
    assert "5 artikel · 3 portal" in moment_html
    assert "Sudut Anggaran Belanja" in moment_html and "Kompas" in moment_html
    assert "Sudut Penerimaan Pajak" in moment_html and "Kontan" in moment_html
    assert "Sudut Utang &lt;script&gt;alert(1)&lt;/script&gt;" in moment_html and "CNBC Indonesia" in moment_html
    assert "<script>alert(1)</script>" not in html
    assert "javascript:" not in moment_html
    assert 'href="https://berita.test/11"' in moment_html
    assert 'target="_blank"' in moment_html and 'rel="noopener noreferrer"' in moment_html

    visible = test_rag_page._visible_text(section)
    for forbidden in ("salience", "skor", "score", "penting", "peringkat", "utama", "bobot"):
        assert not re.search(rf"\b{forbidden}\b", visible, re.I), f"forbidden importance/score word {forbidden!r} in {visible}"
    assert test_rag_page._reader_leaks(html) == []


def test_ac2_all_reader_text_from_web_copy_and_no_safe_filter():
    from newscrawler.core import web_copy as copy
    from tests.unit import test_rag_page

    for name in ("ENTITY_TIMELINE", "ENTITY_TIMELINE_COUNTS", "ENTITY_TIMELINE_ANGLES", "ENTITY_TIMELINE_MORE"):
        assert hasattr(copy, name), f"web_copy.{name} must exist (SYS-262)"
    assert hasattr(copy, "rentang_tanggal"), "web_copy.rentang_tanggal must exist (SYS-262)"

    tpl_dir = ROOT / "newscrawler" / "web" / "templates"
    assert (tpl_dir / "_entitas_timeline.html").exists(), "_entitas_timeline.html must exist (SYS-262)"

    test_rag_page.TestTemplates().test_no_template_turns_off_escaping()
    test_rag_page.TestTemplates().test_no_literal_reader_text_in_templates()
    test_rag_page.TestCopyFormatters().test_every_copy_string_is_indonesian()

    for name in ("ENTITY_TIMELINE", "ENTITY_TIMELINE_COUNTS", "ENTITY_TIMELINE_ANGLES", "ENTITY_TIMELINE_MORE"):
        val = getattr(copy, name)
        for forbidden in ("salience", "skor", "score", "penting", "peringkat", "utama", "bobot"):
            assert not re.search(rf"\b{forbidden}\b", val, re.I), f"{name}={val!r}"

    assert copy.rentang_tanggal(date(2026, 12, 1), date(2026, 12, 1)) == "1 Des 2026"
    assert copy.rentang_tanggal(date(2026, 12, 1), date(2026, 12, 3)) == "1–3 Des 2026"
    assert copy.rentang_tanggal(date(2026, 11, 30), date(2026, 12, 2)) == "30 Nov – 2 Des 2026"
    assert copy.rentang_tanggal(date(2026, 12, 30), date(2027, 1, 2)) == "30 Des 2026 – 2 Jan 2027"
