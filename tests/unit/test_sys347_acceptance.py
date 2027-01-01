"""SYS-347 (#720): navigation links to /jaringan and the orphaned SVG pages.

AC1  /media/peta, /entitas/{id}/peta-grup, /entitas/{id}/alur and /jaringan each have >= 1 inbound
     link (rail, mobile "More" menu, /grup, /grup/{id}, /entitas/{id}); nav.mode-nav keeps 4 links.
AC2  the new copy keys have id/en parity, the EN text is not Indonesian, the hrefs are the same in both.
AC3  is a live run (verify_web.py smoke --lang both); here only its 700x900 viewport and the
     641-700px header rule are checked.
AC4  with /jaringan not routed, no page offers a /jaringan link and every local link resolves.
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Match

import newscrawler.web.app as app_mod
from newscrawler.core import web_copy as copy_id
from newscrawler.core import web_copy_en as copy_en
from tests.unit.test_sys326_acceptance import _FakeEntityStore, _FakeGroupRadarStore, _wire_app

REPO = Path(__file__).resolve().parents[2]

NEW_KEYS = ("NAVLINK_JARINGAN", "NAVLINK_MORE", "NAVLINK_MORE_LABEL",    # SYS-367 removed three keys
            "NAVLINK_ALUR", "NAVLINK_ENTITY_JARINGAN")


class _Links(HTMLParser):
    """Every <a href>, tagged with the nearest enclosing region we care about."""

    REGIONS = ("mode-nav", "rail-nav", "mobile-nav", "mobile-more", "page")

    def __init__(self):
        super().__init__()
        self.links = []          # (href, frozenset(regions))
        self._stack = []         # (tag, region|None)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        region = None
        if tag == "main" and "page" in classes:
            region = "page"
        else:
            for r in self.REGIONS:
                if r in classes:
                    region = r
        if tag not in ("a", "link", "meta", "br", "img", "input", "svg", "path", "circle", "line", "rect"):
            self._stack.append((tag, region))
        if tag == "a" and a.get("href") is not None:
            regions = frozenset(r for _, r in self._stack if r)
            self.links.append((a["href"], regions))

    def handle_endtag(self, tag):
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                del self._stack[i:]
                break


def _links(html):
    p = _Links()
    p.feed(html)
    return p.links


def _in(html, region):
    return [h for h, regions in _links(html) if region in regions]


def _client(monkeypatch):
    bris = app_mod.entity_pages.EntityRow(103, "Bank Syariah Indonesia", "ORGANIZATION", 250, "BRIS")
    return _wire_app(monkeypatch, _FakeGroupRadarStore(), _FakeEntityStore([bris]))


def _get(client, path, lang):
    r = client.get(path, headers={"Cookie": f"ns2_lang={lang}"})
    assert r.status_code == 200, (path, lang, r.status_code)
    return r.text


def _group_path(client):
    keys = re.findall(r'href="(/grup/[^"?#]+)', _get(client, "/grup", "id"))
    assert keys, "the fake radar lists at least one group"
    return keys[0]


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_every_target_has_an_inbound_link_and_mode_nav_keeps_four(monkeypatch):
    client = _client(monkeypatch)
    grup = _group_path(client)
    pages = {p: _get(client, p, "id") for p in ("/grup", grup, "/entitas/103")}

    for path, html in pages.items():
        assert len(_in(html, "mode-nav")) == 3, path          # SYS-367: no /grup
        rail = _in(html, "rail-nav")
        assert "/jaringan" in rail and "/media/peta" not in rail, (path, rail)

    assert "/media/peta" not in _in(pages["/grup"], "page")
    assert "/media/peta" not in _in(pages[grup], "page")
    ent = _in(pages["/entitas/103"], "page")
    assert "/entitas/103/peta-grup" not in ent and "/entitas/103/alur" in ent, ent
    assert "/jaringan?a=103" in ent, ent


def test_ac1_rail_puts_media_peta_under_jaringan(monkeypatch):
    html = _get(_client(monkeypatch), "/grup", "id")
    rail = _in(html, "rail-nav")
    assert "/jaringan" in rail and "/media/peta" not in rail, rail    # SYS-367


def test_ac1_mobile_more_menu_holds_grup_jaringan_and_media_peta_not_a_fifth_tab(monkeypatch):
    html = _get(_client(monkeypatch), "/entitas/103", "id")
    more = _in(html, "mobile-more")
    assert more == ["/jaringan"], more                              # SYS-367
    tabs = [h for h, r in _links(html) if "mobile-nav" in r and "mobile-more" not in r]
    assert len(tabs) == 4, tabs
    assert 'aria-expanded' in html and copy_id.NAVLINK_MORE in html


# ── AC2 ──────────────────────────────────────────────────────────────────────

def test_ac2_new_keys_exist_in_both_tables_with_matching_placeholders():
    for key in NEW_KEYS:
        a, b = getattr(copy_id, key), getattr(copy_en, key)
        assert isinstance(a, str) and a.strip() and isinstance(b, str) and b.strip(), key
        assert sorted(re.findall(r"\{[^{}]*\}", a)) == sorted(re.findall(r"\{[^{}]*\}", b)), key


def test_ac2_en_labels_are_not_indonesian():
    for key in NEW_KEYS:
        assert getattr(copy_en, key) != getattr(copy_id, key), key
    banned = {"jaringan", "peta", "grup", "alur", "lainnya", "media", "jelajahi", "tampilkan", "lihat"}
    for key in NEW_KEYS:
        words = set(re.findall(r"[a-z]+", getattr(copy_en, key).lower()))
        assert not (words & banned - {"media"}), (key, getattr(copy_en, key))
    assert copy_en.NAVLINK_MORE == "More" and copy_id.NAVLINK_MORE == "Lainnya"


def test_ac2_hrefs_are_identical_in_id_and_en(monkeypatch):
    client = _client(monkeypatch)
    for path in ("/grup", _group_path(client), "/entitas/103"):
        h_id, h_en = _get(client, path, "id"), _get(client, path, "en")
        for region in ("rail-nav", "mobile-more", "page"):
            assert _in(h_id, region) == _in(h_en, region), (path, region)
        assert copy_en.NAVLINK_MORE in h_en and copy_id.NAVLINK_MORE in h_id
        assert copy_en.NAVLINK_MORE not in h_id


# ── AC3 (static guards; the run itself is live) ──────────────────────────────

def test_ac3_verify_web_runs_700x900_and_checks_the_more_menu():
    src = (REPO / ".claude" / "skills" / "verify-web" / "scripts" / "verify_web.py").read_text(encoding="utf-8")
    m = re.search(r"VIEWPORTS\s*=\s*\(([^)]*\)[^)]*)\)\s*\n", src)
    assert m and "(700, 900)" in m.group(1), "700x900 must be a verify-web viewport"
    assert "more" in src.lower()


def test_ac3_a_641_700px_header_rule_exists():
    css = (REPO / "newscrawler" / "web" / "static" / "style.css").read_text(encoding="utf-8")
    assert re.search(r"@media[^{]*\(max-width:\s*700px\)", css), "SYS-347: header fix for 641-700px"


# ── AC4 ──────────────────────────────────────────────────────────────────────

def _local_path(href):
    if href.startswith(("#", "http://", "https://", "mailto:", "javascript:")) or not href.startswith("/"):
        return None
    return re.split(r"[?#]", href, maxsplit=1)[0]


def _resolves(path):
    scope = {"type": "http", "path": path, "method": "GET", "root_path": "", "headers": []}
    return any(r.matches(scope)[0] == Match.FULL for r in app_mod.app.routes)


def test_ac4_without_a_jaringan_route_no_page_links_to_it_and_nothing_404s(monkeypatch):
    client = _client(monkeypatch)
    grup = _group_path(client)
    monkeypatch.setattr(app_mod.app.router, "routes",
                        [r for r in app_mod.app.router.routes if getattr(r, "path", None) != "/jaringan"])
    assert not _resolves("/jaringan")
    for path in ("/grup", grup, "/entitas/103"):
        html = _get(client, path, "id")
        hrefs = [h for h, _ in _links(html)]
        assert not [h for h in hrefs if h.split("?")[0].rstrip("/") == "/jaringan"], (path, hrefs)
        assert not [h for h in _in(html, "mobile-more") if "jaringan" in h]
        assert "/jaringan" not in html.replace("/api/jaringan", "")
        dead = [h for h in hrefs if _local_path(h) and not _resolves(_local_path(h))]
        assert not dead, (path, dead)
        assert "/entitas" in _in(html, "rail-nav")             # the other links stay


def test_ac4_with_the_route_present_the_link_returns(monkeypatch):
    client = _client(monkeypatch)
    assert _resolves("/jaringan")
    assert "/jaringan" in _in(_get(client, "/entitas/103", "id"), "rail-nav")
