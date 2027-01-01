"""SYS-359 (#738): with public-safe on, no public page or API returns article body text.

AC1 public-safe (flag unset or not "0"): the search form, POST /api/query, /api/jaringan/proof and /path carry no body text.
AC2 NUSARADAR_PUBLIC_SAFE=0: cards, snippets and labels as before.
AC3 the id/en "both named in N articles from M outlets" label from the existing counts.

The unit conftest runs private mode, so the public-safe tests remove or set the flag themselves. No DB, no network.
"""
import json
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import web_copy as copy_id
from newscrawler.core import web_copy_en as copy_en
from newscrawler.web import answer as answer_text
from newscrawler.web import jaringan
from newscrawler.web.query_processor import OK, AnswerResult, QueryProcessor, snippet
from newscrawler.web.session_manager import SessionManager
from newscrawler.web.turn_store import TurnStore

sys.path.insert(0, str(Path(__file__).parent))
from test_sys351_acceptance import WorldDB, _snip, world  # noqa: E402,F401 -- `world` is the fixture

BODY = "Kalimat isi artikel yang tidak boleh tampil di halaman publik karena milik penerbit."
HIT = {"n": 1, "sitemap_id": 11, "source": "KONTAN", "posted_date": date(2026, 10, 5), "title": "Judul berita",
       "link": "https://www.kontan.co.id/news/judul", "topic": "markets", "text_content": BODY}
PUBLIC = [None, "1", "", "false"]


class _Processor(QueryProcessor):
    """The real `query()` over fixed hits: no retriever, no model."""

    def __init__(self):
        pass

    def retrieve(self, question, filters=None, today=None, history=()):
        return [dict(HIT)]

    def answer(self, question, hits, history, today=None):
        return AnswerResult(OK, "Jawaban [1].", answer_text.parse("Jawaban [1].", 1))


def _mode(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("NUSARADAR_PUBLIC_SAFE", raising=False)
    else:
        monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", value)


@pytest.fixture
def client(monkeypatch, world):
    fake = _Processor()
    monkeypatch.setattr(app_mod, "_get_processor", lambda: fake)
    monkeypatch.setattr(app_mod, "_turns", TurnStore())
    monkeypatch.setattr(app_mod, "_sessions", SessionManager())
    service = jaringan.JaringanService(world, WorldDB())
    monkeypatch.setattr(app_mod, "_get_jaringan_service", lambda: service)
    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


def _form(client):
    return client.post("/api/query/form", data={"query": "Apa kabar?"}, headers={"HX-Request": "true"}).text


def _query(client):
    return client.post("/api/query", json={"query": "Apa kabar?"}).json()


def _proof(client, lang="id"):
    client.cookies.set("ns2_lang", lang)
    return client.get("/api/jaringan/proof?a=1&b=2&w=12m").json()


def _path(client, lang="id"):
    client.cookies.set("ns2_lang", lang)
    return client.get("/api/jaringan/path?a=1&z=3&w=12m").json()


# ------------------------------------------------------------------------------------------------ AC1
@pytest.mark.parametrize("flag", PUBLIC)
def test_ac1_cards_and_the_json_api_carry_no_body_text(client, monkeypatch, flag):
    _mode(monkeypatch, flag)
    html = _form(client)
    assert "Judul berita" in html and "card-link" in html
    assert "card-snippet" not in html and "Kalimat isi artikel" not in html
    body = _query(client)
    assert body["sources"][0]["snippet"] == "" and body["sources"][0]["title"] == "Judul berita"
    assert "Kalimat isi artikel" not in json.dumps(body, ensure_ascii=False)


@pytest.mark.parametrize("flag", PUBLIC)
def test_ac1_proof_and_path_carry_no_body_text(client, monkeypatch, flag):
    _mode(monkeypatch, flag)
    proof, path = _proof(client), _path(client)
    shown = proof["news"]["headlines"] + [h for hop in path["hops"] for h in hop["headlines"]]
    assert len(proof["news"]["headlines"]) == 2 and len(path["hops"]) == 2
    assert all(h["snippet"] == "" and h["headline"] and h["url"] for h in shown)
    for payload in (proof, path):
        assert "membahas rencana bersama" not in json.dumps(payload, ensure_ascii=False)


# ------------------------------------------------------------------------------------------------ AC2
def test_ac2_private_view_keeps_the_excerpts_and_the_label(client, monkeypatch):
    _mode(monkeypatch, "0")
    html = _form(client)
    assert 'class="card-snippet"' in html and "Kalimat isi artikel" in html
    assert _query(client)["sources"][0]["snippet"] == snippet(HIT)
    proof, path = _proof(client), _path(client)
    assert {h["sitemap_id"]: h["snippet"] for h in proof["news"]["headlines"]} == {101: "", 102: _snip(1, 2)}
    assert {h["sitemap_id"]: h for h in path["hops"][0]["headlines"]}[102]["snippet"] == _snip(1, 2)
    want = copy_id.JARINGAN_NAMED_TOGETHER.format(n=2, outlets=2)
    assert proof["news"]["label"] == want and path["hops"][0]["label"] == want


# ------------------------------------------------------------------------------------------------ AC3
@pytest.mark.parametrize("lang,want", [("id", "Keduanya disebut dalam 2 artikel dari 2 media"),
                                       ("en", "Both named in 2 articles from 2 outlets")])
def test_ac3_public_label_says_both_named_with_the_counts(client, monkeypatch, lang, want):
    _mode(monkeypatch, None)
    proof, path = _proof(client, lang), _path(client, lang)
    assert proof["news"]["label"] == want and (proof["news"]["shared"], proof["news"]["outlets"]) == (2, 2)
    assert [hop["label"] for hop in path["hops"]] == [want, want]
    table = copy_en if lang == "en" else copy_id
    assert table.JARINGAN_BOTH_NAMED.format(n=2, outlets=2) == want
