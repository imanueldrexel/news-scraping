"""SYS-367 (#765): no source-less media matrix, framing compass or rising-name lists; event pages are titled
by headline.

AC1  /peristiwa/{id}/spektrum (3 outlets, id and en): the cascade, no compass, no "Dua Kutub" panel, no SQL
     naming event_framing_scores.
AC2  /media/peta is 404, nothing links to it, no SQL names outlet_alignment_edges, the media inspector is 200.
AC3  header, rail and mobile menu never link /grup; /jaringan only in the rail and the "More" menu; no
     peta-grup link on an entity page; the three group URLs still answer by direct URL.
AC4  no rising heading, tab or chips on /, /entitas, /entitas?tab=lonjakan; / runs no rising query; /entitas
     opens on emiten; name search still works.
AC5  a NULL-label event is titled by its earliest member's headline and outlet.

The event, member and article queries run on an in-memory SQLite database, so ordering, limits and NULLs are
the database's own behaviour. `to_timestamp` is registered as Postgres defines it (epoch seconds).
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import re
import sqlite3
from collections import namedtuple
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import ProgrammingError

import newscrawler.web.app as app_mod
from newscrawler.core import newsletter_copy as nc
from newscrawler.web import entity_pages, svg_surfaces
from newscrawler.web.entity_pages import EntityRow, ListedIssuerRow, RisingRow
from newscrawler.web.site_stats import SiteStatsCache
from tests.unit.test_sys326_acceptance import _FakeGroupRadarStore

ENTITY = 101
T0 = datetime(2026, 11, 24, 8, 0, 0)

EARLIEST = "OJK Umumkan Aturan Baru Bunga Kredit Digital"
UNDATED_ONE = "Berita Tanpa Tanggal Terbit Satu"
UNDATED_TWO = "Berita Tanpa Tanggal Terbit Dua"
BENCHMARK = "IHSG Ditutup Menguat 1,2% ke Level 8.500"
BENCHMARK_LATER = "Pelaku Pasar Menunggu Keputusan Bank Sentral"

EV_MANY, EV_UNDATED, EV_BENCH, EV_EMPTY = 1, 2, 3, 4


# ── a SQLite-backed stand-in for the Postgres session ────────────────────────


def _fmt(ts):
    return None if ts is None else ts.strftime("%Y-%m-%d %H:%M:%S")


def _value(v):
    if isinstance(v, str):
        if re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", v):
            return datetime.strptime(v, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        if re.fullmatch(r"\d{4}-\d\d-\d\d", v):
            return date.fromisoformat(v)
    return v


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        return self._rows[0][0] if self._rows else None

    def __iter__(self):
        return iter(self._rows)


def _database():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.create_function("to_timestamp", 1,
                       lambda x: None if x is None else _fmt(datetime(1970, 1, 1) + timedelta(seconds=x)))
    db.executescript(
        "CREATE TABLE entities (entity_id INTEGER, name TEXT, entity_type TEXT, ticker TEXT, mention_count INTEGER);"
        "CREATE TABLE events (event_id INTEGER, label TEXT, event_date TEXT, first_date TEXT, last_date TEXT,"
        " n_articles INTEGER, n_canonical INTEGER, n_outlets INTEGER);"
        "CREATE TABLE event_members (event_id INTEGER, sitemap_id INTEGER);"
        "CREATE TABLE sitemaps (sitemap_id INTEGER, sources TEXT, headline TEXT, link TEXT,"
        " published_at TEXT, posted_at INTEGER);"
        "CREATE TABLE entity_effective_ownership (as_of TEXT);"
        "CREATE TABLE entity_structural_gaps (as_of TEXT);"
        "CREATE TABLE outlet_intelligence_stats (as_of TEXT, source TEXT, beat TEXT, events_participated INTEGER,"
        " first_mover_wins INTEGER, first_mover_rate REAL, exclusivity_rate REAL, empirical_authority REAL);"
        "CREATE TABLE story_arc_edges (arc_id INTEGER, parent_event_id INTEGER, child_event_id INTEGER,"
        " cosine_sim REAL, idf_jaccard REAL, link_method TEXT);"
    )
    db.execute("INSERT INTO entities VALUES (?, 'Otoritas Jasa Keuangan', 'ORGANIZATION', NULL, 120)", (ENTITY,))
    db.execute("INSERT INTO outlet_intelligence_stats VALUES ('2026-12-20', 'KOMPAS', 'all', 12, 3, 0.2, 0.3, 0.7)")
    for eid in (EV_MANY, EV_UNDATED, EV_BENCH, EV_EMPTY):
        db.execute("INSERT INTO events VALUES (?, NULL, '2026-11-24', '2026-11-24', '2026-11-25', 9, 9, 3)", (eid,))
    for parent, child in ((EV_MANY, EV_UNDATED), (EV_UNDATED, EV_BENCH), (EV_BENCH, EV_EMPTY)):
        db.execute("INSERT INTO story_arc_edges VALUES (45, ?, ?, 0.9, 0.5, 'deterministic_high')", (parent, child))

    def member(eid, sid, source, headline, published):
        db.execute("INSERT INTO sitemaps VALUES (?, ?, ?, ?, ?, 20261124)",
                   (sid, source, headline, f"https://example.test/{sid}", _fmt(published)))
        db.execute("INSERT INTO event_members VALUES (?, ?)", (eid, sid))

    # EV_MANY: an undated article and 58 later ones come first; the earliest dated one is the 60th member.
    member(EV_MANY, 1, "DETIK", UNDATED_ONE, None)
    for i in range(2, 60):
        member(EV_MANY, i, "KOMPAS" if i % 2 else "CNBC", f"Kabar Susulan Nomor {i}", T0 + timedelta(minutes=i))
    member(EV_MANY, 60, "KONTAN", EARLIEST, T0)
    # EV_UNDATED: nothing is dated.
    member(EV_UNDATED, 201, "DETIK", UNDATED_ONE, None)
    member(EV_UNDATED, 202, "CNBC", UNDATED_TWO, None)
    # EV_BENCH: the earliest headline carries a benchmark figure.
    member(EV_BENCH, 301, "CNBC", BENCHMARK_LATER, T0 + timedelta(minutes=30))
    member(EV_BENCH, 302, "KOMPAS", BENCHMARK, T0)
    db.commit()
    return db


class _Db:
    """get_session() over the SQLite database; every statement is logged."""

    def __init__(self):
        self.db = _database()
        self.sql = []

    @contextmanager
    def get_session(self):
        yield SimpleNamespace(execute=self.execute, rollback=lambda: None)

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self.sql.append(sql)
        params = dict(params or {})
        if sql.strip().upper().startswith("SET "):
            return _Result([])
        if re.search(r"\bFROM\s+story_arcs\b", sql, re.I):      # array column: no SQLite form
            row = namedtuple("Arc", "arc_id root_event_id title start_date last_date event_count")
            return _Result([row(45, EV_MANY, "Aturan Bunga", date(2026, 11, 24), date(2026, 11, 25), 4)])

        def expand(name):
            values = list(params.pop(name))
            names = []
            for i, v in enumerate(values):
                params[f"{name}_{i}"] = v
                names.append(f":{name}_{i}")
            return ", ".join(names) or "NULL"

        sql = re.sub(r"=\s*ANY\(\s*:(\w+)\s*\)", lambda m: f"IN ({expand(m.group(1))})", sql)
        sql = re.sub(r"IN\s+\(?__\[POSTCOMPILE_(\w+)\]\)?", lambda m: f"IN ({expand(m.group(1))})", sql)
        sql = re.sub(r"IN\s+:(\w+)", lambda m: f"IN ({expand(m.group(1))})", sql)
        try:
            cur = self.db.execute(sql, params)
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc):
                raise ProgrammingError(sql, params, SimpleNamespace(pgcode="42P01"))
            raise
        row = namedtuple("Row", [d[0] for d in cur.description], rename=True)
        return _Result([row(*[_value(v) for v in r]) for r in cur.fetchall()])


# ── a fake entity store with a weekly burst ──────────────────────────────────

BURST_PERSON = "Purbaya Yudhi Sadewa"
BURST_ORG = "Badan Gizi Nasional"


class _Entities:
    rows = {
        ENTITY: EntityRow(ENTITY, "Otoritas Jasa Keuangan", "ORGANIZATION", 120, None),
        103: EntityRow(103, "Bank Syariah Indonesia", "ORGANIZATION", 250, "BRIS"),
        501: EntityRow(501, BURST_PERSON, "PERSON", 90, None),
        502: EntityRow(502, BURST_ORG, "ORGANIZATION", 80, None),
    }

    def entity(self, eid):
        return self.rows.get(eid)

    def names(self, eid):
        return [self.rows[eid].name]

    def search(self, q):
        return [r for r in self.rows.values() if q.lower() in r.name.lower()]

    def listed_issuers(self, limit=50):
        return [ListedIssuerRow(103, "Bank Syariah Indonesia", "BRIS", "Keuangan", 250)]

    def macro_leaders_7d(self, today, limit=20, kind=""):
        return []

    def rising_entities(self, as_of):
        return _burst()

    def recent_article_ids(self, ids, as_of):
        return {i: set() for i in ids}

    def latest_headlines_for_entities(self, ids, as_of):
        return {}

    def weekly_mentions(self, eid, since):
        return []

    def recent_articles(self, eid, limit):
        return []

    def comention_pairs(self, eid, limit):
        return []

    def shared_articles(self, eid, others, since, per_pair=20):
        return {}

    def listed(self, eid):
        return ("BRIS", "Keuangan") if eid == 103 else None

    def ksei_holders(self, eid):
        return []

    def ksei_edges(self):
        return []

    def listed_entities(self, ids):
        return {}

    def timeline(self, eid, before_date=None, before_id=None, limit=20):
        return []


def _burst():
    return [RisingRow(501, BURST_PERSON, "PERSON", None, 90, 2),
            RisingRow(502, BURST_ORG, "ORGANIZATION", None, 80, 2)]


class _StatsClient:
    """The two corpus queries of SiteStatsCache; logs everything it is asked."""

    def __init__(self):
        self.sql = []

    @contextmanager
    def get_session(self):
        def execute(stmt, params=None):
            sql = str(stmt)
            self.sql.append(sql)
            if "GROUP BY s.sources" in sql:
                return _Result([SimpleNamespace(source="KONTAN", n=1000, active=True)])
            return _Result([])

        yield SimpleNamespace(execute=execute)


@pytest.fixture
def world(monkeypatch):
    monkeypatch.delenv("NUSARADAR_PUBLIC_SAFE", raising=False)
    db, entities, stats_client = _Db(), _Entities(), _StatsClient()
    store = svg_surfaces.SvgSurfaceStore(db, ttl_s=0)
    stats = SiteStatsCache(stats_client)
    news = SimpleNamespace(latest_edition_date=lambda: None, latest_edition_summary=lambda: None,
                           list_editions=lambda: [])

    def no_jaringan():
        raise RuntimeError("no network data in this test")

    rising_calls = []
    monkeypatch.setattr(entity_pages.EntityStore, "rising_entities",
                        lambda self, as_of: rising_calls.append("store") or _burst())
    monkeypatch.setattr(entity_pages.EntityStore, "recent_article_ids", lambda self, ids, as_of: {i: set() for i in ids})
    monkeypatch.setattr(app_mod, "_get_svg_surface_store", lambda: store)
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: stats)
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: news)
    monkeypatch.setattr(app_mod, "_get_group_radar_store", lambda: _FakeGroupRadarStore())
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: entities)
    monkeypatch.setattr(app_mod, "_get_jaringan_service", no_jaringan)
    return SimpleNamespace(client=TestClient(app_mod.app), db=db, stats_client=stats_client,
                           rising_calls=rising_calls, monkeypatch=monkeypatch)


def _get(world, path, lang="id", hx=False, status=200):
    headers = {"Cookie": f"ns2_lang={lang}"}
    if hx:
        headers["HX-Request"] = "true"
    r = world.client.get(path, headers=headers)
    assert r.status_code == status, (path, lang, hx, r.status_code)
    return r.text


# ── HTML reading ─────────────────────────────────────────────────────────────


class _Regions(HTMLParser):
    """(href, regions) of every <a>; the text of elements picked by id, class or tag."""

    def __init__(self):
        super().__init__()
        self.links, self.classes, self.texts, self._stack = [], set(), [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = set((a.get("class") or "").split())
        self.classes |= classes
        region = next((r for r in ("topbar", "rail-nav", "mobile-nav", "mobile-more") if r in classes), None)
        if tag not in ("link", "meta", "br", "img", "input", "path", "circle", "line", "rect", "hr"):
            self._stack.append((tag, region))
        # The ID | EN toggle reloads the current page; it is not a navigation link (test defect, see the ledger).
        if tag == "a" and a.get("href") is not None and "data-lang-toggle" not in a:
            self.links.append((a["href"], frozenset(r for _, r in self._stack if r)))

    def handle_endtag(self, tag):
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                del self._stack[i:]
                break


def _parse(html):
    p = _Regions()
    p.feed(html)
    return p


def _in(html, region):
    return [h for h, regions in _parse(html).links if region in regions]


def _text(html, pattern):
    """The whitespace-normalised, unescaped text of the first match of `pattern` (group 1)."""
    import html as html_mod
    m = re.search(pattern, html, re.S)
    assert m, pattern
    return " ".join(html_mod.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split())


# ── AC1 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("lang", ["id", "en"])
@pytest.mark.parametrize("hx", [False, True])
def test_ac1_spectrum_is_a_cascade_without_compass_or_two_pole_panel(world, lang, hx):
    html = _get(world, f"/peristiwa/{EV_MANY}/spektrum", lang, hx=hx)

    assert "svg-gantt-bar" in html
    for source in ("KONTAN", "KOMPAS", "CNBC"):
        assert f"/media/{source}/inspector" in html
    assert "svg-compass" not in html
    for gone in ("Dua Kutub", "Two Poles", "Headline Poles", "Kompas Framing", "Framing Compass",
                 "Institusional", "Institutional"):
        assert gone.lower() not in html.lower(), gone
    assert len(re.findall(r"<svg\b[^>]*class=\"svg-diagram\"", html)) == 1
    assert len(re.findall(r"<h2\b", html[html.index('id="svg-spektrum"'):].split("</section>")[0])) == 1
    assert not [q for q in world.db.sql if "event_framing_scores" in q.lower()]


# ── AC2 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("hx", [False, True])
def test_ac2_media_matrix_is_gone(world, hx):
    _get(world, "/media/peta", hx=hx, status=404)


@pytest.mark.parametrize("lang", ["id", "en"])
def test_ac2_no_page_links_to_the_matrix_and_no_sql_reads_it(world, lang):
    group = re.search(r'href="(/grup/[^"?#]+)', _get(world, "/grup", lang)).group(1)
    pages = ["/", "/entitas", f"/entitas/{ENTITY}", "/entitas/103", "/grup", group, "/edisi", "/jaringan",
             f"/entitas/{ENTITY}/peta-grup", f"/entitas/{ENTITY}/alur", f"/peristiwa/{EV_MANY}/spektrum",
             f"/peristiwa/{EV_MANY}/inspector", "/media/KOMPAS/inspector"]
    for path in pages:
        for hx in (False, True):
            html = _get(world, path, lang, hx=hx)
            assert "/media/peta" not in html, (path, hx)
            assert 'href=""' not in html, (path, hx)
    assert not [q for q in world.db.sql if "outlet_alignment_edges" in q.lower()]


def test_ac2_media_inspector_still_answers(world):
    html = _get(world, "/media/KOMPAS/inspector")
    assert nc.outlet("KOMPAS") in html and "data-inspector-close" in html


# ── AC3 ──────────────────────────────────────────────────────────────────────

NAV_PAGES = ["/", "/entitas", f"/entitas/{ENTITY}", "/entitas/103", "/grup", "/grup/200", "/edisi", "/jaringan",
             f"/entitas/{ENTITY}/peta-grup", f"/entitas/{ENTITY}/alur", f"/peristiwa/{EV_MANY}/spektrum"]


def _path_of(href):
    return re.split(r"[?#]", href, maxsplit=1)[0]


@pytest.mark.parametrize("lang", ["id", "en"])
@pytest.mark.parametrize("path", NAV_PAGES)
def test_ac3_navigation_has_no_group_radar_and_places_jaringan(world, path, lang):
    html = _get(world, path, lang)
    header, rail, mobile = (_in(html, r) for r in ("topbar", "rail-nav", "mobile-nav"))
    assert header and rail and mobile, path

    for region in (header, rail, mobile):
        assert not [h for h in region if _path_of(h) == "/grup" or h.startswith("/grup/")], region
    assert "/jaringan" in rail
    assert _in(html, "mobile-more") == ["/jaringan"]
    assert not [h for h in header if "jaringan" in h]
    assert not [h for h, r in _parse(html).links if "mobile-nav" in r and "mobile-more" not in r and "jaringan" in h]


@pytest.mark.parametrize("path", NAV_PAGES[:-4] + NAV_PAGES[-3:])
def test_ac3_without_jaringan_there_is_no_more_menu(world, path):
    world.monkeypatch.setattr(app_mod.app.router, "routes",
                              [r for r in app_mod.app.router.routes if getattr(r, "path", None) != "/jaringan"])
    parsed = _parse(_get(world, path))
    assert "mobile-nav" in parsed.classes
    assert "mobile-more" not in parsed.classes and "mobile-more-toggle" not in parsed.classes
    assert not [h for h, r in parsed.links if _path_of(h) == "/jaringan"]


@pytest.mark.parametrize("entity_id", [ENTITY, 103])
def test_ac3_entity_page_has_no_ownership_pyramid_link(world, entity_id):
    hrefs = [h for h, _ in _parse(_get(world, f"/entitas/{entity_id}")).links]
    assert f"/entitas/{entity_id}/alur" in hrefs
    assert not [h for h in hrefs if "peta-grup" in h], hrefs


@pytest.mark.parametrize("path", ["/grup", "/grup/200", f"/entitas/{ENTITY}/peta-grup"])
def test_ac3_group_pages_still_answer_by_direct_url(world, path):
    assert "<main" in _get(world, path)


# ── AC4 ──────────────────────────────────────────────────────────────────────


def _assert_no_rising(html):
    html = re.sub(r"<a\b[^>]*\bdata-lang-toggle\b.*?</a>", "", html, flags=re.S)   # it echoes the request URL
    for gone in ("Naik daun", "Rising this week", "rising-heading", "tab-panel-lonjakan", "tab=lonjakan",
                 "trending-deck", "entity-pill", BURST_PERSON, BURST_ORG):
        assert gone not in html, gone


@pytest.mark.parametrize("lang", ["id", "en"])
def test_ac4_home_shows_no_rising_names_and_runs_no_rising_query(world, lang):
    _assert_no_rising(_get(world, "/", lang))
    assert world.stats_client.sql, "the corpus stats were read"
    assert world.rising_calls == []
    assert not [q for q in world.stats_client.sql if "entit" in q.lower()], world.stats_client.sql


@pytest.mark.parametrize("lang", ["id", "en"])
@pytest.mark.parametrize("hx", [False, True])
@pytest.mark.parametrize("path", ["/entitas", "/entitas?tab=lonjakan", "/entitas?jenis=PERSON",
                                  "/entitas?tab=lonjakan&jenis=ORGANIZATION"])
def test_ac4_directory_opens_on_issuers(world, path, hx, lang):
    html = _get(world, path, lang, hx=hx)
    _assert_no_rising(html)
    assert 'id="tab-panel-emiten"' in html
    selected = re.findall(r'aria-selected="true"\s+href="([^"]+)"', html)
    assert len(selected) == 1 and selected[0].startswith("/entitas?tab=emiten"), selected
    assert len(re.findall(r'role="tab"', html)) == 2


@pytest.mark.parametrize("hx", [False, True])
def test_ac4_search_still_finds_a_bursting_person(world, hx):
    html = _get(world, "/entitas?q=Purbaya", hx=hx)
    assert 'href="/entitas/501"' in html and BURST_PERSON in html


# ── AC5 ──────────────────────────────────────────────────────────────────────


def _titles(world, event_id, lang="id"):
    """The title as each of the four surfaces prints it."""
    page = _get(world, f"/peristiwa/{event_id}/spektrum", lang)
    fragment = _get(world, f"/peristiwa/{event_id}/spektrum", lang, hx=True)
    inspector = _get(world, f"/peristiwa/{event_id}/inspector", lang)
    alur = _get(world, f"/entitas/{ENTITY}/alur", lang)
    heading = r'id="svg-spektrum-heading"[^>]*>(.*?)</h1>'
    node = (rf'href="/peristiwa/{event_id}/spektrum"\s+hx-get="/peristiwa/{event_id}/inspector".*?'
            r'<span(?![^>]*svg-tree-meta)[^>]*>(.*?)</span>')
    aria = rf'aria-label="([^"]*)"\s+hx-get="/peristiwa/{event_id}/inspector"'
    return {
        "page": _text(page, heading),
        "browser tab": _text(page, r"<title>(.*?)</title>").split("—", 1)[1].strip(),
        "fragment": _text(fragment, heading),
        "inspector": _text(inspector, r'class="inspector-name"[^>]*>(.*?)</h2>'),
        "alur list": _text(alur, node),
        "alur node": _text(alur, aria),
    }


def _assert_headline(title, headline, source, where):
    want = rf"{re.escape(headline)}\s*[—–·|(,:-]?\s*{re.escape(nc.outlet(source))}\)?"
    matcher = re.match if where == "alur node" else re.fullmatch   # the node label adds date and outlet count
    assert matcher(want, title), (where, title)


@pytest.mark.parametrize("lang", ["id", "en"])
def test_ac5_title_is_the_earliest_of_all_members_and_its_outlet(world, lang):
    for where, title in _titles(world, EV_MANY, lang).items():
        _assert_headline(title, EARLIEST, "KONTAN", where)


def test_ac5_undated_article_does_not_lead_the_cascade(world):
    html = _get(world, f"/peristiwa/{EV_MANY}/spektrum")
    order = re.findall(r'class="svg-node-title"[^>]*>([^<]*)</text>', html)
    assert order[0] == nc.outlet("KONTAN") and order[-1] == nc.outlet("DETIK"), order
    assert "01 Jan 1970" not in html and "1970" not in html


def test_ac5_undated_member_is_used_when_no_member_is_dated(world):
    for where, title in _titles(world, EV_UNDATED).items():
        source, headline = ("DETIK", UNDATED_ONE) if UNDATED_ONE in title else ("CNBC", UNDATED_TWO)
        _assert_headline(title, headline, source, where)


def test_ac5_benchmark_headline_is_a_link_card_stub_in_public_safe_mode(world):
    for where, title in _titles(world, EV_BENCH).items():
        assert "ringkasan pasar" in title, (where, title)
        assert nc.outlet("KOMPAS") in title, (where, title)
        assert "1,2%" not in title and "8.500" not in title and BENCHMARK_LATER not in title, (where, title)


def test_ac5_benchmark_headline_is_printed_in_the_private_view(world):
    world.monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
    for where, title in _titles(world, EV_BENCH).items():
        _assert_headline(title, BENCHMARK, "KOMPAS", where)


@pytest.mark.parametrize("lang,fallback", [("id", "Peristiwa #{}"), ("en", "Event #{}")])
def test_ac5_event_number_only_for_an_event_without_members(world, lang, fallback):
    for where, title in _titles(world, EV_EMPTY, lang).items():
        if where == "alur node":
            assert title.startswith(fallback.format(EV_EMPTY)), title
        else:
            assert title == fallback.format(EV_EMPTY), (where, title)
    for event_id in (EV_MANY, EV_UNDATED, EV_BENCH):
        for where, title in _titles(world, event_id, lang).items():
            assert fallback.format(event_id) not in title, (where, title)


def test_ac5_a_stored_label_still_wins(world):
    world.db.db.execute("UPDATE events SET label = 'Label Tersimpan' WHERE event_id = ?", (EV_MANY,))
    for where, title in _titles(world, EV_MANY).items():
        assert title.startswith("Label Tersimpan"), (where, title)
