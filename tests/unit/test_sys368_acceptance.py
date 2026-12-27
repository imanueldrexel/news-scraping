"""SYS-368 (#767): Sidik Berita -- look up a news link, see its outlets, media groups and distinct texts.

AC1  /sidik finds a stored link in every listed spelling, follows successor_id, exact matches, no outbound call.
AC2  unknown / not grouped / invalid: three messages, 404 / 200 / 400, the pasted value escaped.
AC3  17 articles, 16 outlets, 11 media groups, 7 texts; an unmapped outlet is its own group.
AC4  more than 48 members: counts over all; earliest first in WIB; undated last without a time; "+N".
AC5  both languages: only "nearly identical text"; no banned word; no article text; a no-JS form on /.

The queries run on an in-memory SQLite database, so matching, joins and NULLs are a database's behaviour.
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import html as html_mod
import re
import socket
import sqlite3
from collections import namedtuple
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import media_reach
from newscrawler.core import newsletter_copy as nc
from newscrawler.web import svg_surfaces
from newscrawler.web.site_stats import SiteStatsCache

LANGS = ["id", "en"]
T0 = datetime(2026, 11, 24, 1, 0, 0)          # UTC; 08.00 WIB
SECRET_BODY = "RAHASIA-ISI-ARTIKEL-TERSIMPAN"

EV_SIMPLE, EV_COUNTS, EV_UNDATED_SHOWN, EV_LONG, EV_EXACT = 1, 2, 3, 4, 5
EV_RETIRED, EV_RETIRED_MID, EV_SUCCESSOR, EV_RETIRED_NOWHERE = 10, 11, 12, 13

STORED = "https://www.kompas.test/read/1/judul?page=all"
STORED_PLAIN = "https://www.jpnn.test/news/dua"
STORED_ID = "https://www.kontan.test/a.php?id=7?page=all"        # the crawler appends ?page=all to any query
STORED_RETIRED = "https://www.detik.test/pensiun?page=all"
STORED_NOWHERE = "https://www.detik.test/pensiun-tanpa-penerus?page=all"
STORED_LONE = "https://www.detik.test/sendiri?page=all"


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

    first = fetchone

    def scalar(self):
        return self._rows[0][0] if self._rows else None

    def __iter__(self):
        return iter(self._rows)


class _Db:
    """get_session() over SQLite; every statement and its parameters are logged."""

    def __init__(self):
        self.sql, self.params, self.next_sid = [], [], 1
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.executescript(
            "CREATE TABLE events (event_id INTEGER, status TEXT, successor_id INTEGER, label TEXT, event_date TEXT,"
            " first_date TEXT, last_date TEXT, n_articles INTEGER, n_canonical INTEGER, n_outlets INTEGER);"
            "CREATE TABLE event_members (event_id INTEGER, sitemap_id INTEGER UNIQUE, canonical_sitemap_id INTEGER,"
            " atom_key TEXT);"
            "CREATE TABLE sitemaps (sitemap_id INTEGER, sources TEXT, headline TEXT, link TEXT UNIQUE,"
            " published_at TEXT, posted_at INTEGER);"
            "CREATE TABLE articles (sitemap_id INTEGER, extracted_text TEXT);"
        )

    def event(self, eid, status="active", successor=None):
        # the stored counts are stale on purpose: the page counts its members
        self.db.execute("INSERT INTO events VALUES (?, ?, ?, ?, '2026-11-24', '2026-11-24', '2026-11-25', 3, 3, 3)",
                        (eid, status, successor, f"Peristiwa Uji {eid}"))

    def article(self, source, link=None, headline=None, published=None, event=None, canonical=None):
        sid = self.next_sid
        self.next_sid += 1
        link = link or f"https://example.test/{sid}?page=all"
        headline = headline or f"Judul Nomor {sid}"
        self.db.execute("INSERT INTO sitemaps VALUES (?, ?, ?, ?, ?, 20261124)",
                        (sid, source, headline, link, _fmt(published)))
        self.db.execute("INSERT INTO articles VALUES (?, ?)", (sid, SECRET_BODY))
        if event is not None:
            self.db.execute("INSERT INTO event_members VALUES (?, ?, ?, 'k')", (event, sid, canonical or sid))
        return sid

    @contextmanager
    def get_session(self):
        yield SimpleNamespace(execute=self.execute, rollback=lambda: None)

    def execute(self, stmt, params=None):
        sql = str(stmt)
        params = dict(params or {})
        self.sql.append(sql)
        self.params.append(dict(params))
        if sql.strip().upper().startswith("SET "):
            return _Result([])

        def expand(name):
            names = []
            for i, v in enumerate(list(params.pop(name))):
                params[f"{name}_{i}"] = v
                names.append(f":{name}_{i}")
            return ", ".join(names) or "NULL"

        sql = re.sub(r"=\s*ANY\(\s*:(\w+)\s*\)", lambda m: f"IN ({expand(m.group(1))})", sql)
        sql = re.sub(r"IN\s+\(?__\[POSTCOMPILE_(\w+)\]\)?", lambda m: f"IN ({expand(m.group(1))})", sql)
        sql = re.sub(r"IN\s+:(\w+)", lambda m: f"IN ({expand(m.group(1))})", sql)
        cur = self.db.execute(sql, params)
        row = namedtuple("Row", [d[0] for d in cur.description], rename=True)
        return _Result([row(*[_value(v) for v in r]) for r in cur.fetchall()])


COUNT_OUTLETS = ["INEWS", "OKEZONE", "DETIK", "CNN", "CNBC", "KOMPAS", "KONTAN", "LIPUTAN6", "MERDEKA",
                 "ANTARANEWS", "BISNIS", "KATADATA", "KUMPARAN", "BERITASATU", "ZZNEWS", "QQNEWS"]


def _seed(db):
    for eid in (EV_SIMPLE, EV_COUNTS, EV_UNDATED_SHOWN, EV_LONG, EV_EXACT, EV_SUCCESSOR):
        db.event(eid)
    db.event(EV_RETIRED, "retired", EV_RETIRED_MID)
    db.event(EV_RETIRED_MID, "retired", EV_SUCCESSOR)
    db.event(EV_RETIRED_NOWHERE, "retired", None)

    db.article("KOMPAS", STORED, published=T0, event=EV_SIMPLE)
    db.article("JPNN", STORED_PLAIN, published=T0, event=EV_SIMPLE)
    db.article("KONTAN", STORED_ID, published=T0, event=EV_SIMPLE)
    db.article("DETIK", STORED_RETIRED, published=T0, event=EV_RETIRED)
    db.article("DETIK", STORED_NOWHERE, published=T0, event=EV_RETIRED_NOWHERE)
    db.article("DETIK", STORED_LONE, published=T0)

    # EV_COUNTS: 17 articles, 16 outlets, 11 media groups, 7 canonical texts.
    ids = []
    for i, source in enumerate(COUNT_OUTLETS + ["DETIK"]):
        canonical = ids[i % 7] if i >= 7 else None
        ids.append(db.article(source, published=T0 + timedelta(minutes=i), event=EV_COUNTS, canonical=canonical))

    # EV_UNDATED_SHOWN: 8 undated (inserted first) + 45 dated (latest inserted first) = 53; 5 are cut.
    for i in range(8):
        db.article("ZZLAST" if i == 7 else "DETIK", headline=f"Tanpa Waktu {i:02d}", event=EV_UNDATED_SHOWN)
    for i in reversed(range(45)):
        db.article("KOMPAS" if i % 2 else "CNBC", headline=f"Terbit Ke {i:02d}",
                   published=T0 + timedelta(minutes=i), event=EV_UNDATED_SHOWN)

    # EV_LONG: 60 dated + 2 undated = 62; the only BISNIS article is the latest dated one, so it is cut.
    db.article("DETIK", headline="Panjang Tanpa Waktu A", event=EV_LONG)
    for i in reversed(range(60)):
        db.article("BISNIS" if i == 59 else "KONTAN", headline=f"Panjang Ke {i:02d}",
                   published=datetime(2026, 11, 24, 18, 30) + timedelta(minutes=i), event=EV_LONG)
    db.article("DETIK", headline="Panjang Tanpa Waktu B", event=EV_LONG)

    for i in range(48):
        db.article("KOMPAS", headline=f"Pas {i:02d}", published=T0 + timedelta(minutes=i), event=EV_EXACT)


class _StatsClient:
    @contextmanager
    def get_session(self):
        def execute(stmt, params=None):
            if "GROUP BY s.sources" in str(stmt):
                return _Result([SimpleNamespace(source="KONTAN", n=1000, active=True)])
            return _Result([])

        yield SimpleNamespace(execute=execute)


@pytest.fixture
def world(monkeypatch):
    monkeypatch.delenv("NUSARADAR_PUBLIC_SAFE", raising=False)
    db = _Db()
    _seed(db)
    store = svg_surfaces.SvgSurfaceStore(db, ttl_s=0)
    stats = SiteStatsCache(_StatsClient())
    news = SimpleNamespace(latest_edition_date=lambda: None, latest_edition_summary=lambda: None)
    monkeypatch.setattr(app_mod, "_get_svg_surface_store", lambda: store)
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: stats)
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: news)
    return SimpleNamespace(client=TestClient(app_mod.app), db=db, monkeypatch=monkeypatch)


def _get(world, path, lang="id", hx=False, status=200):
    headers = {"Cookie": f"ns2_lang={lang}"}
    if hx:
        headers["HX-Request"] = "true"
    r = world.client.get(path, headers=headers, follow_redirects=False)
    assert r.status_code == status, (path, lang, hx, r.status_code)
    return r.text


def _lookup(world, value, lang="id"):
    return world.client.get("/sidik?" + urlencode({"url": value}), headers={"Cookie": f"ns2_lang={lang}"},
                            follow_redirects=False)


# ── HTML reading ─────────────────────────────────────────────────────────────

_VOID = {"link", "meta", "br", "img", "input", "path", "circle", "line", "rect", "hr"}


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = {"tag": "root", "attrs": {}, "kids": [], "text": []}
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = {"tag": tag, "attrs": {k: v or "" for k, v in attrs}, "kids": [], "text": []}
        self.stack[-1]["kids"].append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1]["text"].append(data)
        for node in self.stack[:-1]:
            node["text"].append(data)


def _tree(markup):
    t = _Tree()
    t.feed(markup)
    return t.root


def _walk(node):
    for kid in node["kids"]:
        yield kid
        yield from _walk(kid)


def _by_id(markup, ident):
    found = [n for n in _walk(_tree(markup)) if n["attrs"].get("id") == ident]
    assert len(found) == 1, (ident, len(found))
    return found[0]


def _text(node):
    return " ".join(" ".join(node["text"]).split())


def _items(markup):
    return [n for n in _walk(_by_id(markup, "sidik-publications")) if n["tag"] == "li"]


def _hrefs(node):
    return [n["attrs"].get("href") for n in _walk(node) if n["tag"] == "a"]


# ── AC1 ──────────────────────────────────────────────────────────────────────

BASE = "https://www.kompas.test/read/1/judul"

VARIANTS = [
    STORED,
    BASE,
    BASE + "/",
    BASE + "#komentar",
    BASE + "?page=all#komentar",
    BASE + "/?page=all",
    BASE + "?page=all/",
    BASE + "?utm_source=wa",
    BASE + "?page=all&utm_source=wa&utm_medium=share",
    BASE + "?utm_campaign=x&page=all",
    "http://www.kompas.test/read/1/judul",
    "http://www.kompas.test/read/1/judul/?utm_source=wa&page=all#x",
    "  " + BASE + "  ",
]


@pytest.fixture
def no_network(monkeypatch):
    calls = []

    def refuse(*args, **kwargs):
        calls.append(args)
        raise AssertionError("/sidik made an outbound request")

    import urllib.request

    import requests
    monkeypatch.setattr(requests.sessions.Session, "request", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    return calls


@pytest.mark.parametrize("value", VARIANTS)
def test_ac1_every_spelling_of_a_stored_link_redirects_to_its_event(world, no_network, value):
    r = _lookup(world, value)
    assert r.status_code in (302, 303, 307), (value, r.status_code)
    assert r.headers["location"] == f"/peristiwa/{EV_SIMPLE}/spektrum"
    assert no_network == []


@pytest.mark.parametrize("value", [
    STORED_PLAIN,
    STORED_PLAIN + "?page=all",
    STORED_PLAIN + "/",
    STORED_PLAIN.replace("https", "http") + "?utm_source=wa#a",
    "https://www.kontan.test/a.php?id=7",
    "https://www.kontan.test/a.php?id=7&utm_source=wa",
    "http://www.kontan.test/a.php?utm_source=wa&id=7&page=all",
    STORED_ID,
])
def test_ac1_links_stored_without_page_all_or_with_another_query(world, no_network, value):
    r = _lookup(world, value)
    assert r.status_code in (302, 303, 307), (value, r.status_code)
    assert r.headers["location"] == f"/peristiwa/{EV_SIMPLE}/spektrum"


@pytest.mark.parametrize("value", [
    "https://www.kontan.test/a.php?id=8",            # another article
    "https://www.kompas.test/read/1",                # a prefix of a stored link
    "https://www.kompas.test/read/1/judul-lain",
])
def test_ac1_matching_is_exact_and_never_like(world, value):
    assert _lookup(world, value).status_code == 404
    used = [s for s in world.db.sql if "sitemaps" in s.lower()]
    assert used, "the lookup reads sitemaps"
    assert not [s for s in world.db.sql if re.search(r"\bI?LIKE\b|~|position\s*\(|strpos", s, re.I)]
    assert all(re.search(r"\blink\b\s*(=|IN)", s, re.I) for s in used), used


def test_ac1_a_retired_event_is_followed_to_its_successor(world):
    r = _lookup(world, STORED_RETIRED)
    assert r.status_code in (302, 303, 307)
    assert r.headers["location"] == f"/peristiwa/{EV_SUCCESSOR}/spektrum"


def test_ac1_a_successor_cycle_does_not_hang(world):
    world.db.db.execute("UPDATE events SET successor_id = ? WHERE event_id = ?", (EV_RETIRED, EV_RETIRED_MID))
    assert _lookup(world, STORED_RETIRED).status_code == 200


# ── AC2 ──────────────────────────────────────────────────────────────────────

PHRASES = {
    "en": ("not in our archive", "not grouped", "not a valid link"),
    "id": ("tidak ada di arsip", "belum dikelompokkan", "bukan tautan yang valid"),
}
INVALID = ["", "   ", "ftp://example.test/a", "javascript:alert(1)", "www.kompas.test/read/1", "kabar hari ini",
           "http://", "http://[rusak", "https://example.test/a\x00b", "https://example.test/" + "a" * 2028]


def _message(response):
    return _text(_by_id(response.text, "sidik-message")).lower()


@pytest.mark.parametrize("lang", LANGS)
def test_ac2_three_outcomes_three_messages(world, lang):
    unknown = _lookup(world, "https://example.test/tidak-ada", lang)
    lone = _lookup(world, STORED_LONE, lang)
    invalid = _lookup(world, "ftp://example.test/a", lang)
    assert [unknown.status_code, lone.status_code, invalid.status_code] == [404, 200, 400]
    messages = [_message(unknown), _message(lone), _message(invalid)]
    for phrase, message in zip(PHRASES[lang], messages):
        assert phrase in message, (phrase, message)
    assert len(set(messages)) == 3


def test_ac2_a_retired_event_without_successor_is_not_grouped(world):
    r = _lookup(world, STORED_NOWHERE)
    assert r.status_code == 200 and PHRASES["id"][1] in _message(r)


@pytest.mark.parametrize("value", INVALID, ids=range(len(INVALID)))
def test_ac2_invalid_values_are_400(world, value):
    r = _lookup(world, value)
    assert r.status_code == 400, (value[:40], r.status_code)
    assert PHRASES["id"][2] in _message(r)


def test_ac2_a_missing_parameter_is_400(world):
    _get(world, "/sidik", status=400)


def test_ac2_2048_characters_is_still_a_link(world):
    value = "https://example.test/" + "a" * (2048 - len("https://example.test/"))
    assert len(value) == 2048
    assert _lookup(world, value).status_code == 404
    assert _lookup(world, value + "a").status_code == 400


@pytest.mark.parametrize("value,status", [
    ('https://example.test/"><script>alert(1)</script>', 404),
    (STORED_LONE + '&utm_x="><script>alert(1)</script>', 200),
    ('"><script>alert(1)</script>', 400),
])
def test_ac2_the_pasted_value_is_escaped(world, value, status):
    r = _lookup(world, value)
    assert r.status_code == status
    assert "<script>alert(1)" not in r.text and '"><script' not in r.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in r.text
    assert value in html_mod.unescape(r.text)


# ── AC3 ──────────────────────────────────────────────────────────────────────

COUNTS = {
    "en": ("16 outlets", "11 independent media groups", "7 distinct texts"),
    "id": ("16 portal", "11 grup media independen", "7 teks berbeda"),
}


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("hx", [False, True])
def test_ac3_counts_cover_every_member(world, lang, hx):
    def forbidden(*args, **kwargs):
        raise AssertionError("compute_story_reach collapses texts before counting")

    world.monkeypatch.setattr(media_reach, "compute_story_reach", forbidden)
    html = _get(world, f"/peristiwa/{EV_COUNTS}/spektrum", lang, hx=hx)
    got = tuple(_text(_by_id(html, i)) for i in ("sidik-outlets", "sidik-groups", "sidik-texts"))
    assert got == COUNTS[lang]
    assert not re.search(r"\b3 (outlets|portal)\b", html), "a stale stored count is printed beside the real one"
    assert len(_items(html)) == 17


# ── AC4 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("lang", LANGS)
def test_ac4_earliest_first_undated_last_and_overflow(world, lang):
    html = _get(world, f"/peristiwa/{EV_UNDATED_SHOWN}/spektrum", lang)
    items = _items(html)
    assert len(items) == 48
    texts = [_text(i) for i in items]
    for n in range(45):
        assert f"Terbit Ke {n:02d}" in texts[n], (n, texts[n])
        minute = f"08{'.' if lang == 'id' else ':'}{n:02d} WIB"
        assert minute in texts[n], (minute, texts[n])
        assert nc.outlet("KOMPAS" if n % 2 else "CNBC") in texts[n]
    for text in texts[45:]:
        assert "Tanpa Waktu" in text
        assert "WIB" not in text and not re.search(r"\d\d[.:]\d\d|1970|20\d\d", text), text
    links = [_hrefs(i) for i in items]
    assert all(len(h) == 1 and h[0].startswith("https://example.test/") for h in links), links
    assert "+5" in _text(_by_id(html, "sidik-more"))
    # ZZLAST is only in the cut part: it is still counted
    assert _text(_by_id(html, "sidik-outlets")).startswith("4 ")
    assert _text(_by_id(html, "sidik-texts")).startswith("53 ")


def test_ac4_the_limit_applies_to_dated_members_and_time_is_wib(world):
    html = _get(world, f"/peristiwa/{EV_LONG}/spektrum")
    texts = [_text(i) for i in _items(html)]
    assert len(texts) == 48
    assert [re.search(r"Panjang Ke (\d\d)", t).group(1) for t in texts] == [f"{n:02d}" for n in range(48)]
    assert "25 Nov 2026" in texts[0] and "01.30 WIB" in texts[0], texts[0]     # 24 Nov 18:30 UTC
    assert "+14" in _text(_by_id(html, "sidik-more"))
    assert _text(_by_id(html, "sidik-outlets")).startswith("3 ")               # KONTAN, BISNIS, DETIK
    assert _text(_by_id(html, "sidik-texts")).startswith("62 ")


def test_ac4_exactly_48_members_have_no_overflow(world):
    html = _get(world, f"/peristiwa/{EV_EXACT}/spektrum")
    assert len(_items(html)) == 48
    assert 'id="sidik-more"' not in html


def test_ac4_headline_and_link_of_each_publication(world):
    html = _get(world, f"/peristiwa/{EV_SIMPLE}/spektrum")
    by_link = {_hrefs(i)[0]: _text(i) for i in _items(html)}
    assert set(by_link) == {STORED, STORED_PLAIN, STORED_ID}
    assert "Judul Nomor 1" in by_link[STORED] and nc.outlet("KOMPAS") in by_link[STORED]


# ── AC5 ──────────────────────────────────────────────────────────────────────

BANNED = ["press release", "siaran pers", "paid", "berbayar", "copied", "plagiar", "truth score"]
OTHER_NAMES = ["syndicat", "sindikasi", "duplicate", "duplikat", "salinan", "canonical", "kanonik", "identical article"]
PHRASE = {"id": "teks yang hampir sama", "en": "nearly identical text"}


def _pages(world, lang):
    pages = {f"event {e}": _get(world, f"/peristiwa/{e}/spektrum", lang)
             for e in (EV_COUNTS, EV_UNDATED_SHOWN)}
    pages["fragment"] = _get(world, f"/peristiwa/{EV_COUNTS}/spektrum", lang, hx=True)
    for name, value in (("empty", ""), ("unknown", "https://example.test/x"), ("lone", STORED_LONE),
                        ("invalid", "bukan")):
        pages[name] = _lookup(world, value, lang).text
    return pages


@pytest.mark.parametrize("lang", LANGS)
def test_ac5_repeated_text_has_one_name_and_no_accusation(world, lang):
    pages = _pages(world, lang)
    for name, html in pages.items():
        low = html.lower()
        assert not [w for w in BANNED + OTHER_NAMES if w in low], name
        assert SECRET_BODY not in html, name
    for name in (f"event {EV_COUNTS}", "fragment"):
        assert PHRASE[lang] in pages[name].lower(), name
    assert not [s for s in world.db.sql if re.search(r"extracted_text|\barticles\b", s, re.I)]


@pytest.mark.parametrize("lang", LANGS)
def test_ac5_home_has_a_lookup_form_that_needs_no_javascript(world, lang):
    html = _get(world, "/", lang)
    forms = [n for n in _walk(_tree(html)) if n["tag"] == "form" and n["attrs"].get("action") == "/sidik"]
    assert len(forms) == 1
    form = forms[0]
    assert form["attrs"].get("method", "get").lower() == "get"
    assert not [k for n in [form, *_walk(form)] for k in n["attrs"] if k.startswith("hx-")]
    inputs = [n for n in _walk(form) if n["tag"] == "input" and n["attrs"].get("name") == "url"]
    assert len(inputs) == 1
    assert [n for n in _walk(form) if n["tag"] == "button" and n["attrs"].get("type", "submit") == "submit"]
    labels = [n for n in _walk(form) if n["tag"] == "label" and n["attrs"].get("for") == inputs[0]["attrs"].get("id")]
    assert labels, "the field has a label"
