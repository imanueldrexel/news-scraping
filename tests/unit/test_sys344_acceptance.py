"""SYS-344 (#717): the zero-build ID | EN UI-chrome language toggle, English by default.

AC1  the two copy tables have the same names, nested keys, placeholders and formatters; the SVG,
     group-radar and entity builders hold no hardcoded reader label.
AC2  every HTML route and htmx fragment renders the same links and news in id and en, with no
     Indonesian chrome left in en, no cross-language SVG cache entry, and one LLM prompt.
AC3  cookie / ?lang= precedence, Set-Cookie, <html lang>, lang="id" on news containers, the toggle href.
AC4/AC5 are live runs (verify_web.py / check_svg_surfaces_p95.py --lang both); here only their
     `--lang` option is checked.
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import ast
import html as htmllib
import inspect
import re
import types
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import web_copy as copy_id
from newscrawler.core import web_copy_en as copy_en
from newscrawler.web import answer, i18n, svg_surfaces
from tests.unit import test_rag_contrast as contrast_mod
from tests.unit.test_sys316_acceptance import phase3_env  # noqa: F401  (fixture: entities, editions)
from tests.unit.test_sys326_acceptance import _FakeEntityStore, _FakeGroupRadarStore, _wire_app
from tests.unit.test_sys341_acceptance import _FakeDbClient, _fixture_router

REPO = Path(__file__).resolve().parents[2]
WEB = REPO / "newscrawler" / "web"
TEMPLATES = WEB / "templates"

# Identical on purpose (a brand, a shortcut, text the LLM writes verbatim, sample questions, the
# toggle's own codes and endonyms).
ALLOWED_IDENTICAL = {
    "BRAND", "OMNI_SHORTCUT", "NOT_ENOUGH", "EXAMPLES", "ENTITY_ASK_QUESTION", "EDISI_ASK_QUESTION",
    "LANG_CODE_ID", "LANG_CODE_EN", "LANG_NAME_ID", "LANG_NAME_EN",
}
NOT_TABLE = {"IDENTICAL_BY_DESIGN"}


def _public(mod):
    return {n: getattr(mod, n) for n in dir(mod)
            if not n.startswith("_") and n not in NOT_TABLE
            and not isinstance(getattr(mod, n), types.ModuleType) and n not in {"date", "datetime", "Optional"}}


def _placeholders(value):
    return sorted(re.findall(r"\{[^{}]*\}", value))


def _strings(value, path=""):
    """(path, str) for a str, every item of a tuple and every value of a dict."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(v, f"{path}.{k}")
    elif isinstance(value, (tuple, list)):
        for i, v in enumerate(value):
            yield from _strings(v, f"{path}[{i}]")


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_tables_have_the_same_public_names_and_nested_keys():
    a, b = _public(copy_id), _public(copy_en)
    assert set(a) == set(b), (sorted(set(a) - set(b)), sorted(set(b) - set(a)))
    assert len(a) >= 271 + 14
    for name in a:
        va, vb = a[name], b[name]
        assert callable(va) == callable(vb), name
        if isinstance(va, dict):
            assert isinstance(vb, dict) and set(va) == set(vb), name
        elif isinstance(va, tuple):
            assert isinstance(vb, tuple) and len(va) == len(vb), name


def test_ac1_placeholders_match_and_no_value_is_empty():
    for name, va in _public(copy_id).items():
        if callable(va):
            continue
        vb = getattr(copy_en, name)
        sa, sb = dict(_strings(va)), dict(_strings(vb))
        assert set(sa) == set(sb), name
        for path in sa:
            assert sb[path].strip(), f"{name}{path} is empty in en"
            assert _placeholders(sa[path]) == _placeholders(sb[path]), (name, path, sa[path], sb[path])


def test_ac1_only_the_named_allowlist_is_identical_across_languages():
    identical = []
    for name, va in _public(copy_id).items():
        if callable(va):
            continue
        vb = getattr(copy_en, name)
        if isinstance(va, tuple):             # a whole table (months, examples) is compared, not each item
            if va == vb:
                identical.append(name)
            continue
        sa, sb = dict(_strings(va)), dict(_strings(vb))
        for path, text in sa.items():
            wordless = not re.sub(r"\{[^{}]*\}|NewsAggregator", "", text).replace("·", "").strip(" -—|")
            if text == sb[path] and not wordless:
                identical.append(name)
    assert set(identical) <= ALLOWED_IDENTICAL, sorted(set(identical) - ALLOWED_IDENTICAL)
    for pinned in ("BRAND", "NOT_ENOUGH", "EXAMPLES", "ENTITY_ASK_QUESTION", "EDISI_ASK_QUESTION", "OMNI_SHORTCUT"):
        assert getattr(copy_en, pinned) == getattr(copy_id, pinned)


def test_ac1_the_fourteen_public_formatters_match_by_signature_and_en_notation():
    funcs = sorted(n for n, v in _public(copy_id).items() if callable(v))
    assert len(funcs) >= 14
    for name in funcs:
        assert inspect.signature(getattr(copy_id, name)) == inspect.signature(getattr(copy_en, name)), name
    assert inspect.signature(copy_id._range_phrase) == inspect.signature(copy_en._range_phrase)   # the 15th
    d = date(2026, 10, 5)
    assert copy_en.angka(1798) == "1,798" and copy_id.angka(1798) == "1.798"
    assert copy_en.persen(55.25) == "55.25%" and copy_id.persen(55.25) == "55,25%"
    assert copy_en.tanggal_singkat(d) == "5 Oct 2026" and copy_id.tanggal_singkat(d) == "5 Okt 2026"
    assert copy_en.bulan_tahun(date(2026, 12, 1)) == "December 2026"
    assert copy_en.tanggal_kartu(d) == "Mon, 5 Oct 2026" and copy_en.tanggal_kartu(None) == ""
    assert copy_en.rentang_tanggal(date(2026, 12, 1), date(2026, 12, 3)) == "1–3 Dec 2026"
    assert copy_en.topic_name("markets") == "Markets" and copy_en.topic_name("nope") == ""
    assert copy_en.narrow("markets", "KONTAN", 7, None, None) == "No Markets articles from Kontan in the last 7 days."
    assert copy_en.sector_name("G") == "Financials" and copy_en.sector_name(None) == copy_en.ENTITY_SECTOR_NONE
    assert copy_en.kapan(datetime(2026, 10, 7, 20, 16), date(2026, 10, 7)) == "at 20:16 WIB"
    assert copy_en.hero_line(1798, 29, None, d) == copy_en.HERO_LINE_NO_STATS


def test_ac1_the_55_shared_newsletter_labels_exist_in_both_tables():
    for table in (copy_id, copy_en):
        assert (len(table.DAYS) + len(table.MONTHS) + len(table.MONTHS_SHORT)
                + len(table.SECTION_NAMES) + len(table.SECTION_SHORT)) == 55
    assert set(copy_en.SECTION_NAMES) == set(copy_id.SECTION_NAMES) == set(copy_en.SECTION_SHORT)


def test_ac1_en_disclosure_says_answers_are_in_indonesian():
    assert "Answers are in Indonesian." in copy_en.DISCLOSURE
    assert "Answers are in Indonesian." not in copy_id.DISCLOSURE


# Words a reader sees in the Indonesian chrome; none may sit in a string literal of these builders.
_ID_CHROME_WORDS = re.compile(
    r"\b(peristiwa|portal|artikel|kanonik|mnt|pelopor|institusional|risiko|analitis|skor|kanal|kode|"
    r"eksklusivitas|otoritas|entitas|independen|tokoh|lembaga|grup|hari|pekan|belum|tidak)\b", re.I)
_SQL = re.compile(r"\b(SELECT|FROM|WHERE|INSERT|UPDATE|SET LOCAL|JOIN|WITH)\b")


def _string_literals(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
                docstrings.add(id(body[0].value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            yield node.lineno, node.value


@pytest.mark.parametrize("module", ["svg_surfaces.py", "group_radar.py", "entity_pages.py"])
def test_ac1_no_hardcoded_reader_label_in_the_builders(module):
    bad = []
    for lineno, text in _string_literals(WEB / module):
        if _SQL.search(text):
            continue
        if text == "Independen" or text.startswith("/"):   # the internal group key; URL paths stay Indonesian
            continue
        if _ID_CHROME_WORDS.search(text):
            bad.append((lineno, text))
    assert bad == [], bad


def test_ac1_independen_stays_the_internal_key_and_is_translated_on_display_only():
    src = (WEB / "svg_surfaces.py").read_text(encoding="utf-8")
    assert src.count('"Independen"') == 1, "one internal constant; every other use goes through it"
    token = i18n.set_lang("en")
    try:
        assert svg_surfaces._group_display("Independen") == copy_en.SVG_GROUP_INDEPENDENT
        assert svg_surfaces._group_display("Kompas Gramedia") == "Kompas Gramedia"
    finally:
        i18n.reset_lang(token)


# ── Fixtures: every route, in both languages ─────────────────────────────────

def _get(client, path, lang, headers=None):
    sep = "&" if "?" in path else "?"
    return client.get(f"{path}{sep}lang={lang}", headers=headers or {})


def _hrefs(text):
    """Every link path, minus the toggle itself and the `lang` parameter."""
    text = re.sub(r"<a[^>]*data-lang-toggle[^>]*>", "", text)
    out = set()
    for h in re.findall(r'href="([^"]+)"', text):
        h = htmllib.unescape(h)
        out.add(re.sub(r"[?&]lang=(en|id)", "", h))
    return out


def _assert_same_shape(r_id, r_en, news):
    assert r_id.status_code == r_en.status_code == 200, (r_id.status_code, r_en.status_code)
    assert _hrefs(r_id.text) == _hrefs(r_en.text)
    for needle in news:
        assert needle in r_id.text and needle in r_en.text, needle


class _Nodes(HTMLParser):
    """Every text node and every label-like attribute outside a lang="id" (news) subtree."""
    VOID = {"br", "img", "input", "meta", "link", "hr", "path", "circle", "line", "rect"}
    ATTRS = ("aria-label", "placeholder", "title", "alt", "data-label-light", "data-label-dark",
             "data-empty-label", "data-unpin-label", "data-copy-label", "data-copied-label")

    def __init__(self):
        super().__init__()
        self.stack, self.found, self.skip = [], [], 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        news = a.get("lang") == "id"
        if tag in ("script", "style"):
            self.skip += 1
        if not (news or any(n for _, n in self.stack)):
            for k in self.ATTRS:
                if a.get(k):
                    self.found.append(a[k].strip())
        if tag not in self.VOID:
            self.stack.append((tag, news))

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if not self.skip and data.strip() and not any(n for _, n in self.stack):
            self.found.append(" ".join(data.split()))


def _id_chrome_leaks(text):
    """Indonesian chrome strings (id table values that differ from en) still shown, whole, in an en page.
    News content (lang="id" containers) is exempt; so is SECTOR_NAMES, whose fixtures store the name."""
    parser = _Nodes()
    parser.feed(text)
    shown = set(parser.found)
    leaks = []
    for name, va in _public(copy_id).items():
        if callable(va) or name in ALLOWED_IDENTICAL or name == "SECTOR_NAMES":
            continue
        for path, value in _strings(va):
            if len(value) < 4 or "{" in value or value in copy_id.SECTOR_NAMES.values():
                continue
            if value in shown:
                leaks.append((name, value))
    return leaks


PHASE3_ROUTES = [
    ("/", {}, ["Perry Warjiyo"]),
    ("/entitas", {}, ["Bank Central Asia"]),
    ("/entitas?q=bank", {}, ["Bank Central Asia"]),
    ("/entitas?jenis=PERSON", {"HX-Request": "true"}, ["Perry Warjiyo"]),
    ("/entitas?tab=emiten", {"HX-Request": "true"}, ["Bank Central Asia"]),
    ("/entitas/10", {}, ["Bank Central Asia", "Bank Indonesia"]),
    ("/entitas/10/inspector", {"HX-Request": "true"}, ["Bank Central Asia"]),
    ("/entitas/10/linimasa", {"HX-Request": "true"}, []),
    ("/api/omni?q=bank", {"HX-Request": "true"}, ["Bank Central Asia"]),
    ("/edisi", {}, []),
    ("/edisi/2026-12-17", {}, []),
    ("/edisi/2026-12-16", {}, []),
]


@pytest.mark.parametrize("path,headers,news", PHASE3_ROUTES)
def test_ac2_phase3_routes_render_alike_in_id_then_en(phase3_env, path, headers, news):
    r_id = _get(phase3_env, path, "id", headers)
    r_en = _get(phase3_env, path, "en", headers)
    _assert_same_shape(r_id, r_en, news)
    assert _id_chrome_leaks(r_en.text) == []
    assert r_id.text != r_en.text or path.startswith("/entitas/10/linimasa")


def test_ac2_edition_news_prose_is_never_translated_and_chrome_derives_from_topic_and_date(phase3_env):
    r_id = _get(phase3_env, "/edisi/2026-12-17", "id")
    r_en = _get(phase3_env, "/edisi/2026-12-17", "en")
    prose_id = re.findall(r'class="edisi-story-(?:title|inti|prose)"[^>]*>([^<]+)<', r_id.text)
    prose_en = re.findall(r'class="edisi-story-(?:title|inti|prose)"[^>]*>([^<]+)<', r_en.text)
    assert prose_id and prose_id == prose_en
    assert "Rangkuman Berita" in r_id.text and "Rangkuman Berita" in r_en.text   # title untouched
    kick_id = re.findall(r'class="edisi-story-kicker"[^>]*>([^<]+)<', r_id.text)
    kick_en = re.findall(r'class="edisi-story-kicker"[^>]*>([^<]+)<', r_en.text)
    assert kick_id and len(kick_id) == len(kick_en)
    assert all(htmllib.unescape(k) in copy_en.SECTION_NAMES.values() for k in kick_en), kick_en
    assert "Kamis, 17 Desember 2026" in r_id.text
    assert "Thursday, 17 December 2026" in r_en.text and "Kamis, 17 Desember 2026" not in r_en.text


def _group_client(monkeypatch):
    bris = app_mod.entity_pages.EntityRow(103, "Bank Syariah Indonesia", "ORGANIZATION", 250, "BRIS")
    return _wire_app(monkeypatch, _FakeGroupRadarStore(), _FakeEntityStore([bris]))


@pytest.mark.parametrize("path", ["/grup", "/entitas/103"])
def test_ac2_group_radar_renders_alike_in_id_then_en(monkeypatch, path):
    client = _group_client(monkeypatch)
    r_id, r_en = _get(client, path, "id"), _get(client, path, "en")
    _assert_same_shape(r_id, r_en, [])
    assert _id_chrome_leaks(r_en.text) == []


def test_ac2_group_detail_renders_alike(monkeypatch):
    client = _group_client(monkeypatch)
    idx = _get(client, "/grup", "id").text
    keys = re.findall(r'href="(/grup/[^"?]+)', idx)
    assert keys, "the fake radar lists at least one group"
    r_id, r_en = _get(client, keys[0], "id"), _get(client, keys[0], "en")
    _assert_same_shape(r_id, r_en, [])
    assert _id_chrome_leaks(r_en.text) == []


def _svg_client(monkeypatch, ttl_s):
    fake = _FakeDbClient(_fixture_router(include_optional_tables=True))
    store = svg_surfaces.SvgSurfaceStore(fake, ttl_s=ttl_s)
    monkeypatch.setattr(app_mod, "_get_svg_surface_store", lambda: store)
    monkeypatch.setattr(app_mod, "_shell_context", lambda stats=None: {
        "latest_edition_date": "2026-12-20", "active_portals": 36, "total_portals": 38})
    return TestClient(app_mod.app)


SVG_PATHS = ["/entitas/101/peta-grup", "/entitas/101/alur", "/peristiwa/502/spektrum", "/media/peta",
             "/peristiwa/502/inspector", "/media/KOMPAS/inspector"]


@pytest.mark.parametrize("path", SVG_PATHS)
def test_ac2_svg_pages_render_alike_in_id_then_en(monkeypatch, path):
    client = _svg_client(monkeypatch, ttl_s=0)
    h = {"HX-Request": "true"} if path.endswith("inspector") else {}
    r_id, r_en = _get(client, path, "id", h), _get(client, path, "en", h)
    if r_id.status_code == 404:           # the fake db has no such inspector row
        assert r_en.status_code == 404
        return
    _assert_same_shape(r_id, r_en, [])
    assert _id_chrome_leaks(r_en.text) == []


def test_ac2_svg_cache_never_leaks_one_language_into_the_other(monkeypatch):
    client = _svg_client(monkeypatch, ttl_s=300)      # the production 300 s cache is on
    path = "/peristiwa/502/spektrum"
    en1 = _get(client, path, "en").text
    id1 = _get(client, path, "id").text
    en2 = _get(client, path, "en").text
    id2 = _get(client, path, "id").text
    assert copy_id.SVG_DELTA_PIONEER in id1 and copy_id.SVG_DELTA_PIONEER not in en1
    assert copy_en.SVG_DELTA_PIONEER in en1 and copy_en.SVG_DELTA_PIONEER not in id1
    assert en1 == en2 and id1 == id2
    media = [_get(client, "/media/peta", lang).text for lang in ("en", "id", "en", "id")]
    assert media[0] == media[2] and media[1] == media[3] and media[0] != media[1]
    assert copy_en.SVG_MEDIA_PETA_HEADING in media[0] and copy_id.SVG_MEDIA_PETA_HEADING in media[1]


def test_ac2_svg_cache_key_carries_the_language():
    store = svg_surfaces.SvgSurfaceStore(SimpleNamespace(), ttl_s=300)
    calls = []
    for lang in ("en", "id", "en"):
        token = i18n.set_lang(lang)
        try:
            store._cached(("k", 1), lambda lang=lang: calls.append(lang) or lang)
        finally:
            i18n.reset_lang(token)
    assert calls == ["en", "id"], "a second en read is a hit; the id read is a miss"
    assert all(k[0] in ("en", "id") for k in store._cache)


def test_ac2_search_page_and_answer_fragment_render_alike(monkeypatch):
    from tests.unit import test_rag_page as rp
    fake = rp.FakeProcessor()
    monkeypatch.setattr(app_mod, "_get_processor", lambda: fake)
    stats = rp.SiteStats(95736, 29, datetime(2026, 10, 7, 20, 16), (("KONTAN", "Kontan"),))
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: SimpleNamespace(get=lambda: stats))
    monkeypatch.setattr(app_mod, "_turns", rp.TurnStore())
    monkeypatch.setattr(app_mod, "_sessions", rp.SessionManager())
    client = TestClient(app_mod.app)
    pages = {}
    for lang in ("id", "en"):
        form = client.post(f"/api/query/form?lang={lang}", data={"query": "Kenapa rupiah melemah?"},
                           headers={"HX-Request": "true"})
        tid = rp._turn_id(form.text)
        ans = client.post(f"/api/answer/{tid}?lang={lang}", headers={"HX-Request": "true"})
        pages[lang] = (form, ans)
    for i in (0, 1):
        assert pages["id"][i].status_code == pages["en"][i].status_code == 200
    assert "Kenapa rupiah melemah?" in pages["en"][0].text and "Rupiah Melemah ke Rp16.420" in pages["en"][0].text
    assert "Jawaban" in pages["en"][1].text                      # the model's answer is news content
    assert copy_en.DISCLOSURE in htmllib.unescape(pages["en"][1].text)
    assert copy_id.DISCLOSURE in htmllib.unescape(pages["id"][1].text)
    assert _id_chrome_leaks(pages["en"][0].text + pages["en"][1].text) == []
    assert "Mon, 5 Oct 2026" in pages["en"][0].text and "Senin, 5 Okt 2026" in pages["id"][0].text


def test_ac2_build_prompt_is_byte_identical_whatever_the_ui_language():
    hits = [{"n": 1, "source": "KONTAN", "posted_date": date(2026, 10, 5), "title": "Rupiah Melemah",
             "text_content": "Rupiah ditutup melemah ke Rp16.420 per dolar AS."}]
    outs = []
    for lang in ("id", "en"):
        token = i18n.set_lang(lang)
        try:
            outs.append(answer.build_prompt("Kenapa rupiah melemah?", hits, [], date(2026, 10, 7)))
        finally:
            i18n.reset_lang(token)
    assert outs[0] == outs[1]
    assert copy_id.NOT_ENOUGH in outs[1] and "Mon, 5 Oct" not in outs[1] and "Senin, 5 Okt 2026" in outs[1]
    src = (WEB / "answer.py").read_text(encoding="utf-8")
    assert "from newscrawler.core import web_copy as copy" in src and "i18n" not in src


# ── AC3 ──────────────────────────────────────────────────────────────────────

class _Lang(HTMLParser):
    """html lang, and for each class the lang in force (its own or the nearest ancestor's)."""
    VOID = {"br", "img", "input", "meta", "link", "hr", "path", "circle", "line", "rect"}

    def __init__(self):
        super().__init__()
        self.stack, self.html_lang, self.seen = [], None, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.html_lang = a.get("lang")
        lang = a.get("lang") or (self.stack[-1][1] if self.stack else None)
        for c in (a.get("class") or "").split():
            self.seen.append((c, lang))
        if tag not in self.VOID:
            self.stack.append((tag, lang))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break


def _langs(text):
    p = _Lang()
    p.feed(text)
    return p


def test_ac3_default_is_en_and_cookie_selects_the_language(phase3_env):
    client = TestClient(app_mod.app)
    assert _langs(client.get("/entitas").text).html_lang == "en"
    assert _langs(client.get("/entitas", cookies={"ns2_lang": "id"}).text).html_lang == "id"
    assert _langs(client.get("/entitas", cookies={"ns2_lang": "en"}).text).html_lang == "en"
    assert _langs(client.get("/entitas", cookies={"ns2_lang": "xx"}).text).html_lang == "en"
    assert copy_en.ENTITY_SEARCH_TITLE in client.get("/entitas").text
    assert copy_id.ENTITY_SEARCH_TITLE in client.get("/entitas", cookies={"ns2_lang": "id"}).text


@pytest.mark.parametrize("asked,expected", [("id", "id"), ("en", "en")])
def test_ac3_query_parameter_wins_over_the_cookie_and_sets_it(phase3_env, asked, expected):
    client = TestClient(app_mod.app)
    other = "en" if asked == "id" else "id"
    r = client.get(f"/entitas?lang={asked}", cookies={"ns2_lang": other})
    assert _langs(r.text).html_lang == expected
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"ns2_lang={expected};")
    for attr in ("Max-Age=31536000", "Path=/", "SameSite=Lax"):
        assert attr in cookie
    assert "Secure" not in cookie
    assert "cookie" in r.headers["vary"].lower()


def test_ac3_invalid_lang_falls_back_to_en_and_sets_no_cookie(phase3_env):
    client = TestClient(app_mod.app)
    r = client.get("/entitas?lang=fr", cookies={"ns2_lang": "id"})
    assert _langs(r.text).html_lang == "en"
    assert "set-cookie" not in r.headers
    assert "set-cookie" not in client.get("/entitas").headers
    assert "cookie" in client.get("/entitas").headers["vary"].lower()


NEWS_CLASSES = ["edisi-story-title", "edisi-story-inti", "edisi-story-prose", "edisi-quick-text", "edisi-hook"]


def test_ac3_news_containers_carry_lang_id_in_en_and_the_page_is_id_in_id(phase3_env):
    client = TestClient(app_mod.app)
    en = _langs(client.get("/edisi/2026-12-17?lang=en").text)
    found = {c for c, _ in en.seen}
    for cls in NEWS_CLASSES:
        if cls in found:
            assert all(lang == "id" for c, lang in en.seen if c == cls), cls
    assert any(c in found for c in NEWS_CLASSES)
    ent = _langs(client.get("/entitas/10?lang=en").text)
    assert ent.html_lang == "en"
    id_page = _langs(client.get("/edisi/2026-12-17?lang=id").text)
    assert id_page.html_lang == "id"
    assert not re.search(r'class="edisi-[a-z-]+"[^>]*lang="id"', client.get("/edisi/2026-12-17?lang=id").text)


def test_ac3_toggle_href_keeps_path_and_query_and_flips_the_language(phase3_env):
    client = TestClient(app_mod.app)
    en = client.get("/entitas?q=bank&jenis=ORGANIZATION").text
    href = re.search(r'<a class="lang-toggle"[^>]*href="([^"]+)"', en).group(1)
    assert htmllib.unescape(href) == "/entitas?q=bank&jenis=ORGANIZATION&lang=id"
    already = client.get("/entitas?q=bank&lang=en").text
    assert htmllib.unescape(re.search(r'<a class="lang-toggle"[^>]*href="([^"]+)"', already).group(1)) == "/entitas?q=bank&lang=id"
    idp = client.get("/entitas/10?lang=id").text
    assert htmllib.unescape(re.search(r'<a class="lang-toggle"[^>]*href="([^"]+)"', idp).group(1)) == "/entitas/10?lang=en"
    assert idp.count("data-lang-toggle") == 1 and en.count("data-lang-toggle") == 1


def test_ac3_htmx_fragments_follow_the_cookie(phase3_env):
    client = TestClient(app_mod.app)
    h = {"HX-Request": "true"}
    en = client.get("/entitas?jenis=PERSON", headers=h, cookies={"ns2_lang": "en"}).text
    idp = client.get("/entitas?jenis=PERSON", headers=h, cookies={"ns2_lang": "id"}).text
    assert copy_en.ENTITY_FILTER_ALL in en and copy_id.ENTITY_FILTER_ALL in idp
    assert "<html" not in en and "<html" not in idp


def test_ac3_page_js_toggle_rebuilds_from_location_and_clears_htmx_history_without_prose():
    js = (WEB / "static" / "page.js").read_text(encoding="utf-8")
    assert "data-lang-toggle" in js and "window.location" in js and 'searchParams.set("lang"' in js
    assert 'localStorage.removeItem("htmx-history-cache")' in js
    assert js.index('removeItem("htmx-history-cache")') < js.index("location.assign")
    for prose in ("Indonesia", "English", "Bahasa", "Switch", "Ganti"):
        assert prose not in js.split("// Language toggle (SYS-344)", 1)[1].split("// Omni modal", 1)[0]


def test_ac3_header_has_one_pill_left_of_the_theme_toggle_and_the_layout_rules():
    header = (TEMPLATES / "_header.html").read_text(encoding="utf-8")
    assert header.count("data-lang-toggle") == 1
    assert header.index("data-lang-toggle") < header.index("data-theme-toggle")
    css = (WEB / "static" / "style.css").read_text(encoding="utf-8")
    mobile = css.split("@media (max-width: 640px) {\n  .lang-toggle", 1)[1].split("}", 1)[0]
    assert "min-width: 44px" in mobile and "min-height: 44px" in mobile
    mid = css.split("@media (min-width: 641px) and (max-width: 1023px)", 1)[1].split("\n}", 1)[0]
    assert ".omni-kbd" in mid and "display: none" in mid
    assert ".lang-code.is-active { color: var(--ink); font-weight: 700; }" in css


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("fg", ["ink", "ink-2"])
def test_ac3_toggle_text_is_aa_on_the_surface(theme, fg):
    block = contrast_mod.LIGHT if theme == "light" else contrast_mod.DARK
    assert contrast_mod.contrast(block[fg], block["surface"]) >= 4.5


@pytest.mark.parametrize("script", ["scripts/check_svg_surfaces_p95.py",
                                    ".claude/skills/verify-web/scripts/verify_web.py"])
def test_ac4_ac5_live_scripts_accept_lang_both(script):
    src = (REPO / script).read_text(encoding="utf-8")
    assert '"--lang"' in src and '"both"' in src
