"""SYS-382 (#783): Story Fingerprint takes a link or a headline and lists similar headlines.

AC1  cluttered spellings of a stored link still find it; fast-feed-only links are "seen" (S2).
AC2  the states table in both languages; a headline needs a space and 4 content words; one GET form.
AC3  headlines of the last 3 WIB days / 72 h fast feed; score >= 0.50 with >= 3 shared words; max 5, one per
     portal, never the pasted link's own; the word index is reused for 5 minutes.
AC4  what a suggestion shows; escaping; public-safe stub; the empty texts.

The queries run on the SQLite stand-in of SYS-368. Page contract used below: `#sidik-similar` (section with
an h2), `#sidik-similar-list` > li, `#sidik-similar-empty`.
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import html as html_mod
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import ProgrammingError

import newscrawler.web.app as app_mod
from newscrawler.core import newsletter_copy as nc
from newscrawler.core import web_copy, web_copy_en
from newscrawler.web import svg_surfaces
from newscrawler.web.site_stats import SiteStatsCache
from tests.unit.test_sys368_acceptance import (
    SECRET_BODY,
    _by_id,
    _Db,
    _hrefs,
    _StatsClient,
    _text,
    _tree,
    _walk,
    no_network,  # noqa: F401  (fixture)
)

LANGS = ["en", "id"]
COPY = {"en": web_copy_en, "id": web_copy}
WIB = timezone(timedelta(hours=7))

SEEN = {"en": "We have seen this link in our fast feed, but it is not grouped into an event yet.",
        "id": "Tautan ini sudah terlihat di umpan cepat kami, tetapi belum dikelompokkan ke dalam peristiwa."}
HEADLINE_NOTE = {"en": "These headlines share words with yours and may be about different stories.",
                 "id": "Judul-judul ini mirip kata-katanya dan bisa jadi membahas peristiwa yang berbeda."}
OTHERS = {"en": "Similar headlines from other outlets", "id": "Judul serupa dari portal lain"}
YOURS = {"en": "Headlines similar to yours", "id": "Judul yang mirip dengan judul Anda"}
NONE_LINK = {"en": "No similar headlines yet. Try pasting the headline.",
             "id": "Belum ada judul serupa. Coba tempel judul beritanya."}
NONE_HEADLINE = {"en": "No similar headlines in the last 3 days.",
                 "id": "Belum ada judul serupa dalam 3 hari terakhir."}
ORIGIN = {"en": ("archive", "fast feed"), "id": ("arsip", "umpan cepat")}

WORDS = "zulfa gerbang pelabuhan sorong"          # four content words
FULL = "Zulfa Gerbang Pelabuhan Sorong"


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def _day(days_ago=0):
    return int((datetime.now(WIB) - timedelta(days=days_ago)).strftime("%Y%m%d"))


def _fmt(ts):
    return None if ts is None else ts.strftime("%Y-%m-%d %H:%M:%S")


class _World(_Db):
    def __init__(self, fast_table=True):
        super().__init__()
        if fast_table:
            self.db.execute("CREATE TABLE fast_lane_items (source TEXT, link TEXT UNIQUE, headline TEXT,"
                            " published_at TEXT, first_seen_at TEXT)")

    def stored(self, source, link, headline, days_ago=0, published="now", event=None, canonical=None):
        sid = self.next_sid
        self.next_sid += 1
        published = _now() - timedelta(days=days_ago) if published == "now" else published
        self.db.execute("INSERT INTO sitemaps VALUES (?, ?, ?, ?, ?, ?)",
                        (sid, source, headline, link, _fmt(published), _day(days_ago)))
        self.db.execute("INSERT INTO articles VALUES (?, ?)", (sid, SECRET_BODY))
        if event is not None:
            self.db.execute("INSERT INTO event_members VALUES (?, ?, ?, 'k')", (event, sid, canonical or sid))
        return sid

    def fast(self, source, link, headline, hours_ago=1, published="now", seen_hours_ago=None):
        seen = _now() - timedelta(hours=hours_ago if seen_hours_ago is None else seen_hours_ago)
        published = _now() - timedelta(hours=hours_ago) if published == "now" else published
        self.db.execute("INSERT INTO fast_lane_items VALUES (?, ?, ?, ?, ?)",
                        (source, link, headline, _fmt(published), _fmt(seen)))

    def index_reads(self):
        """Reads of a headline table that are not an exact link lookup."""
        return [s for s in self.sql
                if re.search(r"\b(from|join)\s+(sitemaps|fast_lane_items)\b", s, re.I)
                and not re.search(r"\blink\b\s*(=|IN)|event_id\s*=", s, re.I)]


def _mount(monkeypatch, db, ttl_s=0, clock=None):
    monkeypatch.delenv("NUSARADAR_PUBLIC_SAFE", raising=False)
    kwargs = {} if clock is None else {"clock": clock}
    store = svg_surfaces.SvgSurfaceStore(db, ttl_s=ttl_s, **kwargs)
    stats = SiteStatsCache(_StatsClient())
    news = SimpleNamespace(latest_edition_date=lambda: None, latest_edition_summary=lambda: None)
    monkeypatch.setattr(app_mod, "_get_svg_surface_store", lambda: store)
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: stats)
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: news)
    return TestClient(app_mod.app)


@pytest.fixture
def make(monkeypatch):
    def build(db=None, **kwargs):
        db = db or _World()
        return SimpleNamespace(db=db, client=_mount(monkeypatch, db, **kwargs), monkeypatch=monkeypatch)
    return build


@pytest.fixture
def world(make):
    return make()


def _look(w, value, lang="en"):
    return w.client.get("/sidik?" + urlencode({"url": value}), headers={"Cookie": f"ns2_lang={lang}"},
                        follow_redirects=False)


def _nodes(markup, ident):
    return [n for n in _walk(_tree(markup)) if n["attrs"].get("id") == ident]


def _message(response):
    return _text(_by_id(response.text, "sidik-message"))


def _rows(markup):
    if not _nodes(markup, "sidik-similar-list"):
        return []
    return [n for n in _walk(_by_id(markup, "sidik-similar-list")) if n["tag"] == "li"]


def _row_links(markup):
    return [[h for h in _hrefs(li) if not h.startswith("/")] for li in _rows(markup)]


def _heading(markup):
    return [_text(n) for n in _walk(_by_id(markup, "sidik-similar")) if n["tag"] == "h2"]


# ── AC1 ──────────────────────────────────────────────────────────────────────

BASE = "https://www.kompas.test/read/1/gerbang-baru"
BARE = "https://kompas.test/read/1/gerbang-baru"


@pytest.fixture
def linked(world):
    world.db.event(1)
    world.db.stored("KOMPAS", BASE + "?page=all", "Gerbang Baru", event=1)
    world.db.stored("JPNN", "https://jpnn.test/news/tanpa-www", "Tanpa Www", event=1)
    world.db.stored("DETIK", "https://m.detik.test/berita/seluler", "Seluler", event=1)
    world.db.stored("ANTARANEWS", "https://amp.antaranews.test/berita/amp-host", "Amp Host", event=1)
    world.db.stored("KONTAN", "https://www.kontan.test/a.php?id=7?page=all", "Id Tujuh", event=1)
    world.db.stored("CNN", "https://www.cnn.test/sendiri?page=all", "Sendiri")
    return world


@pytest.mark.parametrize("value", [
    BASE + "?fbclid=IwAR0abc", BASE + "?gclid=x1", BASE + "?igshid=y2", BASE + "?ref=wa",
    BASE + "?page=2", BASE + "?page=12&utm_source=a", BASE + "?single=1", BASE + "?amp=1",
    BASE + "/amp", BASE + "/amp/", BASE + "/amp?page=2", BASE + "?page=all&fbclid=z",
    BARE, BARE + "?fbclid=z",
    "https://m.kompas.test/read/1/gerbang-baru", "https://amp.kompas.test/read/1/gerbang-baru/amp",
    "https://www.jpnn.test/news/tanpa-www", "https://m.jpnn.test/news/tanpa-www",
    "https://detik.test/berita/seluler", "https://www.detik.test/berita/seluler",
    "https://antaranews.test/berita/amp-host", "https://www.antaranews.test/berita/amp-host",
    "https://www.kontan.test/a.php?id=7&fbclid=z", "https://m.kontan.test/a.php?ref=x&id=7&page=2",
    "https://www.kontan.test/a.php?id=7?page=all&amp=1",
])
def test_ac1_cluttered_spellings_reach_the_event(linked, no_network, value):  # noqa: F811
    r = _look(linked, value)
    assert (r.status_code, r.headers.get("location")) == (303, "/peristiwa/1/spektrum"), value
    assert no_network == []


def test_ac1_a_cluttered_stored_but_ungrouped_link_is_s3(linked):
    r = _look(linked, "https://m.cnn.test/sendiri/amp?fbclid=1&ref=2")
    assert r.status_code == 200 and _message(r) == web_copy_en.SIDIK_NOT_GROUPED


@pytest.mark.parametrize("value", [
    "https://www.kontan.test/a.php?id=8", "https://www.kontan.test/a.php",
    "https://www.kontan.test/a.php?fbclid=z", "https://www.kompas.test/read/1/gerbang",
    "https://news.kompas.test/read/1/gerbang-baru",
])
def test_ac1_other_parameters_and_hosts_still_tell_articles_apart(linked, value):
    assert _look(linked, value).status_code == 404


def test_ac1_lookups_are_exact_matches_never_like(linked):
    _look(linked, "https://m.kompas.test/read/9/lain/amp?fbclid=1")
    reads = [s for s in linked.db.sql if re.search(r"\bsitemaps\b|\bfast_lane_items\b", s)]
    assert any("fast_lane_items" in s for s in reads)
    assert not [s for s in reads if re.search(r"\bI?LIKE\b|~|position\s*\(|strpos", s, re.I)]
    assert all(re.search(r"\blink\b\s*(=|IN)", s, re.I) for s in reads), reads


FAST = "https://www.antaranews.test/berita/5939918/satu-dua"


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("value", [FAST, FAST + "?fbclid=1", FAST + "/amp",
                                   "https://m.antaranews.test/berita/5939918/satu-dua"])
def test_ac1_a_fast_feed_only_link_is_seen(world, lang, value):
    world.db.fast("ANTARANEWS", FAST, "Satu Dua")
    r = _look(world, value, lang)
    assert r.status_code == 200 and _message(r) == SEEN[lang]


def test_ac1_an_old_fast_feed_link_is_still_seen(world):
    world.db.fast("ANTARANEWS", FAST, "Satu Dua", hours_ago=200)
    assert _message(_look(world, FAST)) == SEEN["en"]


def test_ac1_a_missing_fast_feed_table_on_sqlite_means_not_seen(make):
    w = make(_World(fast_table=False))
    r = _look(w, "https://www.antaranews.test/berita/zulfa-gerbang-pelabuhan-sorong")
    assert r.status_code == 404 and _message(r) == web_copy_en.SIDIK_NOT_FOUND


class _PgMissing(_World):
    """Postgres raises 42P01 and leaves the transaction aborted until rolled back."""

    def __init__(self):
        super().__init__(fast_table=False)
        self.aborted = False

    @contextmanager
    def get_session(self):
        self.aborted = False
        yield SimpleNamespace(execute=self.execute, rollback=self.rollback)

    def rollback(self):
        self.aborted = False

    def execute(self, stmt, params=None):
        assert not self.aborted, "statement after a failed one without rollback"
        if "fast_lane_items" in str(stmt):
            self.aborted = True
            orig = Exception('relation "fast_lane_items" does not exist')
            orig.pgcode = "42P01"
            raise ProgrammingError(str(stmt), params, orig)
        return super().execute(stmt, params)


def test_ac1_a_missing_fast_feed_table_on_postgres_means_not_seen(make):
    w = make(_PgMissing())
    w.db.stored("KOMPAS", "https://www.kompas.test/a/zulfa", FULL)
    r = _look(w, "https://www.antaranews.test/berita/" + WORDS.replace(" ", "-"))
    assert r.status_code == 404 and len(_rows(r.text)) == 1


# ── AC2 ──────────────────────────────────────────────────────────────────────


@pytest.fixture
def states(world):
    world.db.event(1)
    world.db.stored("KOMPAS", "https://www.kompas.test/a/grouped", FULL, event=1)
    world.db.stored("JPNN", "https://www.jpnn.test/a/lone", "Lone")
    world.db.fast("ANTARANEWS", "https://www.antaranews.test/a/fast", "Fast")
    return world


@pytest.mark.parametrize("lang", LANGS)
def test_ac2_every_state_has_its_status_and_message(states, lang):
    c = COPY[lang]
    s1 = _look(states, "https://www.kompas.test/a/grouped", lang)
    assert (s1.status_code, s1.headers["location"]) == (303, "/peristiwa/1/spektrum")
    for value, status, message in (
        ("https://www.antaranews.test/a/fast", 200, SEEN[lang]),
        ("https://www.jpnn.test/a/lone", 200, c.SIDIK_NOT_GROUPED),
        ("https://www.jpnn.test/a/unseen", 404, c.SIDIK_NOT_FOUND),
        (FULL, 200, HEADLINE_NOTE[lang]),
        ("", 400, c.SIDIK_INVALID), ("kabar hari ini", 400, c.SIDIK_INVALID), ("bukan", 400, c.SIDIK_INVALID),
        ("www.kompas.test/read/1", 400, c.SIDIK_INVALID),
    ):
        r = _look(states, value, lang)
        assert (r.status_code, _message(r)) == (status, message), value


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("value", [
    "", "kabar hari ini", "bukan", "www.kompas.test/read/1",
    "zulfa gerbang pelabuhan",                            # three content words
    "yang di zulfa gerbang pelabuhan ini a b",            # stop words and one letters do not count
    "zulfa-gerbang-pelabuhan-sorong",                     # four words, no space
    "zulfa gerbang pelabuhan sorong\x00", "zulfa gerbang pelabuhan sorong " + "a" * 2048,
])
def test_ac2_invalid_inputs_are_400_with_no_list(states, lang, value):
    r = _look(states, value, lang)
    assert r.status_code == 400 and _message(r) == COPY[lang].SIDIK_INVALID, value[:40]
    assert not _nodes(r.text, "sidik-similar")
    assert not states.db.index_reads()


def test_ac2_a_similarity_match_never_redirects(states):
    r = _look(states, FULL)
    assert r.status_code == 200 and "location" not in r.headers
    assert len(_rows(r.text)) == 1


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("path", ["/", "/sidik"])
def test_ac2_one_get_form_that_takes_a_link_or_a_headline(world, lang, path):
    html = world.client.get(path, headers={"Cookie": f"ns2_lang={lang}"}).text
    forms = [n for n in _walk(_tree(html)) if n["tag"] == "form" and n["attrs"].get("action") == "/sidik"]
    assert len(forms) == 1
    form = forms[0]
    assert form["attrs"].get("method", "get").lower() == "get"
    assert not [k for n in [form, *_walk(form)] for k in n["attrs"] if k.startswith("hx-")]
    fields = [n for n in _walk(form) if n["tag"] == "input"]
    assert len(fields) == 1
    field = fields[0]["attrs"]
    assert (field["name"], field["type"], field["placeholder"]) == ("url", "text", "https://…")
    hint = COPY[lang].SIDIK_HINT.lower()
    words = {"en": ("link", "headline"), "id": ("tautan", "judul")}[lang]
    assert all(w in hint for w in words) and COPY[lang].SIDIK_HINT in html_mod.unescape(html)


# ── AC3 ──────────────────────────────────────────────────────────────────────


def _link(source, n=1):
    return f"https://www.{source.lower()}.test/a/{n}"


def test_ac3_the_window_is_three_wib_days_and_72_fast_hours(world):
    db = world.db
    db.stored("KOMPAS", _link("KOMPAS"), FULL, days_ago=2)
    db.stored("JPNN", _link("JPNN"), FULL, days_ago=3)
    db.fast("ANTARANEWS", _link("ANTARANEWS"), FULL, hours_ago=71)
    db.fast("CNBC", _link("CNBC"), FULL, hours_ago=73)
    got = {h[0] for h in _row_links(_look(world, FULL).text)}
    assert got == {_link("KOMPAS"), _link("ANTARANEWS")}


@pytest.mark.parametrize("extra,listed", [("", True), (" kilo", False)])
def test_ac3_score_must_reach_one_half(world, extra, listed):
    # every word appears in exactly one headline, so all weigh the same: 2*3/(4+8) = 0.50, 2*3/(4+9) = 0.46
    db = world.db
    db.stored("KOMPAS", _link("KOMPAS"), "zulfa gerbang pelabuhan echo foxtrot golf hotel india" + extra)
    db.stored("JPNN", _link("JPNN"), "sorong xray yankee")
    assert bool(_rows(_look(world, WORDS).text)) is listed


def test_ac3_two_shared_words_are_not_enough(world):
    world.db.stored("KOMPAS", _link("KOMPAS"), "zulfa gerbang")          # score 0.67, two words
    r = _look(world, WORDS)
    assert r.status_code == 200 and not _rows(r.text)


def test_ac3_best_first_at_most_five_one_per_portal(world):
    db = world.db
    extra = ["", " satu", " satu dua2", " satu dua2 tiga", " satu dua2 tiga empat", " satu dua2 tiga empat lima"]
    for i, source in enumerate(["KOMPAS", "JPNN", "CNBC", "CNN", "DETIK", "KONTAN"]):
        db.stored(source, _link(source), FULL + extra[i])
    db.fast("KOMPAS", _link("KOMPAS", 2), FULL + " satu dua2 tiga empat lima enam")
    got = [h[0] for h in _row_links(_look(world, FULL).text)]
    assert got == [_link(s) for s in ["KOMPAS", "JPNN", "CNBC", "CNN", "DETIK"]]


def test_ac3_a_link_never_lists_its_own_portal_and_a_headline_excludes_none(world):
    db = world.db
    db.stored("KOMPAS", _link("KOMPAS"), FULL)
    db.fast("KOMPAS", _link("KOMPAS", 2), FULL)
    db.stored("JPNN", _link("JPNN"), FULL)
    slug = WORDS.replace(" ", "-")
    for host in ("www.kompas.test", "m.kompas.test", "regional.kompas.test", "kompas.test"):
        got = [h[0] for h in _row_links(_look(world, f"https://{host}/x/{slug}").text)]
        assert got == [_link("JPNN")], host
    assert len(_rows(_look(world, FULL).text)) == 2


@pytest.mark.parametrize("path", [
    "/berita/5939918/zulfa-gerbang-pelabuhan-sorong",
    "/read/2026/12/28/337/3262388/zulfa-gerbang-pelabuhan-sorong/amp",
    "/N0BCgvVm-zulfa-gerbang-pelabuhan-sorong",
    "/news/zulfa-gerbang-pelabuhan-sorong-00-rgfwk-sfv653",
    "/berita/1953644-zulfa-gerbang-pelabuhan-sorong.html",
])
def test_ac3_a_links_words_come_from_its_slug_without_ids(world, path):
    world.db.stored("KOMPAS", _link("KOMPAS"), FULL)
    assert len(_rows(_look(world, "https://www.other.test" + path).text)) == 1


@pytest.mark.parametrize("value", [
    "https://www.other.test/a/zulfa-gerbang-pelabuhan",
    "https://www.other.test/nasional/politik/ekonomi/daerah/sorong",
])
def test_ac3_fewer_than_four_slug_words_run_no_headline_query(world, value):
    world.db.stored("KOMPAS", _link("KOMPAS"), FULL)
    r = _look(world, value)
    assert r.status_code == 404 and not _rows(r.text)
    assert not world.db.index_reads()


def test_ac3_the_word_index_is_reused_for_five_minutes(make, no_network):  # noqa: F811
    clock = [1000.0]
    w = make(ttl_s=300.0, clock=lambda: clock[0])
    w.db.stored("KOMPAS", _link("KOMPAS"), FULL)
    assert len(_rows(_look(w, FULL).text)) == 1
    built = len(w.db.index_reads())
    assert built >= 1
    clock[0] += 299
    assert len(_rows(_look(w, FULL, "id").text)) == 1
    assert len(w.db.index_reads()) == built
    clock[0] += 2
    w.db.stored("JPNN", _link("JPNN"), FULL)
    assert len(_rows(_look(w, FULL).text)) == 2
    assert len(w.db.index_reads()) == 2 * built
    assert no_network == []
    assert not [s for s in w.db.sql if re.search(r"extracted_text|\barticles\b|\bINSERT\b|\bUPDATE\b", s, re.I)]


# ── AC4 ──────────────────────────────────────────────────────────────────────

LINK_INPUT = "https://www.other.test/a/" + WORDS.replace(" ", "-")


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("state", ["s2", "s3", "s4", "s5"])
def test_ac4_heading_message_and_list(world, lang, state):
    db = world.db
    db.stored("KOMPAS", _link("KOMPAS"), FULL)
    value = {"s2": LINK_INPUT, "s3": LINK_INPUT, "s4": LINK_INPUT, "s5": FULL}[state]
    if state == "s2":
        db.fast("CNN", LINK_INPUT, "Lain")
    if state == "s3":
        db.stored("CNN", LINK_INPUT, "Lain")
    c = COPY[lang]
    r = _look(world, value, lang)
    message = {"s2": SEEN[lang], "s3": c.SIDIK_NOT_GROUPED, "s4": c.SIDIK_NOT_FOUND, "s5": HEADLINE_NOTE[lang]}
    assert r.status_code == (404 if state == "s4" else 200) and _message(r) == message[state]
    assert _heading(r.text) == [(YOURS if state == "s5" else OTHERS)[lang]]
    assert len(_rows(r.text)) == 1


@pytest.mark.parametrize("lang", LANGS)
def test_ac4_empty_lists(world, lang):
    link = _look(world, LINK_INPUT, lang)
    assert _text(_by_id(link.text, "sidik-similar-empty")) == NONE_LINK[lang]
    assert _heading(link.text) == [OTHERS[lang]]
    headline = _look(world, FULL, lang)
    assert headline.status_code == 200 and _message(headline) == NONE_HEADLINE[lang]
    assert not _rows(headline.text) and HEADLINE_NOTE[lang] not in html_mod.unescape(headline.text)


@pytest.mark.parametrize("lang", LANGS)
def test_ac4_each_item_shows_portal_origin_time_and_publisher_link(world, lang):
    db = world.db
    at = _now() - timedelta(hours=2)
    db.stored("KOMPAS", _link("KOMPAS"), FULL, published=at)
    db.fast("ANTARANEWS", _link("ANTARANEWS"), FULL + " satu", published=None, seen_hours_ago=3)
    r = _look(world, FULL, lang)
    rows = _rows(r.text)
    archive, fast = ORIGIN[lang]
    seen = (_now() - timedelta(hours=3)).replace(tzinfo=timezone.utc)
    for row, source, origin, moment in ((rows[0], "KOMPAS", archive, at.replace(tzinfo=timezone.utc)),
                                        (rows[1], "ANTARANEWS", fast, seen)):
        text = _text(row)
        assert nc.outlet(source) in text and origin in text
        label = COPY[lang].waktu_wib(moment.astimezone(WIB))
        assert label[:-7] in text and "WIB" in text, (label, text)
        anchors = [n for n in _walk(row) if n["tag"] == "a" and n["attrs"].get("href") == _link(source)]
        assert len(anchors) == 1
        assert anchors[0]["attrs"]["target"] == "_blank"
        assert anchors[0]["attrs"]["rel"] == "noopener noreferrer"
        assert FULL in _text(anchors[0])
        assert not [h for h in _hrefs(row) if h.startswith("/peristiwa/")]


def test_ac4_an_undated_archive_item_shows_no_time(world):
    world.db.stored("KOMPAS", _link("KOMPAS"), FULL, published=None)
    assert "WIB" not in _text(_rows(_look(world, FULL).text)[0])


def test_ac4_only_http_links_are_linked(world):
    world.db.stored("KOMPAS", "javascript:alert(1)", FULL)
    r = _look(world, FULL)
    assert len(_rows(r.text)) == 1 and _hrefs(_rows(r.text)[0]) == []
    assert "javascript:alert" not in r.text


def test_ac4_headlines_are_decoded_then_escaped(world):
    world.db.fast("ANTARANEWS", _link("ANTARANEWS"),
                  "Zulfa&#039;s Gerbang &amp; Pelabuhan Sorong &lt;script&gt;alert(1)&lt;/script&gt;")
    r = _look(world, FULL)
    assert "<script>alert(1)" not in r.text and "&amp;amp;" not in r.text and "&amp;#039;" not in r.text
    assert "Zulfa's Gerbang & Pelabuhan Sorong <script>alert(1)</script>" in _text(_rows(r.text)[0])
    templates = Path(app_mod.__file__).parent / "templates"
    for path in templates.glob("*sidik*.html"):
        assert not re.search(r"\|\s*safe\b", path.read_text(encoding="utf-8")), path.name


@pytest.mark.parametrize("lang", LANGS)
def test_ac4_a_grouped_item_links_its_live_event_with_that_pages_counts(world, lang):
    db = world.db
    db.event(2)
    db.event(1, "retired", 2)
    first = db.stored("KOMPAS", _link("KOMPAS"), FULL, event=1)
    db.db.execute("UPDATE event_members SET event_id = 2 WHERE sitemap_id = ?", (first,))
    db.stored("JPNN", _link("JPNN"), "lain satu", event=2)
    db.stored("CNN", _link("CNN"), "lain dua", event=2, canonical=first)
    retired_member = db.stored("CNBC", _link("CNBC"), FULL + " satu", event=1)
    assert retired_member
    db.fast("DETIK", _link("KOMPAS"), "tidak dipakai")          # same link as the archive row
    rows = _rows(_look(world, FULL, lang).text)
    c = COPY[lang]
    for row in rows[:2]:
        assert "/peristiwa/2/spektrum" in _hrefs(row), _text(row)
    page = world.client.get("/peristiwa/2/spektrum", headers={"Cookie": f"ns2_lang={lang}"}).text
    for ident, template in (("sidik-outlets", c.SIDIK_OUTLETS), ("sidik-groups", c.SIDIK_GROUPS),
                            ("sidik-texts", c.SIDIK_TEXTS)):
        counted = _text(_by_id(page, ident))
        assert counted in _text(rows[0]), (ident, counted, _text(rows[0]))
        assert re.fullmatch(template.replace("{n}", r"\d+"), counted)


FIGURE = "Harga Emas Antam Gerbang Sorong Naik Rp2.500.000 per Gram"
ENCODED_FIGURE = "IHSG Gerbang Sorong Pelabuhan Zulfa Ditutup di &#55;&#46;500"


@pytest.mark.parametrize("headline,query,figure", [
    (FIGURE, "harga emas antam gerbang sorong", "2.500.000"),
    (ENCODED_FIGURE, "ihsg gerbang sorong pelabuhan zulfa", "7.500"),
])
def test_ac4_public_safe_shortens_a_market_figure(world, headline, query, figure):
    world.db.fast("ANTARANEWS", _link("ANTARANEWS"), headline)
    safe = _rows(_look(world, query).text)
    assert len(safe) == 1
    from newscrawler.core import public_safe
    stub = public_safe.link_card_headline(html_mod.unescape(headline), nc.outlet("ANTARANEWS"))
    assert stub in _text(safe[0]) and figure not in _text(safe[0])
    world.monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
    assert html_mod.unescape(headline) in _text(_rows(_look(world, query).text)[0])


@pytest.mark.parametrize("lang", LANGS)
def test_ac4_no_article_text_appears(world, lang):
    world.db.stored("KOMPAS", _link("KOMPAS"), FULL)
    assert SECRET_BODY not in _look(world, FULL, lang).text


def test_sqlite_stand_in_raises_for_a_missing_table():
    with pytest.raises(sqlite3.OperationalError):
        _World(fast_table=False).execute("SELECT link FROM fast_lane_items")
