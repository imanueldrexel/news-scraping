"""OPS-97 (#751): valid XML the client's decoded text cannot carry is still read. No DB, no network."""
import codecs
import importlib.util
import sys
from datetime import datetime
from pathlib import Path

import pytest
import requests

from newscrawler.core.fast_lane import ORIGINATOR_CONFIGS, WIB, InMemoryFastLaneStore

_spec = importlib.util.spec_from_file_location(
    "run_fast_lane_poller_ops97", Path(__file__).resolve().parents[2] / "scripts" / "run_fast_lane_poller.py")
poller_mod = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = poller_mod
_spec.loader.exec_module(poller_mod)

INDEX_URL = ORIGINATOR_CONFIGS["KONTAN"].entry_urls[0]
BRANCH_URL = "https://investasi.kontan.co.id/news/sitemap.xml"
NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
INDEX = f'<sitemapindex xmlns="{NS}"><sitemap><loc>{BRANCH_URL}</loc></sitemap></sitemapindex>'.encode()
HEADLINE = "Rupiah menguat – pasar “tenang”, kata analis é"
LINK = "https://investasi.kontan.co.id/news/rupiah-menguat"
PUBLISHED = "2026-12-26T09:15:00+07:00"


def _sitemap(encoding="UTF-8", headline=HEADLINE):
    return (f'<?xml version="1.0" encoding="{encoding}"?>\n<urlset xmlns="{NS}" '
            'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">'
            f"<url><loc>{LINK}</loc><news:news><news:publication_date>{PUBLISHED}</news:publication_date>"
            f"<news:title>{headline}</news:title></news:news></url></urlset>")


def _cycle(monkeypatch, body, content_type="text/xml"):
    """One cycle through the real http_fetch: only the socket is replaced, so requests decodes as it does live."""
    def get(url, **kwargs):
        resp = requests.Response()
        resp.status_code = 200
        resp.headers["Content-Type"] = content_type
        resp.encoding = requests.utils.get_encoding_from_headers(resp.headers)
        resp._content = INDEX if url == INDEX_URL else body
        return resp

    monkeypatch.setattr(poller_mod.requests, "get", get)
    store = InMemoryFastLaneStore()
    saved = []
    original = store.save_items
    monkeypatch.setattr(store, "save_items", lambda items: saved.extend(items) or original(items))
    now = datetime.now(WIB)
    summary = poller_mod.FastLanePoller(store=store, sources=["KONTAN"], clock=lambda: now).run_once()
    return saved, summary["failed_fetches"]


def _assert_read(saved, failed, headline=HEADLINE):
    assert failed == {}
    assert [(i.link, i.headline, i.published_at.isoformat()) for i in saved] == [(LINK, headline, PUBLISHED)]


TYPES = ["text/xml", "application/xml", "application/xml; charset=utf-8"]


@pytest.mark.parametrize("content_type", TYPES)
def test_ac1_utf8_byte_order_mark(monkeypatch, content_type):
    _assert_read(*_cycle(monkeypatch, codecs.BOM_UTF8 + _sitemap().encode("utf-8"), content_type))


@pytest.mark.parametrize("content_type", TYPES[:2])
@pytest.mark.parametrize("bom, codec", [(codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be")])
def test_ac2_utf16_with_a_byte_order_mark(monkeypatch, content_type, bom, codec):
    _assert_read(*_cycle(monkeypatch, bom + _sitemap("UTF-16").encode(codec), content_type))


@pytest.mark.parametrize("prefix", [b"\n", b"\r\n  ", codecs.BOM_UTF8 + b"\n"])
def test_ac3_space_before_the_declaration(monkeypatch, prefix):
    _assert_read(*_cycle(monkeypatch, prefix + _sitemap().encode("utf-8"), "application/xml; charset=utf-8"))


@pytest.mark.parametrize("body", [
    b"", b"<!DOCTYPE html><html><body>x<br></body></html>", b"\n<html><body>x</body></html>",
    codecs.BOM_UTF8 + _sitemap().encode("utf-8")[:-20], b"\n" + _sitemap("no-such-codec").encode("utf-8"),
])
def test_guard_html_empty_and_cut_bodies_stay_counted(monkeypatch, body):
    saved, failed = _cycle(monkeypatch, body, "text/xml; charset=utf-8")
    assert saved == [] and failed == {"KONTAN": 1}


@pytest.mark.parametrize("content_type", TYPES[1:])
def test_guard_a_list_that_reads_today_is_unchanged(monkeypatch, content_type):
    _assert_read(*_cycle(monkeypatch, _sitemap().encode("utf-8"), content_type))
